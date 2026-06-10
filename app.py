import asyncio
import json
import logging
import os

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

import bot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)

app = FastAPI()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
ADMIN_KEY = "gucheng"

templates = Jinja2Templates(directory=TEMPLATES_DIR)

# 日志捕获
log_handler = logging.StreamHandler()
captured_logs: list[str] = []


class LogCapture(logging.Handler):
    def emit(self, record):
        msg = self.format(record)
        captured_logs.append(msg)
        if len(captured_logs) > 200:
            captured_logs.pop(0)


capture_handler = LogCapture()
capture_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
logging.getLogger("bot").addHandler(capture_handler)


# ============ 配置持久化 ============
DEFAULT_CONFIG = {
    "api_key": "",
    "llm_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
    "llm_api_key": "sk-19c23475307c4720952465a22fd739ab",
    "llm_model": "qwen3.6-flash",
    "persona": "毒舌直爽",
    "group_reply_mode": "all",
}


def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        for k, v in DEFAULT_CONFIG.items():
            cfg.setdefault(k, v)
        return cfg
    return dict(DEFAULT_CONFIG)


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def apply_config(cfg: dict):
    bot.LLM_URL = cfg.get("llm_url", DEFAULT_CONFIG["llm_url"])
    bot.LLM_API_KEY = cfg.get("llm_api_key", DEFAULT_CONFIG["llm_api_key"])
    bot.LLM_MODEL = cfg.get("llm_model", DEFAULT_CONFIG["llm_model"])
    if cfg.get("persona") in bot.PERSONAS:
        bot.PERSONA = cfg["persona"]
    if cfg.get("group_reply_mode") in ("all", "at"):
        bot.GROUP_REPLY_MODE = cfg["group_reply_mode"]


# 启动时加载配置
startup_config = load_config()
apply_config(startup_config)


# ============ 页面 ============
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# ============ API ============
@app.post("/api/create-device")
async def create_device():
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{bot.BASE_URL}/admin/GenAuthKey3",
                params={"key": ADMIN_KEY},
                json={"Count": 1, "Type": 365},
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("Code") == 200 and data.get("Data"):
                api_key = data["Data"][0]
                cfg = load_config()
                cfg["api_key"] = api_key
                save_config(cfg)
                return {"success": True, "api_key": api_key}
            return {"success": False, "error": data.get("Text", "创建失败")}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/check-status")
async def check_status(api_key: str = ""):
    cfg = load_config()
    key = api_key or cfg.get("api_key", "")
    if not key:
        return {"success": False, "error": "未设置 API_KEY"}
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{bot.BASE_URL}/login/GetLoginStatus",
                params={"key": key},
            )
            resp.raise_for_status()
            data = resp.json()
            login_state = data.get("Data", {}).get("loginState", 0)
            return {
                "success": True,
                "online": login_state == 1,
                "login_state": login_state,
                "info": data.get("Data", {}),
            }
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/get-qrcode")
async def get_qrcode(request: Request):
    body = await request.json()
    api_key = body.get("api_key", "")
    cfg = load_config()
    key = api_key or cfg.get("api_key", "")
    if not key:
        return {"success": False, "error": "未设置 API_KEY"}
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{bot.BASE_URL}/login/GetLoginQrCodeNew",
                params={"key": key},
                json={"Check": False, "Proxy": ""},
            )
            resp.raise_for_status()
            data = resp.json()
            qr_url = data.get("Data", {}).get("QrCodeUrl", "")
            if qr_url:
                return {"success": True, "qr_url": qr_url}
            return {"success": False, "error": data.get("Text", "获取二维码失败")}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/logout")
async def logout(request: Request):
    body = await request.json()
    api_key = body.get("api_key", "")
    cfg = load_config()
    key = api_key or cfg.get("api_key", "")
    if not key:
        return {"success": False, "error": "未设置 API_KEY"}
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{bot.BASE_URL}/login/LogOut",
                params={"key": key},
            )
            resp.raise_for_status()
            data = resp.json()
            return {"success": data.get("Code") == 200, "text": data.get("Text", "")}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/start-bot")
async def start_bot(request: Request):
    if bot.is_running():
        return {"success": False, "error": "机器人已在运行"}
    body = await request.json()
    api_key = body.get("api_key", "")
    cfg = load_config()
    key = api_key or cfg.get("api_key", "")
    if not key:
        return {"success": False, "error": "未设置 API_KEY"}

    # 先检查在线状态
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{bot.BASE_URL}/login/GetLoginStatus",
                params={"key": key},
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("Data", {}).get("loginState") != 1:
                return {"success": False, "error": "账号不在线，请先登录"}
    except Exception as e:
        return {"success": False, "error": f"检查状态失败: {e}"}

    apply_config(cfg)
    bot.start_bot(key)
    return {"success": True}


@app.post("/api/stop-bot")
async def stop_bot():
    if not bot.is_running():
        return {"success": False, "error": "机器人未在运行"}
    bot.stop_bot()
    return {"success": True}


@app.get("/api/bot-status")
async def bot_status():
    return {
        "running": bot.is_running(),
        "logs": captured_logs[-50:],
    }


@app.get("/api/config")
async def get_config():
    return load_config()


@app.post("/api/config")
async def update_config(request: Request):
    body = await request.json()
    cfg = load_config()

    if "llm_url" in body:
        cfg["llm_url"] = body["llm_url"]
    if "llm_model" in body:
        cfg["llm_model"] = body["llm_model"]
    if "persona" in body and body["persona"] in bot.PERSONAS:
        if cfg.get("persona") != body["persona"]:
            # 人设变更，清空所有会话历史
            bot.chat_histories.clear()
        cfg["persona"] = body["persona"]
    if "llm_api_key" in body:
        cfg["llm_api_key"] = body["llm_api_key"]
    if "api_key" in body:
        cfg["api_key"] = body["api_key"]
    if "group_reply_mode" in body and body["group_reply_mode"] in ("all", "at"):
        cfg["group_reply_mode"] = body["group_reply_mode"]

    save_config(cfg)
    apply_config(cfg)
    return {"success": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
