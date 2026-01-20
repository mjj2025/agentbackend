"""
Session management for multi-user concurrent conversations.
Handles session creation, retrieval, and lifecycle management.
"""
import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import select, func

from app.config import settings
from app.memory.storage import Session, ConversationHistory, ConversationSummary, get_session_factory


class SessionData(BaseModel):
    """Internal session data structure."""
    session_id: UUID
    user_id: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    summary: str | None = None
    metadata: dict[str, Any] | None = None
    
    def to_json(self) -> str:
        return self.model_dump_json()
    
    @classmethod
    def from_json(cls, data: str) -> "SessionData":
        return cls.model_validate_json(data)


class SessionManager:
    """
    Manages user sessions with PostgreSQL-backed storage.
    Supports multi-user concurrent access.
    """
    
    def __init__(self):
        pass
    
    async def initialize(self) -> None:
        """Initialize (no-op for PostgreSQL)."""
        pass
    
    async def close(self) -> None:
        """Close connections (no-op)."""
        pass
    
    async def create_session(
        self, 
        user_id: str, 
        metadata: dict[str, Any] | None = None
    ) -> SessionData:
        """
        Create a new session for a user in PostgreSQL.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            # Create new session
            now = datetime.utcnow()
            session_id = uuid4()
            
            new_session = Session(
                id=session_id,
                user_id=user_id,
                created_at=now,
                updated_at=now,
                is_active=1
            )
            db_session.add(new_session)
            await db_session.commit()
            
            return SessionData(
                session_id=session_id,
                user_id=user_id,
                created_at=now,
                updated_at=now,
                message_count=0,
                summary=None,
                metadata=metadata
            )
    
    async def get_session(self, session_id: UUID) -> SessionData | None:
        """
        Retrieve a session by ID from PostgreSQL.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            # Get session info
            result = await db_session.execute(
                select(Session).where(Session.id == session_id, Session.is_active == 1)
            )
            session_row = result.scalar_one_or_none()
            
            if not session_row:
                return None
            
            # Get message count
            count_result = await db_session.execute(
                select(func.count()).select_from(ConversationHistory)
                .where(ConversationHistory.session_id == session_id)
            )
            message_count = count_result.scalar() or 0
            
            # Get latest summary
            summary_result = await db_session.execute(
                select(ConversationSummary)
                .where(ConversationSummary.session_id == session_id)
                .order_by(ConversationSummary.created_at.desc())
                .limit(1)
            )
            summary_row = summary_result.scalar_one_or_none()
            summary = summary_row.summary if summary_row else None
            
            return SessionData(
                session_id=session_row.id,
                user_id=session_row.user_id,
                created_at=session_row.created_at,
                updated_at=session_row.updated_at,
                message_count=message_count,
                summary=summary,
                metadata=None  # Metadata not currently persisted in Session table strictly
            )
    
    async def update_session(
        self, 
        session_id: UUID, 
        message_count: int | None = None,
        summary: str | None = None,
        metadata: dict[str, Any] | None = None
    ) -> SessionData | None:
        """
        Update session timestamp. 
        Note: message_count and summary are now derived from other tables, 
        so passing them here might trigger timestamp update but won't persist them directly to Session table.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            result = await db_session.execute(
                select(Session).where(Session.id == session_id, Session.is_active == 1)
            )
            session_row = result.scalar_one_or_none()
            
            if not session_row:
                return None
            
            session_row.updated_at = datetime.utcnow()
            await db_session.commit()
            
            return await self.get_session(session_id)
    
    async def delete_session(self, session_id: UUID) -> bool:
        """
        Soft-delete a session.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            result = await db_session.execute(
                select(Session).where(Session.id == session_id)
            )
            session_row = result.scalar_one_or_none()
            
            if not session_row:
                return False
            
            session_row.is_active = 0
            await db_session.commit()
            return True
            
    async def get_user_sessions(self, user_id: str) -> list[SessionData]:
        """
        Get all active sessions for a user.
        """
        factory = await get_session_factory()
        async with factory() as db_session:
            result = await db_session.execute(
                select(Session.id)
                .where(Session.user_id == user_id, Session.is_active == 1)
                .order_by(Session.updated_at.desc())
            )
            session_ids = result.scalars().all()
        
        # This is slightly inefficient (N+1 queries), but fine for small session lists
        sessions = []
        for sid in session_ids:
            s_data = await self.get_session(sid)
            if s_data:
                sessions.append(s_data)
        
        return sessions
    
    async def session_exists(self, session_id: UUID) -> bool:
        """Check if a session exists."""
        factory = await get_session_factory()
        async with factory() as db_session:
            result = await db_session.execute(
                select(Session.id).where(Session.id == session_id, Session.is_active == 1)
            )
            return result.first() is not None


# Global session manager instance
session_manager = SessionManager()
