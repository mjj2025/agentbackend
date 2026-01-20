"""
Conversation summarizer for maintaining context in long conversations.
Uses LLM to create progressive summaries when conversation exceeds threshold.
"""
from datetime import datetime
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.config import settings


SUMMARY_SYSTEM_PROMPT = """你是一个专业的对话总结助手。你的任务是将对话历史浓缩成简洁但全面的摘要。

总结时请注意：
1. 保留关键信息：用户的需求、重要决定、关键事实
2. 保留用户透露的个人信息（姓名、偏好等）
3. 保留未完成的任务或待办事项
4. 使用客观的第三人称视角
5. 摘要应该足够详细，让新的对话可以无缝继续

输出格式：直接输出摘要内容，不要添加任何前缀或解释。"""

SUMMARY_USER_PROMPT = """请将以下对话总结成一个简洁但全面的摘要：

{conversation}

注意：保留所有重要的上下文信息，特别是用户的需求和偏好。"""


class ConversationSummarizer:
    """
    Handles conversation summarization for long conversations.
    Creates progressive summaries to maintain context while reducing token usage.
    """
    
    def __init__(self, llm: ChatOpenAI | None = None):
        self._llm = llm
    
    def _get_llm(self) -> ChatOpenAI:
        """Get or create the LLM instance."""
        if self._llm is None:
            self._llm = ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                temperature=0.3,  # Lower temperature for more consistent summaries
                max_tokens=1024
            )
        return self._llm
    
    def _format_messages_for_summary(self, messages: list[BaseMessage]) -> str:
        """Format messages into a readable conversation format."""
        formatted_parts = []
        
        for msg in messages:
            if isinstance(msg, HumanMessage):
                role = "用户"
            elif isinstance(msg, AIMessage):
                role = "AI助手"
            elif isinstance(msg, SystemMessage):
                continue  # Skip system messages in summary
            else:
                role = "系统"
            
            content = msg.content
            if len(content) > 500:
                content = content[:500] + "..."
            
            formatted_parts.append(f"{role}: {content}")
        
        return "\n\n".join(formatted_parts)
    
    async def summarize(
        self,
        messages: list[BaseMessage],
        existing_summary: str | None = None
    ) -> str:
        """
        Create a summary of the conversation.
        
        Args:
            messages: List of messages to summarize
            existing_summary: Previous summary to incorporate
            
        Returns:
            Summary string
        """
        if not messages:
            return existing_summary or ""
        
        llm = self._get_llm()
        
        # Format conversation
        conversation_text = self._format_messages_for_summary(messages)
        
        # Include existing summary if present
        if existing_summary:
            conversation_text = f"[之前的对话摘要]\n{existing_summary}\n\n[新的对话内容]\n{conversation_text}"
        
        # Create summary request
        summary_messages = [
            SystemMessage(content=SUMMARY_SYSTEM_PROMPT),
            HumanMessage(content=SUMMARY_USER_PROMPT.format(conversation=conversation_text))
        ]
        
        response = await llm.ainvoke(summary_messages)
        return response.content.strip()
    
    def should_summarize(
        self,
        message_count: int,
        threshold: int | None = None
    ) -> bool:
        """
        Check if conversation should be summarized.
        
        Args:
            message_count: Current number of messages
            threshold: Custom threshold (uses settings default if None)
            
        Returns:
            True if summarization is needed
        """
        threshold = threshold or settings.summary_threshold
        return message_count >= threshold
    
    async def progressive_summarize(
        self,
        all_messages: list[BaseMessage],
        keep_recent: int = 4
    ) -> tuple[str, list[BaseMessage]]:
        """
        Perform progressive summarization, keeping recent messages intact.
        
        Args:
            all_messages: All conversation messages
            keep_recent: Number of recent messages to keep verbatim
            
        Returns:
            Tuple of (summary, recent_messages_to_keep)
        """
        if len(all_messages) <= keep_recent:
            return "", all_messages
        
        # Split messages
        messages_to_summarize = all_messages[:-keep_recent]
        recent_messages = all_messages[-keep_recent:]
        
        # Create summary
        summary = await self.summarize(messages_to_summarize)
        
        return summary, recent_messages


# Global summarizer instance
conversation_summarizer = ConversationSummarizer()
