"""
FastAPI Application Entry Point

Multi-user AI conversation API with:
- LangChain-powered agent with tool calling
- Memory management (short-term + long-term)
- Conversation summarization
- File generation (PPT, Word, Excel, PDF)
- Web search integration
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat_router, files_router
from app.config import settings
from app.memory import close_database, init_database, memory_manager
from app.session import session_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown."""
    # Startup
    print("🚀 Starting Agentic Backend...")
    
    # Ensure directories exist
    settings.generated_files_dir.mkdir(parents=True, exist_ok=True)
    Path("data").mkdir(parents=True, exist_ok=True)
    
    # Initialize connections
    await session_manager.initialize()
    await memory_manager.initialize()
    
    # Initialize database (create tables)
    try:
        await init_database()
        print("✅ Database initialized")
    except Exception as e:
        print(f"❌ Database initialization failed: {e}")
        print("   (CRITICAL: Application requires PostgreSQL to function)")
    
    print(f"✅ Server ready at http://{settings.host}:{settings.port}")
    print(f"📚 API docs at http://{settings.host}:{settings.port}/docs")
    
    yield
    
    # Shutdown
    print("\n🛑 Shutting down...")
    await session_manager.close()
    await memory_manager.close()
    await close_database()
    print("👋 Goodbye!")


# Create FastAPI application
app = FastAPI(
    title="Agentic Backend API",
    description="""
## Multi-User AI Conversation API

A powerful AI conversation backend built with FastAPI and LangChain.

### Features

- 🤖 **AI Conversations**: Chat with GPT-5.2 powered AI assistant
- 🧠 **Smart Memory**: Automatic long-term memory for important information
- 📝 **Summarization**: Automatic conversation summarization to maintain context
- 📄 **File Generation**: Create PPT, Word, Excel, and PDF documents
- 🔍 **Web Search**: Search the internet for current information
- 👥 **Multi-User**: Support for concurrent users with isolated sessions

### Endpoints

- `POST /api/chat/session` - Create a new conversation session
- `POST /api/chat/message` - Send a message and get AI response
- `GET /api/chat/history/{session_id}` - Get conversation history
- `WS /api/chat/ws/{session_id}` - WebSocket for streaming chat
- `GET /api/files/{file_id}` - Download generated files
    """,
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(chat_router)
app.include_router(files_router)


@app.get("/", tags=["root"])
async def root():
    """Root endpoint with API information."""
    return {
        "name": "Agentic Backend API",
        "version": "0.1.0",
        "status": "running",
        "docs": "/docs",
        "features": [
            "Multi-user concurrent conversations",
            "Long-term memory with auto-extraction",
            "Conversation summarization",
            "File generation (PPT, Word, Excel, PDF)",
            "Web search integration"
        ]
    }


@app.get("/health", tags=["health"])
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "redis": await _check_redis(),
        "model": settings.openai_model
    }


async def _check_redis() -> str:
    """Check Redis connection status."""
    try:
        await session_manager._redis.ping()
        return "connected"
    except Exception:
        return "disconnected"


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.is_debug
    )
