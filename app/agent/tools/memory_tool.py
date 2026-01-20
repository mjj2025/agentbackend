"""
Memory search tool for AI agent.
Allows the AI to search user's long-term memories using semantic search.
"""
from typing import Any
from uuid import UUID

from langchain_core.tools import tool
from langchain_openai import OpenAIEmbeddings
from sqlalchemy import select, text

from app.config import settings
from app.memory.storage import get_session_factory, UserMemory


# Embeddings model
_embeddings = None


def _get_embeddings() -> OpenAIEmbeddings:
    """Get or create embeddings model."""
    global _embeddings
    if _embeddings is None:
        _embeddings = OpenAIEmbeddings(
            api_key=settings.openai_api_key,
            model="text-embedding-3-small",
            base_url=settings.openai_base_url if settings.openai_base_url else None
        )
    return _embeddings


async def _search_memories_by_embedding(
    user_id: str,
    query: str,
    top_k: int = 5
) -> list[dict[str, Any]]:
    """
    Search memories using vector similarity.
    
    Args:
        user_id: User identifier
        query: Search query
        top_k: Number of results to return
        
    Returns:
        List of matching memories
    """
    # Generate embedding for query
    embeddings = _get_embeddings()
    query_embedding = await embeddings.aembed_query(query)
    
    # Convert embedding list to pgvector format string
    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"
    
    factory = await get_session_factory()
    async with factory() as session:
        # Use pgvector cosine distance operator
        # Pass embedding as literal in SQL to avoid parameter binding issues
        result = await session.execute(
            text(f"""
                SELECT id, content, category, importance, created_at,
                       1 - (embedding::vector(1536) <=> '{embedding_str}'::vector(1536)) as similarity
                FROM user_memories
                WHERE user_id = :user_id
                AND embedding IS NOT NULL
                ORDER BY embedding::vector(1536) <=> '{embedding_str}'::vector(1536)
                LIMIT :limit
            """),
            {
                "user_id": user_id,
                "limit": top_k
            }
        )
        rows = result.fetchall()
        
        return [
            {
                "id": str(row.id),
                "content": row.content,
                "category": row.category,
                "importance": row.importance,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "similarity": round(row.similarity, 3) if row.similarity else 0
            }
            for row in rows
        ]


# Store user_id in context for the tool to use
_current_user_id = None


def set_current_user_id(user_id: str):
    """Set the current user ID for memory searches."""
    global _current_user_id
    _current_user_id = user_id


def get_current_user_id() -> str | None:
    """Get the current user ID."""
    return _current_user_id


@tool
async def search_user_memory(query: str) -> dict[str, Any]:
    """
    搜索用户的长期记忆。这是获取用户历史信息的唯一方式。
    
    **必须使用此工具的场景（强制）：**
    - 用户问"我叫什么"、"我的名字是什么"、"你记得我吗"
    - 用户问"我多大了"、"我的年龄"、"我几岁"
    - 用户问"你还记得..."、"之前告诉你..."、"上次说的..."
    - 用户问"我喜欢什么"、"我的爱好"、"我的兴趣"
    - 任何涉及用户个人信息、偏好、历史的问题
    - 当你不确定用户信息时，应该先搜索记忆
    
    **搜索技巧：**
    - 搜索名字: query="用户的名字"
    - 搜索年龄: query="用户的年龄"
    - 搜索爱好: query="用户的爱好兴趣"
    - 搜索工作: query="用户的职业工作"
    
    Args:
        query: 搜索关键词，描述要查找的信息类型
    
    Returns:
        包含匹配记忆的字典
    """
    user_id = get_current_user_id()
    
    if not user_id:
        return {
            "success": False,
            "message": "无法确定当前用户，无法搜索记忆"
        }
    
    try:
        memories = await _search_memories_by_embedding(user_id, query, top_k=5)
        
        if not memories:
            return {
                "success": True,
                "query": query,
                "memories": [],
                "message": f"没有找到与'{query}'相关的记忆"
            }
        
        return {
            "success": True,
            "query": query,
            "memories": memories,
            "message": f"找到 {len(memories)} 条相关记忆"
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"搜索记忆时出错: {str(e)}"
        }


@tool
async def save_user_memory(
    content: str = None,
    category: str = "personal_info",
    importance: float = 0.8
) -> dict[str, Any]:
    """
    保存用户的重要信息到长期记忆。用户告诉你个人信息时**必须**调用此工具。
    
    **必须使用此工具的场景（强制）：**
    - 用户说"我叫XXX"、"我的名字是XXX" → 保存姓名
    - 用户说"我XX岁"、"我今年XX岁" → 保存年龄
    - 用户说"我喜欢XXX"、"我的爱好是XXX" → 保存偏好
    - 用户说"我是XXX（职业）"、"我在XXX工作" → 保存职业
    - 用户分享任何个人信息、偏好、目标
    
    **保存格式示例：**
    - content="用户叫张三" (姓名)
    - content="用户25岁" (年龄)  
    - content="用户喜欢打篮球和游泳" (爱好)
    - content="用户是Python开发者，在北京工作" (职业)
    
    Args:
        content: 要保存的内容，格式为"用户XXX"。必填！
        category: 分类 - "personal_info"(姓名年龄等), "preference"(爱好偏好), "goal"(目标), "work"(工作职业)
        importance: 重要程度 0.0-1.0，姓名年龄建议1.0，爱好建议0.8
    
    Returns:
        保存结果
    """
    user_id = get_current_user_id()
    
    if not user_id:
        return {
            "success": False,
            "message": "无法确定当前用户，无法保存记忆"
        }
    
    if not content:
        return {
            "success": False,
            "message": "请提供要保存的内容 (content 参数)"
        }
    
    try:
        from uuid import uuid4
        from datetime import datetime
        
        # Generate embedding for the content
        embeddings = _get_embeddings()
        content_embedding = await embeddings.aembed_query(content)
        
        # Save to database - pass list directly for pgvector
        factory = await get_session_factory()
        async with factory() as session:
            memory_entry = UserMemory(
                id=uuid4(),
                user_id=user_id,
                content=content,
                category=category,
                importance=min(max(importance, 0.0), 1.0),  # Clamp to 0-1
                embedding=content_embedding,  # Pass list directly
                created_at=datetime.utcnow()
            )
            session.add(memory_entry)
            await session.commit()
            
            return {
                "success": True,
                "memory_id": str(memory_entry.id),
                "content": content,
                "category": category,
                "message": f"已保存记忆: {content[:50]}..."
            }
            
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"保存记忆时出错: {str(e)}"
        }
