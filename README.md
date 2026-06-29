# LLM Agent

RMT Backstage 的智能对话子服务。基于 **FastAPI + OpenAI 兼容 API** 实现可流式输出的 Agent，支持 **工具调用（Web3 / HTTP / 记忆）**、**多轮对话持久化** 与 **自动记忆精炼**，供前端通过 SSE 接入。

默认监听 `http://0.0.0.0:8000`。在 monorepo 中，前端 Vite 将 `/llm` 代理到本服务。

---

## 快速开始

### 1. 环境要求

- Python 3.11+（建议）
- 可访问的 OpenAI 兼容 LLM 接口

### 2. 安装依赖

```bash
cd llm-agent
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux / macOS
# source .venv/bin/activate

pip install -r requirements.txt
```

### 3. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 API_KEY、BASE_URL、LLM_MODEL
```

### 4. 启动服务

```bash
python main.py
```

或使用 uvicorn：

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 5. 验证

```bash
curl http://localhost:8000/docs
```

---

## 项目结构

```
llm-agent/
├── main.py                 # 应用入口，启动 uvicorn
├── requirements.txt        # Python 依赖
├── .env.example            # 环境变量模板
├── db/                     # 运行时 SQLite（gitignore，自动创建）
│   └── agent.db            # 对话 + 记忆共用数据库
├── src/
│   ├── api/                # HTTP 层
│   │   ├── app.py          # FastAPI 工厂、CORS、路由挂载
│   │   ├── schemas.py      # 请求/响应 Pydantic 模型
│   │   └── routers/
│   │       └── chat.py     # 聊天 SSE、历史记录 API
│   ├── agent/              # Agent 核心
│   │   ├── instance.py     # 组装 LLM、存储、记忆、工具、ChatService
│   │   └── runner.py       # 多轮 tool-call 循环（最多 50 步）
│   ├── services/
│   │   └── chat_service.py # 对话编排：拼 prompt、流式回复、落库
│   ├── llm_providers/
│   │   ├── openai_provider.py  # AsyncOpenAI 流式/非流式封装
│   │   └── models.py       # StreamEvent、ToolCall、LLMResponse 等
│   ├── memory/             # 长期记忆
│   │   ├── memory_store.py # memories / refinement_checkpoints 表
│   │   ├── memory_refiner.py   # 超阈值后后台 LLM 精炼记忆
│   │   └── prompts.py      # 精炼用 prompt 模板
│   ├── storage/            # 对话存储
│   │   ├── conversation_store.py  # conversations 表 CRUD
│   │   └── agent_db.py     # 统一 db 路径解析
│   └── tools/              # Agent 工具
│       ├── base.py         # ToolDefinition、ToolRegistry
│       ├── web3_tools.py   # 链上查询、合约调用、发交易等
│       ├── api_tools.py    # 通用 HTTP call_api
│       └── memory_tools.py # memory_list / add / remove / refine
└── tests/
    └── llm_test.py         # LLM 连通性简单测试
```

---

## 架构与数据流

### 整体分层

| 层级 | 职责 |
|------|------|
| `api` | 接收 HTTP，返回 SSE 或 JSON |
| `services` | 业务编排：历史、记忆注入、消息落库 |
| `agent` | LLM 多轮推理 + 工具执行循环 |
| `llm_providers` | 对接 OpenAI 兼容 Chat Completions API |
| `storage` / `memory` | SQLite 持久化 |
| `tools` | 可被 LLM function calling 调用的能力 |

### 一次对话的完整流程

```
用户消息 (POST /chat/stream)
    │
    ▼
ChatService.stream_chat
    ├─ 保存 user 消息 → ConversationStore
    ├─ 组装 messages：
    │     system（用户/会话 id、行为约束）
    │   + system（MemoryStore 格式化的记忆）
    │   + 近期对话（checkpoint 之后 + overlap）
    │
    ▼
AgentRunner.run（循环，最多 max_steps=50）
    ├─ OpenAIProvider.stream → LLM
    ├─ 若 finish 无 tool_calls → 结束
    └─ 若有 tool_calls：
          ├─ 执行 ToolRegistry.call
          ├─ 追加 assistant + tool 消息
          └─ 继续下一轮
    │
    ▼
流式 yield StreamEvent → SSE data: {...}
    ├─ content_delta / reasoning_delta / tool_call_delta
    ├─ assistant_message / tool_call / tool_result
    └─ done（session_id）
    │
    ▼
MemoryRefiner.maybe_trigger_refinement（后台）
    └─ 自上次 checkpoint 起新消息 ≥ refine_threshold（默认 50）
       时调用 LLM 生成 add/remove/summary，更新记忆并推进 checkpoint
