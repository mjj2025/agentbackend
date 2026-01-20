# 全面 API 与并发测试计划

## 1. 测试目标
验证移除 Redis 并迁移到纯 PostgreSQL 架构后，系统的功能完整性、数据一致性和并发稳定性。

## 2. 测试环境
- **应用服务**: FastAPI Backend (无 Redis)
- **数据库**: PostgreSQL (pgvector)

## 3. 测试场景

### 场景 A: 基础对话与会话管理
1. **创建会话** (`POST /api/chat/session`)
2. **发送消息** (`POST /api/chat/message`)
3. **获取历史** (`GET /api/chat/history/{session_id}`)
4. **会话列表** (`GET /api/chat/sessions/{user_id}`)

### 场景 B: 摘要和记忆功能 ⭐新增
1. **触发摘要** - 发送超过 8 条消息后验证摘要生成
2. **即时记忆提取** - 用户说出个人信息后，验证 `UserMemory` 表中有记录
3. **记忆检索** - 下次对话时验证 AI 能调用已保存的记忆

### 场景 C: 文件生成与追踪
1. **生成 PPT** (通过对话触发)
   - 验证 `GeneratedFile` 表中有记录
   - 验证返回结果只有 `file_id`，无 `download_url`
2. **查询会话文件** (`GET /api/files/list/{session_id}`)
3. **查询用户文件** (`GET /api/files/user/{user_id}`)

### 场景 D: 文件删除 ⭐更新
1. **删除文件** (`DELETE /api/files/{file_id}`)
   - 验证物理文件被删除
   - 验证 DB 记录被删除

### 场景 E: 会话删除（保留文件）
1. **删除会话** (`DELETE /api/chat/session/{session_id}`)
   - 验证 `ConversationHistory` 清空
   - 验证 `ConversationSummary` 清空
   - **验证 `GeneratedFile` 记录保留** ⭐
   - 验证物理文件保留

### 场景 F: 并发稳定性
1. **并发对话** - 5 用户同时发送消息
2. **并发文件生成** - 多请求同时触发 PPT 生成

## 4. 执行方法
```bash
python tests/test_full_scenario.py
```
