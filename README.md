# 🤖 AI 微信自动回复机器人

通过 WebSocket 实时监听微信消息，调用大语言模型自动生成回复，并提供 Web 管理面板进行可视化配置和控制。

![img.png](img.png)

如果需要ipad协议的api可以访问：

api：https://wechat.baoyiyi.com/docs

文档：https://my.feishu.cn/wiki/Ibscw44sPiwwv9khiLycQbWFnhh?from=from_copylink

也可以联系我：
<img width="300" height="300" alt="image" src="https://github.com/user-attachments/assets/6bfe9431-a539-4839-824f-6a6e8fe16647" />

## ✨ 功能特性

- 🔄 **实时消息监听** — WebSocket 连接，支持私聊和群聊消息
- 🧠 **大模型驱动** — 对接阿里云 DashScope（OpenAI 兼容格式），支持多种模型
- 🎭 **6 种人设切换** — 毒舌直爽 / 温柔体贴 / 专业严谨 / 幽默搞笑 / 高冷傲娇 / 二次元少女
- 💬 **多轮对话** — 每个会话保留最近 20 条上下文，对话更连贯
- 🛡️ **频率限制** — 60 秒内最多回复 80 条，防止封号风险
- 🔒 **防自循环** — 自动跳过自己发送的消息，避免无限回复
- 🌐 **Web 管理面板** — 设备创建、扫码登录、模型配置、人设切换、启停控制、实时日志，一站式管理

## 🚀 快速开始

### 1. 克隆项目

```bash
git clone https://github.com/Yiaichen/wx_bot.git
cd wx_bot
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 启动服务

```bash
python app.py
```

服务默认运行在 `http://localhost:8000`。

### 4. 使用流程

1. 浏览器打开 `http://localhost:8000`
2. 点击「创建设备」获取 API Key
3. 点击「登录」获取二维码，用微信扫码授权
4. 配置大模型 API Key 和模型名称
5. 选择喜欢的机器人人设
6. 点击「启动机器人」开始自动回复

## 📁 项目结构

```
├── app.py              # FastAPI 后端（API 路由 + 配置管理）
├── bot.py              # 机器人核心逻辑（消息监听、LLM 调用、回复发送）
├── templates/
│   └── index.html      # Web 管理面板
├── config.json         # 配置文件（首次运行自动生成）
├── requirements.txt    # Python 依赖
├── api_doc/            # 微信服务端 API 接口文档
└── README.md           # 项目说明
```

## 📦 依赖

| 依赖包 | 用途 |
|--------|------|
| **websockets** | WebSocket 客户端，实时接收微信消息 |
| **httpx** | 异步 HTTP 客户端，调用微信和 LLM 接口 |
| **fastapi** | Web 框架，提供后端 API |
| **uvicorn** | ASGI 服务器，运行 FastAPI 应用 |

## ⚙️ 配置说明

配置文件 `config.json` 在首次运行后自动生成，包含以下字段：

| 字段 | 说明 | 示例 |
|------|------|------|
| `api_key` | 微信服务端 API Key | 自动生成 |
| `llm_url` | 大模型 API 地址 | `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` |
| `llm_api_key` | 大模型 API Key | 在 DashScope 控制台获取 |
| `llm_model` | 使用的模型名称 | `qwen3.6-flash` |
| `persona` | 默认人设 | `毒舌直爽` |
| `group_reply_mode` | 群聊回复模式 | `at`（仅 @时回复）/ `all`（回复所有） |

## 📄 License

MIT License
