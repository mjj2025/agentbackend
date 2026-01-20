"""
Chat API endpoints for multi-user conversation management.
"""
import json
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse

from app.agent import conversation_agent
from app.memory import memory_manager
from app.models import (
    ChatHistory,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    MemoryInfo,
    SessionCreate,
    SessionDelete,
    SessionInfo,
)
from app.session import session_manager

router = APIRouter(prefix="/api/chat", tags=["chat"])


# ============== Session Management ==============

@router.post("/session", response_model=SessionInfo)
async def create_session(request: SessionCreate) -> SessionInfo:
    """
    Create a new chat session for a user.
    
    Each user can have multiple concurrent sessions, up to the configured limit.
    """
    session = await session_manager.create_session(
        user_id=request.user_id,
        metadata=request.metadata
    )
    
    return SessionInfo(
        session_id=session.session_id,
        user_id=session.user_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=session.message_count,
        summary=session.summary,
        metadata=session.metadata
    )


@router.get("/session/{session_id}", response_model=SessionInfo)
async def get_session(session_id: UUID) -> SessionInfo:
    """Get session information by ID."""
    session = await session_manager.get_session(session_id)
    
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    message_count = await memory_manager.get_message_count(session_id)
    
    return SessionInfo(
        session_id=session.session_id,
        user_id=session.user_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=message_count,
        summary=session.summary,
        metadata=session.metadata
    )


@router.delete("/session/{session_id}", response_model=SessionDelete)
async def delete_session(session_id: UUID) -> SessionDelete:
    """Delete a chat session and its associated data (cascading delete)."""
    # Soft delete session record
    deleted = await session_manager.delete_session(session_id)
    
    # Hard delete all related data (history, summary, generated files)
    # Even if session record was already deleted/missing, we clean up potential orphans
    await memory_manager.delete_session_data(session_id)
    
    return SessionDelete(
        session_id=session_id,
        deleted=deleted,
        message=f"Session {'deleted' if deleted else 'not found'} and related data cleared"
    )


@router.get("/sessions/{user_id}", response_model=list[SessionInfo])
async def get_user_sessions(user_id: str) -> list[SessionInfo]:
    """Get all sessions for a user."""
    sessions = await session_manager.get_user_sessions(user_id)
    
    result = []
    for session in sessions:
        message_count = await memory_manager.get_message_count(session.session_id)
        result.append(SessionInfo(
            session_id=session.session_id,
            user_id=session.user_id,
            created_at=session.created_at,
            updated_at=session.updated_at,
            message_count=message_count,
            summary=session.summary,
            metadata=session.metadata
        ))
    
    return result


# ============== Chat Operations ==============

@router.post("/message", response_model=ChatResponse)
async def send_message(request: ChatRequest) -> ChatResponse:
    """
    Send a message and get AI response.
    
    This endpoint processes the message synchronously and returns the complete response.
    For streaming responses, use the WebSocket endpoint or set stream=true.
    """
    import traceback
    
    try:
        # Verify session exists
        session = await session_manager.get_session(request.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        
        if request.stream:
            # Return streaming response
            async def generate():
                async for chunk in conversation_agent.chat_stream(
                    session_id=request.session_id,
                    user_id=session.user_id,
                    message=request.message,
                    memory=memory_manager
                ):
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
            
            return StreamingResponse(
                generate(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                }
            )
        
        # Non-streaming response
        result = await conversation_agent.chat(
            session_id=request.session_id,
            user_id=session.user_id,
            message=request.message,
            memory=memory_manager
        )
        
        # Update session
        message_count = await memory_manager.get_message_count(request.session_id)
        await session_manager.update_session(
            session_id=request.session_id,
            message_count=message_count
        )
        
        return ChatResponse(
            session_id=request.session_id,
            message=ChatMessage(
                role="assistant",
                content=result["message"],
                timestamp=datetime.utcnow()
            ),
            tool_calls=result.get("tool_calls"),
            generated_files=result.get("generated_files"),
            memory_updated=result.get("memory_updated", False)
        )
    except HTTPException:
        raise
    except Exception as e:
        error_detail = f"{type(e).__name__}: {str(e)}\n{traceback.format_exc()}"
        print(f"❌ Chat error: {error_detail}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history/{session_id}", response_model=ChatHistory)
async def get_chat_history(session_id: UUID, limit: int = 50) -> ChatHistory:
    """
    Get chat history for a session.
    
    Returns recent messages and any current summary.
    """
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    messages = await memory_manager.get_messages(session_id, limit=limit)
    summary = await memory_manager.get_summary(session_id)
    
    chat_messages = []
    for msg in messages:
        role = "user" if msg.__class__.__name__ == "HumanMessage" else "assistant"
        chat_messages.append(ChatMessage(
            role=role,
            content=msg.content,
            timestamp=datetime.utcnow()  # Note: actual timestamp not stored
        ))
    
    return ChatHistory(
        session_id=session_id,
        messages=chat_messages,
        summary=summary,
        total_messages=len(chat_messages)
    )


@router.get("/memory/{session_id}", response_model=MemoryInfo)
async def get_memory_info(session_id: UUID) -> MemoryInfo:
    """Get memory state information for a session."""
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    message_count = await memory_manager.get_message_count(session_id)
    summary = await memory_manager.get_summary(session_id)
    memories = await memory_manager.retrieve_relevant_memories(session.user_id, "")
    
    # Estimate token count (rough approximation)
    messages = await memory_manager.get_messages(session_id)
    total_chars = sum(len(m.content) for m in messages)
    if summary:
        total_chars += len(summary)
    token_estimate = total_chars // 4  # Rough estimate
    
    return MemoryInfo(
        session_id=session_id,
        short_term_messages=message_count,
        long_term_entries=len(memories),
        current_summary=summary,
        context_tokens_estimate=token_estimate
    )


@router.delete("/history/{session_id}")
async def clear_chat_history(session_id: UUID) -> dict[str, Any]:
    """Clear chat history for a session while keeping the session active."""
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    await memory_manager.clear_messages(session_id)
    await session_manager.update_session(session_id, message_count=0, summary=None)
    
    return {"session_id": str(session_id), "cleared": True}


# ============== WebSocket ==============

@router.websocket("/ws/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: UUID):
    """
    WebSocket endpoint for real-time streaming chat.
    
    Messages should be JSON with format: {"message": "user message here"}
    """
    await websocket.accept()
    
    # Verify session
    session = await session_manager.get_session(session_id)
    if not session:
        await websocket.send_json({"type": "error", "content": "Session not found"})
        await websocket.close(code=4004)
        return
    
    try:
        while True:
            # Receive message
            data = await websocket.receive_json()
            message = data.get("message", "")
            
            if not message:
                await websocket.send_json({
                    "type": "error",
                    "content": "Message cannot be empty"
                })
                continue
            
            # Stream response
            async for chunk in conversation_agent.chat_stream(
                session_id=session_id,
                user_id=session.user_id,
                message=message,
                memory=memory_manager
            ):
                await websocket.send_json(chunk)
            
            # Update session
            message_count = await memory_manager.get_message_count(session_id)
            await session_manager.update_session(
                session_id=session_id,
                message_count=message_count
            )
            
    except WebSocketDisconnect:
        pass
    except Exception as e:
        await websocket.send_json({"type": "error", "content": str(e)})
        await websocket.close(code=4000)