```

### 记忆机制

- **结构化记忆**（`memories` 表）：按 `user_id`、`session_id`、类型（如 preference、fact、summary）存储。
- **精炼检查点**（`refinement_checkpoints` 表）：记录已纳入长期记忆的最大消息 id，避免重复精炼。
- **上下文窗口策略**：构建 prompt 时只取 checkpoint 之后的近期消息，并在 checkpoint 前保留 `history_overlap`（默认 10）条重叠，保证衔接自然。
- Agent 可通过工具 `memory_list` / `memory_add` / `memory_remove` / `memory_refine` 主动读写记忆。

### 数据库

`ConversationStore` 与 `MemoryStore` 共用 **`{db_path}/agent.db`**（默认 `./db/agent.db`），首次启动自动建表。

---

## HTTP API

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/chat/history` | 查询会话历史。Query：`user_id`、`session_id`、`limit` |
| `POST` | `/chat/stream` | 流式对话（SSE）。Body：`message`、`user_id`、`session_id` |

### SSE 事件类型（`data` 为 JSON）

| type | 含义 |
|------|------|
| `content_delta` | 助手正文增量 |
| `reasoning_delta` | 推理内容增量（若模型支持） |
| `tool_call_delta` | 工具调用参数流式片段 |
| `assistant_message` | 一轮 assistant 完整消息（含 tool_calls） |
| `tool_call` | 开始执行某工具 |
| `tool_result` | 工具返回结果 |
| `error` | 错误 |
| `done` | 本轮结束，`content` 为 `session_id` |

### 请求示例

```bash
curl -N -X POST http://localhost:8000/chat/stream \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"message":"你好","user_id":"1","session_id":"demo"}'
```

---

## 工具一览

### Web3（`web3_tools.py`）

链上只读与写操作，默认约束使用 BSC 主网 / 测试网 RPC（见 `ChatService` 内 system prompt）。

| 工具名 | 功能 |
|--------|------|
| `get_balance` | 查询地址余额 |
| `get_transaction` / `get_receipt` | 交易与回执 |
| `get_block` / `get_chain_id` / `get_gas_price` / `get_nonce` | 链基础信息 |
| `get_code` | 合约字节码 |
| `invoke_contract` | 只读合约调用 |
| `send_transaction` | 签名并发送交易（敏感，需用户确认） |
| `private_key_to_address` | 私钥推导地址 |
| `hex_to_number` | 十六进制转换 |

### HTTP（`api_tools.py`）

| 工具名 | 功能 |
|--------|------|
| `call_api` | 通用 REST 请求（GET/POST/PUT/PATCH/DELETE） |

### 记忆（`memory_tools.py`）

| 工具名 | 功能 |
|--------|------|
| `memory_list` | 列出记忆（可限定 session） |
| `memory_add` | 添加记忆 |
| `memory_remove` | 删除记忆 |
| `memory_refine` | 手动触发精炼 |

---

## 与前端集成

前端通过 `VITE_LLM_AGENT_BASE`（默认 `/llm`）访问，Vite 开发代理配置见 `frontend/vite.config.ts`：

```ts
'/llm': {
  target: 'http://localhost:8000',
  changeOrigin: true,
  rewrite: (path) => path.replace(/^\/llm/, ''),
}
```

对应客户端：`frontend/src/scripts/api/agent.ts`。

---

## 配置说明

| 变量 | 必填 | 说明 |
|------|------|------|
| `API_KEY` | 是 | LLM API Key |
| `BASE_URL` | 是 | OpenAI 兼容接口地址 |
| `LLM_MODEL` | 是 | 模型 id |

在 `src/api/routers/chat.py` 中还可调整 `AgentConfig`：

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `history_limit` | `50` | 单次请求带入的近期消息条数上限 |
| `refine_threshold` | `50` | 触发记忆精炼的新消息条数阈值 |
| `history_overlap` | `10` | checkpoint 前保留的重叠消息数 |
| `db_path` | `./db` | SQLite 目录 |

---

## 开发

### 运行 LLM 连通性测试

```bash
python tests/llm_test.py
```

### 添加新工具

1. 在 `src/tools/` 新建模块或扩展现有模块，继承 `ToolDefinition`。
2. 实现 `name`、`description`、`parameters()`、`execute()`。
3. 注册到 `src/tools/__init__.py` 的 `ALL_TOOLS`，或在 `AgentInstance` 中 `register_many`。

### 依赖摘要

- **fastapi / uvicorn / starlette**：Web 服务
- **openai**：LLM 客户端
- **web3 / eth-account**：链上工具
- **python-dotenv**：加载 `.env`
- **scrapling**：可选爬虫能力（requirements 已声明）

---

## 安全提示

- **切勿** 将 `.env` 或含私钥的文件提交到 Git。
- `send_transaction` 等写链工具会在 system prompt 中要求先向用户确认。
- 生产环境请限制 CORS、增加鉴权，并审计工具可调用的 RPC 与 URL 范围。

---

## 许可证

与 RMT Backstage 主仓库保持一致（若独立分发请在此补充许可证信息）。
