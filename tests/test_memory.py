"""
Tests for memory management.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
import os

# Set up test environment
os.environ["OPENAI_API_KEY"] = "test-key"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"

from langchain_core.messages import HumanMessage, AIMessage


class TestConversationSummarizer:
    """Tests for conversation summarizer."""
    
    def test_should_summarize_below_threshold(self):
        """Test that summarization is not triggered below threshold."""
        from app.memory.summarizer import ConversationSummarizer
        
        summarizer = ConversationSummarizer()
        assert summarizer.should_summarize(5, threshold=10) is False
    
    def test_should_summarize_above_threshold(self):
        """Test that summarization is triggered above threshold."""
        from app.memory.summarizer import ConversationSummarizer
        
        summarizer = ConversationSummarizer()
        assert summarizer.should_summarize(10, threshold=8) is True
    
    def test_format_messages(self):
        """Test message formatting for summary."""
        from app.memory.summarizer import ConversationSummarizer
        
        summarizer = ConversationSummarizer()
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi there!")
        ]
        
        formatted = summarizer._format_messages_for_summary(messages)
        assert "用户: Hello" in formatted
        assert "AI助手: Hi there!" in formatted


class TestMemoryManager:
    """Tests for memory manager."""
    
    @pytest.fixture
    def mock_redis(self):
        """Create mock Redis client."""
        mock = MagicMock()
        mock.rpush = AsyncMock()
        mock.lrange = AsyncMock(return_value=[])
        mock.llen = AsyncMock(return_value=0)
        mock.get = AsyncMock(return_value=None)
        mock.setex = AsyncMock()
        mock.delete = AsyncMock()
        mock.expire = AsyncMock()
        return mock
    
    @pytest.mark.asyncio
    async def test_add_message(self, mock_redis):
        """Test adding a message to memory."""
        from app.memory.manager import ConversationMemoryManager
        
        manager = ConversationMemoryManager(redis_client=mock_redis)
        session_id = uuid4()
        message = HumanMessage(content="Test message")
        
        await manager.add_message(session_id, message)
        
        mock_redis.rpush.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_get_messages_empty(self, mock_redis):
        """Test getting messages from empty session."""
        from app.memory.manager import ConversationMemoryManager
        
        manager = ConversationMemoryManager(redis_client=mock_redis)
        session_id = uuid4()
        
        messages = await manager.get_messages(session_id)
        
        assert messages == []
    
    @pytest.mark.asyncio
    async def test_message_serialization(self, mock_redis):
        """Test message serialization/deserialization."""
        from app.memory.manager import ConversationMemoryManager
        
        manager = ConversationMemoryManager(redis_client=mock_redis)
        
        original = HumanMessage(content="Hello world")
        serialized = manager._serialize_message(original)
        deserialized = manager._deserialize_message(serialized)
        
        assert deserialized.content == original.content
        assert isinstance(deserialized, HumanMessage)


class TestSessionManager:
    """Tests for session manager."""
    
    @pytest.fixture
    def mock_redis(self):
        """Create mock Redis client."""
        mock = MagicMock()
        mock.scard = AsyncMock(return_value=0)
        mock.setex = AsyncMock()
        mock.sadd = AsyncMock()
        mock.expire = AsyncMock()
        mock.get = AsyncMock(return_value=None)
        mock.delete = AsyncMock()
        mock.srem = AsyncMock()
        mock.smembers = AsyncMock(return_value=set())
        mock.exists = AsyncMock(return_value=0)
        return mock
    
    @pytest.mark.asyncio
    async def test_create_session(self, mock_redis):
        """Test session creation."""
        from app.session.manager import SessionManager
        
        manager = SessionManager(redis_client=mock_redis)
        session = await manager.create_session("test_user")
        
        assert session.user_id == "test_user"
        assert session.session_id is not None
        mock_redis.setex.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_get_session_not_found(self, mock_redis):
        """Test getting non-existent session."""
        from app.session.manager import SessionManager
        
        manager = SessionManager(redis_client=mock_redis)
        session = await manager.get_session(uuid4())
        
        assert session is None
    
    @pytest.mark.asyncio
    async def test_session_exists(self, mock_redis):
        """Test session existence check."""
        from app.session.manager import SessionManager
        
        manager = SessionManager(redis_client=mock_redis)
        exists = await manager.session_exists(uuid4())
        
        assert exists is False
