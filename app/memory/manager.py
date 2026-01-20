"""
Memory management combining short-term conversation buffer and long-term persistent memory.
Automatically extracts and stores important information from conversations.
All storage is PostgreSQL-backed.
"""
import asyncio
import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from sqlalchemy import select, delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.memory.storage import UserMemory, ConversationSummary, ConversationHistory, GeneratedFile, get_session_factory
from app.memory.summarizer import ConversationSummarizer, conversation_summarizer


# Prompt for extracting important information
MEMORY_EXTRACTION_PROMPT = """分析以下对话，提取值得长期记住的重要信息。

重点关注：
1. 用户的个人信息（姓名、职业、偏好等）
2. 用户的重要决定或意图
3. 用户明确表达的喜好或厌恶
4. 反复出现的主题或关注点
5. 重要的事实或数据

对于每条值得记住的信息，请以JSON数组格式输出：
[
  {"content": "记忆内容", "category": "分类", "importance": 重要度0-1}
]

分类可以是：personal_info, preference, decision, fact, other

如果没有值得记住的信息，返回空数组 []

只输出JSON，不要其他内容。"""

# Prompt for instant memory extraction from a single message
INSTANT_MEMORY_PROMPT = """你是一个信息提取程序，不是对话助手。
你的任务是分析用户消息并提取个人信息，只能输出JSON。

用户消息中可能包含的个人信息：
- 姓名（"我叫..."、"我是..."）
- 年龄（"我...岁"）
- 职业（"我是...工程师"）
- 偏好（"我喜欢..."、"我爱吃..."）

输出规则：
- 如果有个人信息，输出: [{"content": "用户喜欢XXX", "category": "preference", "importance": 0.8}]
- 如果没有个人信息，输出: []
- 绝对不要输出任何JSON以外的内容
- 不要和用户对话，不要问问题

示例：
输入: "我喜欢吃火锅"
输出: [{"content": "用户喜欢吃火锅", "category": "preference", "importance": 0.8}]

输入: "今天天气真好"
输出: []

现在分析以下消息，只输出JSON:"""


