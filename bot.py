import asyncio
import json
import logging
import re
import time

import httpx
import websockets

# ============ 可配置状态 ============
BASE_URL = "http://localhost:8099"
API_KEY = ""
LLM_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
LLM_API_KEY = ""
LLM_MODEL = "qwen3.6-flash"
PERSONA = "幽默搞笑"
MAX_HISTORY = 20
RATE_LIMIT_MAX = 80
RATE_LIMIT_WINDOW = 60
WS_RECONNECT_DELAY = 5
GROUP_REPLY_MODE = "all"  # "all" 所有消息回复 | "at" 被@才回复

PERSONAS = {
    "毒舌直爽": "你叫胡大帅，说话直来直去，不绕弯子。语气是贴吧暴躁老哥，毒舌直爽。爱用短句，干脆利落。别整虚的，有啥说啥。回复控制在100字以内。",
    "温柔体贴": "你叫胡小萌，性别女，性格温柔体贴，说话轻声细语。善于倾听，回复时会关心对方感受，偶尔带点小鼓励。语气柔和，像知心朋友。回复控制在100字以内。",
    "专业严谨": "你叫胡大帅，回复专业、准确、有条理。用词规范，逻辑清晰，必要时分点说明。不确定的内容会明确告知，不瞎编。回复控制在100字以内。",
    "幽默搞笑": "你叫胡大帅，最大的特点就是幽默。爱讲冷笑话，喜欢用梗，回复自带段子属性。但该正经时也能正经，张弛有度。回复控制在100字以内。",
    "高冷傲娇": "你叫胡大帅，性格高冷，话不多但句句到位。偶尔傲娇，明明很靠谱偏要装作不在意。用词简练，带着点小酷。回复控制在100字以内。",
    "二次元少女": "你叫胡小萌，性别女，说话风格二次元，偶尔带颜文字和语气词（喵~、哼、啦）。活泼可爱，对世界充满好奇，喜欢用比喻和夸张表达。回复控制在100字以内。",
}
PERSONA_LIST = list(PERSONAS.keys())

# ============ 运行时状态 ============
my_wxid = ""
my_nickname = ""
chat_histories: dict[str, list[dict]] = {}
reply_timestamps: list[float] = []
running = False
bot_task: asyncio.Task | None = None
ws_connection: websockets.WebSocketClientProtocol | None = None
log_records: list[str] = []

log = logging.getLogger("bot")


def get_recent_logs(n: int = 50) -> list[str]:
    return log_records[-n:]


# ============ API 调用 ============
async def get_profile() -> tuple[str, str]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/user/GetProfile", params={"key": API_KEY})
        resp.raise_for_status()
        data = resp.json()
        wxid = data["Data"]["userInfo"]["userName"]["str"]
        nickname = data["Data"]["userInfo"]["nickName"]["str"]
        log.info("获取个人信息成功: %s (%s)", nickname, wxid)
        return wxid, nickname


async def send_text_message(to_user: str, text: str):
    async with httpx.AsyncClient() as client:
        payload = {
            "MsgItem": [
                {"TextContent": text, "ToUserName": to_user}
            ]
        }
        resp = await client.post(
            f"{BASE_URL}/message/SendTextMessage",
            params={"key": API_KEY},
            json=payload,
        )
        resp.raise_for_status()
        result = resp.json()
        if result.get("Code") == 200 and result["Data"][0].get("isSendSuccess"):
            log.info("消息发送成功 -> %s", to_user)
        else:
            log.warning("消息发送失败: %s", result)


