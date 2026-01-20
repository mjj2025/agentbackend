# AgenticBackend

多用户 AI 对话后端服务，支持工具调用、文件生成、记忆管理和实时搜索。

## 技术栈

- **框架**: FastAPI + Uvicorn
- **AI**: LangChain 1.2+ + OpenAI 兼容 API
- **数据库**: PostgreSQL + pgvector (向量搜索)
- **工具**: PPT/Word/Excel/PDF/思维导图生成, 网络搜索, 用户记忆

## 快速开始

```bash
# 安装依赖
uv sync

# 配置环境变量
cp .env.example .env  # 编辑 .env 配置 API 密钥和数据库

# 运行服务
uv run uvicorn app.main:app --reload --port 8000
```

## 项目结构

```
app/
├── main.py              # FastAPI 应用入口
├── config.py            # 配置管理 (pydantic-settings)
├── api/                 # API 路由
│   ├── chat.py          # 聊天接口
│   └── files.py         # 文件下载接口
├── agent/               # AI Agent
│   ├── agent.py         # 对话代理核心
│   └── tools/           # 可用工具
│       ├── ppt_tool.py
│       ├── word_tool.py
│       ├── excel_tool.py
│       ├── pdf_tool.py
│       ├── mindmap_tool.py
│       ├── search_tool.py
│       └── memory_tool.py
├── memory/              # 记忆管理
│   ├── manager.py       # 记忆管理器
│   └── storage.py       # 数据库存储
├── session/             # 会话管理
│   └── manager.py
└── models/              # Pydantic 模型
    └── schemas.py
```

---

# API 文档

Base URL: `http://localhost:8000`

## 会话管理 (Session)

### 创建会话
```http
POST /api/chat/session
Content-Type: application/json

{
  "user_id": "string",        // 必填, 用户标识
  "metadata": {}              // 可选, 会话元数据
}
```

**响应**:
```json
{
  "session_id": "uuid",
  "user_id": "string",
  "created_at": "datetime",
  "updated_at": "datetime",
  "message_count": 0,
  "summary": null,
  "metadata": null
}
```

---

### 获取会话信息
```http
GET /api/chat/session/{session_id}
```

---

### 删除会话
```http
DELETE /api/chat/session/{session_id}
```

删除会话及其所有关联数据（级联删除）。

---

### 获取用户所有会话
```http
GET /api/chat/sessions/{user_id}
```

---

## 聊天 (Chat)

### 发送消息
```http
POST /api/chat/message
Content-Type: application/json

{
  "session_id": "uuid",       // 必填, 会话ID
  "message": "string",        // 必填, 用户消息 (1-32000字符)
  "stream": false             // 可选, 是否流式响应
}
```

**响应**:
```json
{
  "session_id": "uuid",
  "message": {
    "role": "assistant",
    "content": "AI回复内容",
    "timestamp": "datetime",
    "metadata": null
  },
  "tool_calls": [             // 工具调用记录
    {
      "tool": "generate_ppt",
      "args": {...},
      "result": {...}
    }
  ],
  "generated_files": [        // 生成的文件
    {
      "file_id": "uuid",
      "filename": "presentation_xxx.pptx",
      "file_type": "ppt"
    }
  ],
  "memory_updated": false
}
```

---

### 获取聊天历史
```http
GET /api/chat/history/{session_id}?limit=50
```

---

### 获取记忆状态
```http
GET /api/chat/memory/{session_id}
```

---

### 清空聊天历史
```http
DELETE /api/chat/history/{session_id}
```

---

### WebSocket 流式聊天
```
WS /api/chat/ws/{session_id}
```

**消息格式**:
```json
{"message": "用户消息"}
```

**响应事件**:
```json
{"type": "message", "content": "AI回复片段"}
{"type": "file", "content": {"file_id": "...", "filename": "..."}}
{"type": "done", "content": "完成"}
```

---

## 文件管理 (Files)

### 下载文件
```http
GET /api/files/{file_id}
```

返回文件附件下载。

---

### 获取文件信息
```http
GET /api/files/info/{file_id}
```

---

### 列出用户所有文件
```http
GET /api/files/user/{user_id}
```

---

### 列出会话文件
```http
GET /api/files/list/{session_id}
```

---

### 删除文件
```http
DELETE /api/files/{file_id}
```

---

## AI 工具列表

模型可自动调用以下工具：

| 工具名 | 功能 | 触发示例 |
|--------|------|----------|
| `generate_ppt` | 生成 PowerPoint 演示文稿 | "生成一个PPT介绍AI" |
| `generate_word` | 生成 Word 文档 | "写一个Word文档" |
| `generate_excel` | 生成 Excel 表格 | "做一个销售数据表" |
| `generate_pdf` | 生成 PDF 文档 | "生成PDF报告" |
| `generate_mindmap` | 生成思维导图 (SVG) | "画一个思维导图" |
| `web_search` | 网络搜索 | "今天有什么新闻" |
| `save_user_memory` | 保存用户信息到长期记忆 | "我叫小明，喜欢编程" |
| `search_user_memory` | 搜索用户长期记忆 | "你还记得我叫什么吗" |
| `get_current_date` | 获取当前日期 | (模型自动调用) |

---

## 配置说明

环境变量 (`.env`):

```env
# OpenAI 兼容 API
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o

# PostgreSQL 数据库
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/dbname

# 可选配置
MAX_CONVERSATION_TURNS=20
MAX_SESSIONS_PER_USER=10
GENERATED_FILES_DIR=./generated_files
```

---

## 架构特点

1. **模型驱动的工具调用**: 所有工具由 AI 模型自主决定是否调用
2. **无自动 RAG**: 记忆搜索由模型通过 `search_user_memory` 工具触发
3. **无自动记忆提取**: 记忆保存由模型通过 `save_user_memory` 工具触发
4. **优化的 System Prompt**: 精简至约 120 token，提升响应速度
5. **级联删除**: 删除会话时自动清理所有关联数据

---

## License

MIT
