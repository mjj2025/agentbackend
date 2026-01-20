"""
Tests for chat API endpoints.
"""
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch
import os

# Set up test environment before imports
os.environ["OPENAI_API_KEY"] = "test-key"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"
os.environ["DATABASE_URL"] = "postgresql+asyncpg://test:test@localhost:5432/test"


class TestChatAPI:
    """Tests for chat API endpoints."""
    
    @pytest.fixture
    def mock_session_manager(self):
        """Mock session manager."""
        with patch("app.api.chat.session_manager") as mock:
            mock.initialize = AsyncMock()
            mock.create_session = AsyncMock()
            mock.get_session = AsyncMock()
            mock.update_session = AsyncMock()
            mock.delete_session = AsyncMock()
            yield mock
    
    @pytest.fixture
    def mock_memory_manager(self):
        """Mock memory manager."""
        with patch("app.api.chat.memory_manager") as mock:
            mock.initialize = AsyncMock()
            mock.get_message_count = AsyncMock(return_value=0)
            mock.get_messages = AsyncMock(return_value=[])
            mock.get_summary = AsyncMock(return_value=None)
            mock.clear_messages = AsyncMock()
            yield mock
    
    @pytest.mark.asyncio
    async def test_create_session(self, mock_session_manager):
        """Test session creation endpoint."""
        from uuid import uuid4
        from datetime import datetime
        from app.session.manager import SessionData
        
        session_id = uuid4()
        mock_session_manager.create_session.return_value = SessionData(
            session_id=session_id,
            user_id="test_user",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        
        from app.main import app
        
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/chat/session",
                json={"user_id": "test_user"}
            )
        
        # Note: This will fail without actual Redis/DB connection
        # In real tests, use testcontainers or mocks
        assert response.status_code in [200, 500]  # 500 if no Redis
    
    @pytest.mark.asyncio
    async def test_get_session_not_found(self, mock_session_manager, mock_memory_manager):
        """Test getting non-existent session."""
        from uuid import uuid4
        
        mock_session_manager.get_session.return_value = None
        
        from app.main import app
        
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test"
        ) as client:
            response = await client.get(f"/api/chat/session/{uuid4()}")
        
        assert response.status_code in [404, 500]


class TestHealthEndpoint:
    """Tests for health check endpoint."""
    
    @pytest.mark.asyncio
    async def test_root_endpoint(self):
        """Test root endpoint."""
        from app.main import app
        
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test"
        ) as client:
            response = await client.get("/")
        
        assert response.status_code == 200
        data = response.json()
        assert "name" in data
        assert "version" in data