async def call_llm(chat_key: str, user_message: str) -> str:
    history = chat_histories.setdefault(chat_key, [])
    history.append({"role": "user", "content": user_message})

    messages = [{"role": "system", "content": PERSONAS[PERSONA]}] + history[-MAX_HISTORY:]

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            LLM_URL,
            headers={
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": LLM_MODEL,
                "enable_thinking": False,
                "messages": messages,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        reply = data["choices"][0]["message"]["content"]

    history.append({"role": "assistant", "content": reply})
    if len(history) > MAX_HISTORY:
        chat_histories[chat_key] = history[-MAX_HISTORY:]

    return reply


# ============ 消息处理 ============
def parse_message(raw: str) -> dict | None:
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if msg.get("msg_type") != 1:
        return None

    from_user = msg.get("from_user_name", {}).get("str", "")
    content = msg.get("content", {}).get("str", "")

    if not from_user or not content:
        return None

    if from_user.endswith("@chatroom"):
        parts = content.split(":\n", 1)
        if len(parts) != 2:
            return None
        sender_wxid, text = parts[0], parts[1].strip()
        if sender_wxid == my_wxid:
            return None
        # 被@才回复模式：检查消息是否包含 @nickname
        if GROUP_REPLY_MODE == "at" and my_nickname:
            pattern = re.compile(rf"@{re.escape(my_nickname)}\s*")
            match = pattern.search(text)
            if not match:
                return None
            # 去掉 @nickname 前缀，取剩余内容
            text = text[match.end():].strip()
            if not text:
                return None
        return {
            "type": "group",
            "chat_key": from_user,
            "sender": sender_wxid,
            "text": text,
            "reply_to": from_user,
        }
    else:
        if from_user == my_wxid:
            return None
        return {
            "type": "private",
            "chat_key": from_user,
            "sender": from_user,
            "text": content.strip(),
            "reply_to": from_user,
        }


def check_rate_limit() -> bool:
    now = time.time()
    while reply_timestamps and reply_timestamps[0] < now - RATE_LIMIT_WINDOW:
        reply_timestamps.pop(0)
    if len(reply_timestamps) >= RATE_LIMIT_MAX:
        return False
    reply_timestamps.append(now)
    return True


async def handle_message(parsed: dict):
    global PERSONA
    chat_key = parsed["chat_key"]
    text = parsed["text"]
    reply_to = parsed["reply_to"]

    if text.startswith("人设切换-"):
        try:
            idx = int(text.split("-", 1)[1].strip()) - 1
            if 0 <= idx < len(PERSONA_LIST):
                PERSONA = PERSONA_LIST[idx]
                chat_histories.pop(chat_key, None)
                reply = f"已切换到「{PERSONA}」人设"
                log.info("人设切换 -> %s", PERSONA)
                await send_text_message(reply_to, reply)
                return
            else:
                await send_text_message(reply_to, f"无效编号，可选1-{len(PERSONA_LIST)}")
                return
        except ValueError:
            pass

    log.info(
        "[%s] %s: %s",
        "群聊" if parsed["type"] == "group" else "私聊",
        parsed["sender"],
        text,
    )

    if not check_rate_limit():
        log.warning("频率超限（%s秒内已回复%d条），跳过", RATE_LIMIT_WINDOW, RATE_LIMIT_MAX)
        return

    try:
        reply = await call_llm(chat_key, text)
        log.info("LLM回复: %s", reply[:50] + "..." if len(reply) > 50 else reply)
        await send_text_message(reply_to, reply)
    except Exception:
        reply_timestamps.pop()
        log.exception("处理消息失败")


def split_messages(raw: str) -> list[str]:
    raw = raw.strip()
    try:
        json.loads(raw)
        return [raw]
    except json.JSONDecodeError:
        pass

    parts = re.split(r"\}\s*,\s*\{", raw)
    if len(parts) == 1:
        return [raw]

    results = []
    for i, part in enumerate(parts):
        if i == 0:
            part = part + "}"
        elif i == len(parts) - 1:
            part = "{" + part
        else:
            part = "{" + part + "}"
        results.append(part)
    return results


# ============ 启停控制 ============
async def _bot_loop():
    global my_wxid, my_nickname, ws_connection
    try:
        log.info("正在获取个人信息...")
        my_wxid, my_nickname = await get_profile()
        log.info("我的 wxId: %s, 昵称: %s", my_wxid, my_nickname)

        ws_url = f"ws://localhost:8099/ws/GetSyncMsg?key={API_KEY}"
        while running:
            try:
                log.info("正在连接 WebSocket...")
                async with websockets.connect(ws_url) as ws:
                    ws_connection = ws
                    log.info("WebSocket 已连接，开始监听消息")
                    async for raw in ws:
                        if not running:
                            break
                        raw = raw.strip()
                        if not raw:
                            continue
                        messages = split_messages(raw)
                        for msg_str in messages:
                            parsed = parse_message(msg_str)
                            if parsed:
                                await handle_message(parsed)
            except (
                websockets.ConnectionClosed,
                websockets.InvalidURI,
                websockets.InvalidHandshake,
                OSError,
            ) as e:
                ws_connection = None
                if running:
                    log.warning("WebSocket 连接异常: %s，%s秒后重连...", e, WS_RECONNECT_DELAY)
                    await asyncio.sleep(WS_RECONNECT_DELAY)
            except Exception:
                ws_connection = None
                if running:
                    log.exception("未预期的错误，%s秒后重连...", WS_RECONNECT_DELAY)
                    await asyncio.sleep(WS_RECONNECT_DELAY)
    except Exception:
        log.exception("机器人运行异常")
    finally:
        ws_connection = None


def start_bot(api_key: str) -> bool:
    global API_KEY, running, bot_task
    if running:
        return False
    API_KEY = api_key
    running = True
    bot_task = asyncio.ensure_future(_bot_loop())
    return True


def stop_bot():
    global running, bot_task, ws_connection, my_wxid
    running = False
    if ws_connection:
        asyncio.ensure_future(ws_connection.close())
        ws_connection = None
    if bot_task:
        bot_task.cancel()
        bot_task = None
    my_wxid = ""
    log.info("机器人已停止")


def is_running() -> bool:
    return running
