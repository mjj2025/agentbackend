"""
Persistent storage using PostgreSQL for long-term memory and file metadata.
"""
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship
from pgvector.sqlalchemy import Vector

from app.config import settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""
    pass


class UserMemory(Base):
    """Long-term memory entries for users."""
    __tablename__ = "user_memories"
    
    id = Column(PGUUID(as_uuid=True), primary_key=True)
    user_id = Column(String(128), index=True, nullable=False)
    content = Column(Text, nullable=False)
    category = Column(String(64), index=True, nullable=True)
    importance = Column(Float, default=0.5)
    # Use pgvector's native Vector type for efficient similarity search
    embedding = Column(Vector(1536), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_accessed = Column(DateTime, nullable=True)
    access_count = Column(Integer, default=0)
    extra_data = Column(JSON, nullable=True)


class ConversationHistory(Base):
    """Persisted conversation history."""
    __tablename__ = "conversation_histories"
    
    id = Column(PGUUID(as_uuid=True), primary_key=True)
    session_id = Column(PGUUID(as_uuid=True), index=True, nullable=False)
    user_id = Column(String(128), index=True, nullable=False)
    role = Column(String(16), nullable=False)  # user, assistant, system
    content = Column(Text, nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow)
    extra_data = Column(JSON, nullable=True)


class GeneratedFile(Base):
    """Metadata for generated files."""
    __tablename__ = "generated_files"
    
    id = Column(PGUUID(as_uuid=True), primary_key=True)
    session_id = Column(PGUUID(as_uuid=True), index=True, nullable=False)
    user_id = Column(String(128), index=True, nullable=False)
    file_type = Column(String(16), nullable=False)  # ppt, word, excel, pdf
    filename = Column(String(256), nullable=False)
    file_path = Column(String(512), nullable=False)
    size_bytes = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    extra_data = Column(JSON, nullable=True)


class ConversationSummary(Base):
    """Stored conversation summaries."""
    __tablename__ = "conversation_summaries"
    
    id = Column(PGUUID(as_uuid=True), primary_key=True)
    session_id = Column(PGUUID(as_uuid=True), index=True, nullable=False)
    user_id = Column(String(128), index=True, nullable=False)
    summary = Column(Text, nullable=False)
    message_range_start = Column(Integer, nullable=False)
    message_range_end = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Session(Base):
    """Session management for conversations."""
    __tablename__ = "sessions"
    
    id = Column(PGUUID(as_uuid=True), primary_key=True)
    user_id = Column(String(128), index=True, nullable=False)
    title = Column(String(256), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = Column(Integer, default=1)  # 1=active, 0=deleted


# Async engine and session factory
_async_engine = None
_async_session_factory = None


async def get_async_engine():
    """Get or create async SQLAlchemy engine."""
    global _async_engine
    if _async_engine is None:
        _async_engine = create_async_engine(
            settings.database_url,
            echo=settings.is_debug,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20
        )
    return _async_engine


async def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Get or create async session factory."""
    global _async_session_factory
    if _async_session_factory is None:
        engine = await get_async_engine()
        _async_session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False
        )
    return _async_session_factory


async def get_db_session() -> AsyncSession:
    """Get a database session."""
    factory = await get_session_factory()
    async with factory() as session:
        yield session


async def init_database():
    """Initialize database tables."""
    engine = await get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_database():
    """Close database connections."""
    global _async_engine, _async_session_factory
    if _async_engine:
        await _async_engine.dispose()
        _async_engine = None
        _async_session_factory = None