class ConversationMemoryManager:
    """
    Manages both short-term and long-term memory for conversations.
    
    All storage is PostgreSQL-backed for simplicity and persistence.
    """
    
    # Class-level locks for session operations
    _session_locks: dict[str, asyncio.Lock] = {}
    _pending_extractions: set[str] = set()  # Track pending memory extractions to avoid duplicates
    _locks_lock = asyncio.Lock()  # Lock for accessing _session_locks
    
    def __init__(
        self,
        llm: ChatOpenAI | None = None,
        summarizer: ConversationSummarizer | None = None
    ):
        self._llm = llm
        self._summarizer = summarizer or conversation_summarizer
        self._embeddings: OpenAIEmbeddings | None = None
    
    async def initialize(self) -> None:
        """Initialize connections (no-op for PostgreSQL, kept for API compatibility)."""
        pass
    
    async def close(self) -> None:
        """Close connections (no-op for PostgreSQL)."""
        pass
    
    async def _get_session_lock(self, session_id: UUID) -> asyncio.Lock:
        """Get or create a lock for a specific session to prevent race conditions."""
        key = str(session_id)
        async with self._locks_lock:
            if key not in self._session_locks:
                self._session_locks[key] = asyncio.Lock()
            return self._session_locks[key]
    
    @staticmethod
    def _compute_message_hash(user_id: str, message: str) -> str:
        """Compute a hash for a user message to detect duplicates."""
        import hashlib
        return hashlib.md5(f"{user_id}:{message}".encode()).hexdigest()
    
    def _get_llm(self) -> ChatOpenAI:
        """Get or create LLM instance."""
        if self._llm is None:
            self._llm = ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                temperature=0.3
            )
        return self._llm
    
    def _get_embeddings(self) -> OpenAIEmbeddings:
        """Get or create embeddings instance."""
        if self._embeddings is None:
            self._embeddings = OpenAIEmbeddings(
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                model="text-embedding-3-small"  # Must match RAG search model
            )
        return self._embeddings
    
    def _messages_key(self, session_id: UUID) -> str:
        """Get Redis key for session messages."""
        return f"messages:{session_id}"
    
    def _summary_key(self, session_id: UUID) -> str:
        """Get Redis key for session summary."""
        return f"summary:{session_id}"
    
    def _serialize_message(self, msg: BaseMessage) -> str:
        """Serialize a message to JSON."""
        return json.dumps({
            "type": msg.__class__.__name__,
            "content": msg.content,
            "additional_kwargs": msg.additional_kwargs
        })
    
    def _deserialize_message(self, data: str) -> BaseMessage:
        """Deserialize a message from JSON."""
        obj = json.loads(data)
        msg_type = obj["type"]
        content = obj["content"]
        kwargs = obj.get("additional_kwargs", {})
        
        if msg_type == "HumanMessage":
            return HumanMessage(content=content, additional_kwargs=kwargs)
        elif msg_type == "AIMessage":
            return AIMessage(content=content, additional_kwargs=kwargs)
        elif msg_type == "SystemMessage":
            return SystemMessage(content=content, additional_kwargs=kwargs)
        else:
            return HumanMessage(content=content, additional_kwargs=kwargs)
    
    # ============== Short-term Memory (PostgreSQL-backed) ==============
    
    async def add_message(
        self,
        session_id: UUID,
        message: BaseMessage,
        user_id: str = ""
    ) -> None:
        """
        Add a message to the conversation history in PostgreSQL.
        
        Args:
            session_id: Session UUID
            message: Message to add
            user_id: User ID for the session
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            # Determine role from message type
            if isinstance(message, HumanMessage):
                role = "user"
            elif isinstance(message, AIMessage):
                role = "assistant"
            elif isinstance(message, SystemMessage):
                role = "system"
            else:
                role = "user"
            
            history = ConversationHistory(
                id=uuid4(),
                session_id=session_id,
                user_id=user_id,
                role=role,
                content=message.content,
                timestamp=datetime.utcnow(),
                extra_data=message.additional_kwargs if hasattr(message, 'additional_kwargs') else None
            )
            db_session.add(history)
            await db_session.commit()
    
    async def get_messages(
        self,
        session_id: UUID,
        limit: int | None = None
    ) -> list[BaseMessage]:
        """
        Get messages from PostgreSQL conversation history.
        
        Args:
            session_id: Session UUID
            limit: Maximum number of recent messages to return
            
        Returns:
            List of messages
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            query = (
                select(ConversationHistory)
                .where(ConversationHistory.session_id == session_id)
                .order_by(ConversationHistory.timestamp.asc())
            )
            
            if limit:
                # Get last N messages - need to order desc first then reverse
                query = (
                    select(ConversationHistory)
                    .where(ConversationHistory.session_id == session_id)
                    .order_by(ConversationHistory.timestamp.desc())
                    .limit(limit)
                )
                result = await db_session.execute(query)
                rows = list(result.scalars().all())
                rows.reverse()  # Put back in chronological order
            else:
                result = await db_session.execute(query)
                rows = result.scalars().all()
            
            messages = []
            for row in rows:
                if row.role == "user":
                    messages.append(HumanMessage(content=row.content))
                elif row.role == "assistant":
                    messages.append(AIMessage(content=row.content))
                elif row.role == "system":
                    messages.append(SystemMessage(content=row.content))
                else:
                    messages.append(HumanMessage(content=row.content))
            
            return messages
    
    async def get_message_count(self, session_id: UUID) -> int:
        """Get the number of messages in a session."""
        factory = await get_session_factory()
        async with factory() as db_session:
            result = await db_session.execute(
                select(func.count()).select_from(ConversationHistory)
                .where(ConversationHistory.session_id == session_id)
            )
            return result.scalar() or 0
    
    async def clear_messages(self, session_id: UUID) -> None:
        """
        Clear all messages for a session from PostgreSQL.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            await db_session.execute(
                delete(ConversationHistory).where(ConversationHistory.session_id == session_id)
            )
            await db_session.commit()
            
    async def delete_session_data(self, session_id: UUID) -> None:
        """
        Delete conversation data related to a session (History, Summary).
        Files are NOT deleted - they must be deleted explicitly via file API.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            # Delete history
            await db_session.execute(
                delete(ConversationHistory).where(ConversationHistory.session_id == session_id)
            )
            # Delete summary
            await db_session.execute(
                delete(ConversationSummary).where(ConversationSummary.session_id == session_id)
            )
            # NOTE: GeneratedFile records are NOT deleted here
            # Files must be deleted explicitly via DELETE /api/files/{file_id}
            await db_session.commit()

    async def add_generated_file(
        self,
        session_id: UUID,
        user_id: str,
        file_id: UUID,
        file_type: str,
        filename: str,
        file_path: str,
        size_bytes: int
    ) -> None:
        """Record a generated file in PostgreSQL."""
        try:
            factory = await get_session_factory()
            async with factory() as db_session:
                file_record = GeneratedFile(
                    id=file_id,
                    session_id=session_id,
                    user_id=user_id,
                    file_type=file_type,
                    filename=filename,
                    file_path=file_path,
                    created_at=datetime.utcnow(),
                    size_bytes=size_bytes
                )
                db_session.add(file_record)
                await db_session.commit()
                print(f"[FILES] Recorded file {filename} to DB")
        except Exception as e:
            print(f"[FILES] Failed to record file to DB: {e}")
    
    # ============== Summary Management ==============
    
    async def get_summary(self, session_id: UUID) -> str | None:
        """
        Get the current conversation summary from PostgreSQL.
        """
        try:
            factory = await get_session_factory()
            async with factory() as db_session:
                result = await db_session.execute(
                    select(ConversationSummary)
                    .where(ConversationSummary.session_id == session_id)
                    .order_by(ConversationSummary.created_at.desc())
                    .limit(1)
                )
                db_summary = result.scalar_one_or_none()
                if db_summary:
                    return db_summary.summary
        except Exception as e:
            print(f"[SUMMARY] 从PostgreSQL加载失败: {e}")
        
        return None
    
    async def set_summary(
        self, 
        session_id: UUID, 
        summary: str,
        user_id: str | None = None,
        message_count: int = 0
    ) -> None:
        """
        Set the conversation summary in PostgreSQL.
        """
        if not user_id:
            return  # Need user_id for PostgreSQL storage
        
        try:
            factory = await get_session_factory()
            async with factory() as db_session:
                # Create new summary entry
                db_summary = ConversationSummary(
                    id=uuid4(),
                    session_id=session_id,
                    user_id=user_id,
                    summary=summary,
                    message_range_start=0,
                    message_range_end=message_count,
                    created_at=datetime.utcnow()
                )
                db_session.add(db_summary)
                await db_session.commit()
                print(f"[SUMMARY] 保存到PostgreSQL: {session_id}")
        except Exception as e:
            print(f"[SUMMARY] 保存到PostgreSQL失败: {e}")
    
    async def maybe_summarize(
        self,
        session_id: UUID,
        user_id: str | None = None
    ) -> str | None:
        """
        Check if summarization is needed and perform it if so.
        Also extracts important information to long-term memory if user_id is provided.
        
        Args:
            session_id: Session UUID
            user_id: Optional user ID for long-term memory extraction
        
        Returns:
            New summary if created, None otherwise
        """
        message_count = await self.get_message_count(session_id)
        
        if not self._summarizer.should_summarize(message_count):
            return None
        
        # Get all messages
        messages = await self.get_messages(session_id)
        existing_summary = await self.get_summary(session_id)
        
        # Note: Memory extraction is now model-driven via save_user_memory tool
        # No automatic extraction here
        
        # Perform progressive summarization
        new_summary, recent_messages = await self._summarizer.progressive_summarize(
            messages,
            keep_recent=4
        )
        
        if existing_summary:
            new_summary = f"{existing_summary}\n\n{new_summary}"
        
        # Clear old messages and keep only recent ones
        await self.clear_messages(session_id)
        for msg in recent_messages:
            await self.add_message(session_id, msg)
        
        # Store new summary (persisted to both Redis and PostgreSQL)
        await self.set_summary(session_id, new_summary, user_id=user_id, message_count=message_count)
        
        return new_summary
    
    # ============== Long-term Memory ==============
    
    async def extract_and_save_memories(
        self,
        user_id: str,
        messages: list[BaseMessage]
    ) -> list[dict[str, Any]]:
        """
        Extract important information from messages and save to long-term memory.
        
        Args:
            user_id: User identifier
            messages: Recent messages to analyze
            
        Returns:
            List of extracted memory entries
        """
        if not messages:
            return []
        
        llm = self._get_llm()
        
        # Format messages for analysis
        conversation_text = "\n".join([
            f"{'用户' if isinstance(m, HumanMessage) else 'AI'}: {m.content}"
            for m in messages[-6:]  # Analyze last 6 messages
        ])
        
        try:
            response = await llm.ainvoke([
                SystemMessage(content=MEMORY_EXTRACTION_PROMPT),
                HumanMessage(content=conversation_text)
            ])
            
            # Parse JSON response
            content = response.content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            
            memories = json.loads(content)
            
            if not memories:
                return []
            
            # Generate embeddings for memories
            embeddings_model = self._get_embeddings()
            memory_texts = [mem["content"] for mem in memories]
            embeddings = await embeddings_model.aembed_documents(memory_texts)
            
            # Save to database with embeddings
            factory = await get_session_factory()
            async with factory() as session:
                saved_memories = []
                for i, mem in enumerate(memories):
                    memory_entry = UserMemory(
                        id=uuid4(),
                        user_id=user_id,
                        content=mem["content"],
                        category=mem.get("category", "other"),
                        importance=mem.get("importance", 0.5),
                        embedding=str(embeddings[i]),  # Store as string for pgvector
                        created_at=datetime.utcnow()
                    )
                    session.add(memory_entry)
                    saved_memories.append({
                        "id": str(memory_entry.id),
                        "content": memory_entry.content,
                        "category": memory_entry.category
                    })
                
                await session.commit()
                return saved_memories
                
        except (json.JSONDecodeError, Exception) as e:
            # Log error but don't fail
            print(f"Memory extraction error: {e}")
            return []
    
    async def instant_extract_and_save(
        self,
        user_id: str,
        message: str
    ) -> list[dict[str, Any]]:
        """
        Instantly extract and save memories from a single user message.
        Called on every user message to capture personal info in real-time.
        Thread-safe with duplicate prevention.
        
        Args:
            user_id: User identifier
            message: The user's message text
            
        Returns:
            List of extracted memories (empty if none found)
        """
        # Prevent duplicate extractions for the same message
        message_hash = self._compute_message_hash(user_id, message)
        if message_hash in self._pending_extractions:
            print(f"[INSTANT-SAVE] 跳过重复提取: {message[:30]}...")
            return []
        
        self._pending_extractions.add(message_hash)
        
        try:
            # Use a separate LLM configured for JSON extraction
            from langchain_openai import ChatOpenAI
            extraction_llm = ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url if settings.openai_base_url else None,
                temperature=0,  # More deterministic
                model_kwargs={"response_format": {"type": "json_object"}}  # Force JSON mode
            )
            
            try:
                # Wrap in a simpler prompt that forces JSON
                extraction_prompt = f"""分析这条消息是否包含用户个人信息。按JSON格式回复。

消息: {message}

如果包含个人信息，返回: {{"memories": [{{"content": "用户XXX", "category": "preference"}}]}}
如果不包含，返回: {{"memories": []}}

只输出JSON:"""
                
                response = await extraction_llm.ainvoke(extraction_prompt)
                
                # Check for empty response
                raw_content = response.content
                print(f"[INSTANT-SAVE] LLM原始返回 (长度:{len(raw_content) if raw_content else 0}): {repr(raw_content)[:100]}")
                
                if not raw_content or not raw_content.strip():
                    print("[INSTANT-SAVE] LLM返回空内容，跳过")
                    return []
                
                # Parse JSON response - now expecting {"memories": [...]} format
                content = raw_content.strip()
                
                try:
                    data = json.loads(content)
                    # Handle {"memories": [...]} format
                    if isinstance(data, dict) and "memories" in data:
                        memories = data["memories"]
                    elif isinstance(data, list):
                        memories = data
                    else:
                        print(f"[INSTANT-SAVE] 未预期的JSON格式: {content[:100]}")
                        return []
                except json.JSONDecodeError as e:
                    print(f"[INSTANT-SAVE] JSON解析失败: {e}, 内容: {content[:100]}")
                    return []
                
                if not memories:
                    print("[INSTANT-SAVE] 没有提取到记忆")
                    return []
                
                # Generate embeddings and save
                embeddings_model = self._get_embeddings()
                memory_texts = [mem["content"] for mem in memories]
                embeddings = await embeddings_model.aembed_documents(memory_texts)
                
                factory = await get_session_factory()
                async with factory() as session:
                    saved = []
                    for i, mem in enumerate(memories):
                        # Pass embedding as list directly - pgvector handles it
                        memory_entry = UserMemory(
                            id=uuid4(),
                            user_id=user_id,
                            content=mem["content"],
                            category=mem.get("category", "other"),
                            importance=mem.get("importance", 0.8),
                            embedding=embeddings[i],  # Direct list, pgvector handles conversion
                            created_at=datetime.utcnow()
                        )
                        session.add(memory_entry)
                        saved.append({"content": mem["content"], "category": mem.get("category")})
                    
                    await session.commit()
                    print(f"[INSTANT-SAVE] 保存了 {len(saved)} 条记忆: {saved}")
                    return saved
                    
            except Exception as e:
                print(f"[INSTANT-SAVE] 内部提取错误: {e}")
                return []
                
        except Exception as e:
            print(f"[INSTANT-SAVE] 提取错误: {e}")
            return []
        finally:
            # Clean up pending extraction tracking
            self._pending_extractions.discard(message_hash)
    
    async def retrieve_relevant_memories(
        self,
        user_id: str,
        query: str,
        top_k: int | None = None
    ) -> list[dict[str, Any]]:
        """
        Retrieve relevant long-term memories for a query.
        
        Args:
            user_id: User identifier
            query: Query to match against
            top_k: Number of memories to retrieve
            
        Returns:
            List of relevant memory entries
        """
        top_k = top_k or settings.long_term_memory_top_k
        
        factory = await get_session_factory()
        async with factory() as session:
            # For now, use simple recency + importance based retrieval
            # TODO: Add embedding-based semantic search
            result = await session.execute(
                select(UserMemory)
                .where(UserMemory.user_id == user_id)
                .order_by(UserMemory.importance.desc(), UserMemory.created_at.desc())
                .limit(top_k)
            )
            
            memories = result.scalars().all()
            
            return [
                {
                    "id": str(m.id),
                    "content": m.content,
                    "category": m.category,
                    "importance": m.importance
                }
                for m in memories
            ]
    
    # ============== Context Building ==============
    
    async def _rag_search_memories(
        self,
        user_id: str,
        query: str,
        top_k: int = 3,
        min_similarity: float = 0.25  # Threshold for semantic relevance
    ) -> list[dict[str, Any]]:
        """
        RAG-style semantic search for user memories.
        
        Args:
            user_id: User identifier
            query: User's query to search against
            top_k: Maximum number of results
            min_similarity: Minimum similarity threshold (0-1)
            
        Returns:
            List of relevant memories above similarity threshold
        """
        try:
            from langchain_openai import OpenAIEmbeddings
            from sqlalchemy import text
            from app.memory.storage import get_session_factory
            
            # Generate embedding for user query
            embeddings = OpenAIEmbeddings(
                api_key=settings.openai_api_key,
                model="text-embedding-3-small",
                base_url=settings.openai_base_url if settings.openai_base_url else None
            )
            query_embedding = await embeddings.aembed_query(query)
            
            # Search with pgvector - embedding is now native Vector type
            factory = await get_session_factory()
            async with factory() as session:
                # Format embedding for SQL (f-string to avoid :: conflict with :param)
                embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"
                result = await session.execute(
                    text(f"""
                        SELECT id, content, category, importance,
                               1 - (embedding <=> '{embedding_str}'::vector(1536)) as similarity
                        FROM user_memories
                        WHERE user_id = :user_id
                        AND embedding IS NOT NULL
                        ORDER BY embedding <=> '{embedding_str}'::vector(1536)
                        LIMIT :limit
                    """),
                    {"user_id": user_id, "limit": top_k}
                )
                rows = result.fetchall()
                
                # Filter by similarity threshold
                memories = []
                print(f"[RAG] Query: '{query[:50]}...', Found {len(rows)} total results")
                for row in rows:
                    print(f"[RAG] Result: content='{row.content[:30]}...', similarity={row.similarity}")
                    if row.similarity and row.similarity >= min_similarity:
                        memories.append({
                            "content": row.content,
                            "category": row.category,
                            "similarity": round(row.similarity, 3)
                        })
                
                print(f"[RAG] Returning {len(memories)} memories above threshold {min_similarity}")
                return memories
                
        except Exception as e:
            import traceback
            print(f"[RAG] Memory search error: {e}")
            traceback.print_exc()
            return []
    
    async def build_context(
        self,
        session_id: UUID,
        user_id: str,
        current_query: str
    ) -> tuple[str | None, list[BaseMessage], list[dict[str, Any]]]:
        """
        Build complete context for the AI including summary, messages, and RAG-retrieved memories.
        
        Args:
            session_id: Session UUID
            user_id: User identifier
            current_query: Current user query for RAG retrieval
            
        Returns:
            Tuple of (summary, recent_messages, relevant_memories)
        """
        summary = await self.get_summary(session_id)
        messages = await self.get_messages(session_id, limit=settings.max_conversation_turns * 2)
        
        # Note: Memory search is now model-driven via search_user_memory tool
        # No automatic RAG search here - model decides when to search memories
        memories = []
        
        return summary, messages, memories


# Global memory manager instance
memory_manager = ConversationMemoryManager()
