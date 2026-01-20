"""
Pydantic models and schemas for API request/response validation.
"""
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class FileType(str, Enum):
    """Supported file types for generation."""
    PPT = "ppt"
    WORD = "word"
    EXCEL = "excel"
    PDF = "pdf"


# ============== Session Schemas ==============

class SessionCreate(BaseModel):
    """Request to create a new chat session."""
    user_id: str = Field(..., min_length=1, max_length=128, description="Unique user identifier")
    metadata: dict[str, Any] | None = Field(default=None, description="Optional session metadata")


class SessionInfo(BaseModel):
    """Information about a chat session."""
    session_id: UUID
    user_id: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    summary: str | None = None
    metadata: dict[str, Any] | None = None

    class Config:
        from_attributes = True


class SessionDelete(BaseModel):
    """Response after deleting a session."""
    session_id: UUID
    deleted: bool
    message: str


# ============== Chat Schemas ==============

class ChatMessage(BaseModel):
    """A single chat message."""
    role: str = Field(..., pattern="^(user|assistant|system)$")
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] | None = None


class ChatRequest(BaseModel):
    """Request to send a chat message."""
    session_id: UUID
    message: str = Field(..., min_length=1, max_length=32000, description="User message content")
    stream: bool = Field(default=False, description="Whether to stream the response")


class ChatResponse(BaseModel):
    """Response containing AI reply."""
    session_id: UUID
    message: ChatMessage
    tool_calls: list[dict[str, Any]] | None = None
    generated_files: list[dict[str, Any]] | None = None  # Simplified dict format
    memory_updated: bool = False


class ChatHistory(BaseModel):
    """Chat history for a session."""
    session_id: UUID
    messages: list[ChatMessage]
    summary: str | None = None
    total_messages: int


# ============== File Schemas ==============

class GeneratedFileInfo(BaseModel):
    """Simplified file info returned from tool calls."""
    file_id: str
    filename: str
    file_type: str
    download_url: str


class FileInfo(BaseModel):
    """Full information about a generated file."""
    file_id: UUID
    session_id: UUID
    file_type: FileType
    filename: str
    download_url: str
    created_at: datetime
    size_bytes: int | None = None

    class Config:
        from_attributes = True


class FileList(BaseModel):
    """List of files in a session."""
    session_id: UUID
    files: list[FileInfo]
    total: int


# ============== Memory Schemas ==============

class MemoryEntry(BaseModel):
    """A long-term memory entry."""
    memory_id: UUID
    user_id: str
    content: str
    category: str | None = None
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    created_at: datetime
    last_accessed: datetime | None = None


class MemoryInfo(BaseModel):
    """Summary of memory state for a session."""
    session_id: UUID
    short_term_messages: int
    long_term_entries: int
    current_summary: str | None = None
    context_tokens_estimate: int


# ============== WebSocket Schemas ==============

class WSMessage(BaseModel):
    """WebSocket message format."""
    type: str = Field(..., pattern="^(message|status|error|file|done)$")
    content: str | dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# Forward reference update
ChatResponse.model_rebuild()
