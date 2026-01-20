"""
LangChain Agent implementation with tools for file generation and web search.
Supports streaming responses and tool calling.
"""
from typing import Any, AsyncGenerator
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model

from app.agent.tools import ALL_TOOLS, set_current_user_id
from app.config import settings
from app.memory.manager import ConversationMemoryManager, memory_manager

SYSTEM_PROMPT = """你是AI助手，可调用工具完成任务。

工具：generate_ppt/word/excel/pdf/mindmap, web_search, get_current_date, save_user_memory, search_user_memory

规则：
- 生成文件时直接调用工具，不要只给文案
- 查实时信息时：先调用get_current_date获取日期，再调用web_search（最多2-3次搜索即可）
- **重要：搜索1-2次后就根据结果回答用户，不要无限循环搜索**
- 用户说个人信息时调用save_user_memory保存

{memory_context}"""

class ConversationAgent:
    """
    AI conversation agent with tool calling capabilities.
    Integrates with memory management for context persistence.
    """
    
    def __init__(
        self,
        memory_manager: ConversationMemoryManager | None = None,
        llm: ChatOpenAI | None = None
    ):
        self._memory = memory_manager or memory_manager
        self._llm = llm
        self._tools = ALL_TOOLS
    
    def _get_llm(self) -> ChatOpenAI:
        """Get or create LLM instance with tool binding."""
        if self._llm is None:
            self._llm = init_chat_model(
                model=settings.openai_model,
                model_provider="openai",
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                temperature=0.1,
                streaming=True,
                use_responses_api=True
            )
        return self._llm
    
    def _build_memory_context(
        self,
        summary: str | None,
        memories: list[dict[str, Any]]
    ) -> str:
        """Build memory context string for the system prompt."""
        parts = []
        
        # Put memories FIRST and make them VERY prominent
        if memories:
            memory_texts = [f"• {m['content']}" for m in memories]
            parts.append(
                "⚠️ 重要提醒 - 关于这位用户你已知道的信息（必须使用这些信息回答）：\n" + 
                "\n".join(memory_texts)
            )
        
        if summary:
            parts.append(f"[本轮对话摘要]\n{summary}")
        
        if parts:
            return "\n\n".join(parts)
        return ""
    
    async def chat(
        self,
        session_id: UUID,
        user_id: str,
        message: str,
        memory: ConversationMemoryManager | None = None
    ) -> dict[str, Any]:
        """
        Process a chat message and return the AI response.
        
        Args:
            session_id: Session UUID
            user_id: User identifier
            message: User message
            memory: Optional memory manager instance
            
        Returns:
            Response dict with message, tool_calls, and generated_files
        """
        mem = memory or self._memory
        
        # Set user context for memory search tool
        set_current_user_id(user_id)
        
        # Build context from memory
        summary, history_messages, memories = await mem.build_context(
            session_id, user_id, message
        )
        
        # Add user message to memory
        user_msg = HumanMessage(content=message)
        await mem.add_message(session_id, user_msg)

        # Build memory context
        memory_context = self._build_memory_context(summary, memories)
        
        # Debug: show memory context
        if memory_context:
            print(f"[DEBUG] Memory context:\n{memory_context}")
        
        # Create prompt (without memory context - will add separately)
        system_prompt = SYSTEM_PROMPT.format(memory_context="")
        
        # Build messages for LLM
        messages = [SystemMessage(content=system_prompt)]
        messages.extend(history_messages)
        
        # CRITICAL: Inject memories as an AI message at conversation start
        if memories:
            memory_texts = [m['content'] for m in memories]
            from langchain_core.messages import AIMessage as LangchainAIMessage
            memory_ack = LangchainAIMessage(
                content=f"（我的长期记忆：{'; '.join(memory_texts)}）"
            )
            messages.insert(1, memory_ack)
            print(f"[DEBUG] 注入记忆作为AI消息: {memory_texts}")
        else:
            print(f"[DEBUG] 没有找到记忆")
        
        messages.append(user_msg)
        
        # Create agent using LangChain 1.0+ pattern
        llm = self._get_llm()
        agent = create_agent(llm, self._tools, system_prompt=system_prompt)
        
        # Invoke agent
        result = await agent.ainvoke({"messages": messages})
        
        # Debug: print result structure
        print(f"[DEBUG] Result type: {type(result)}, keys: {result.keys() if hasattr(result, 'keys') else 'N/A'}")
        
        # Extract response from agent result
        response_messages = result.get("messages", [])
        
        # Find tool calls and final response
        tool_results = []
        generated_files = []
        response_content = ""
        
        # Debug: print all response messages
        print(f"[DEBUG] Total response messages: {len(response_messages)}")
        for i, msg in enumerate(response_messages):
            msg_type = type(msg).__name__
            content_preview = getattr(msg, 'content', '')[:80] if hasattr(msg, 'content') and msg.content else 'N/A'
            has_tool_calls = hasattr(msg, 'tool_calls') and bool(msg.tool_calls)
            print(f"[DEBUG] Msg[{i}] type={msg_type}, has_tool_calls={has_tool_calls}, content={content_preview}")
        
        for msg in response_messages:
            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                for tool_call in msg.tool_calls:
                    tool_name = tool_call.get("name")
                    tool_args = tool_call.get("args", {})
                    print(f"[DEBUG] Agent tool call: {tool_name}, args: {tool_args}")
                    
                    # Find result in subsequent messages
                    for rmsg in response_messages:
                        if hasattr(rmsg, 'name') and rmsg.name == tool_name:
                            result_dict = {"tool": tool_name, "args": tool_args, "result": rmsg.content}
                            tool_results.append(result_dict)
                            
                            # Check for generated files
                            try:
                                import json
                                file_result = json.loads(rmsg.content) if isinstance(rmsg.content, str) else rmsg.content
                                if isinstance(file_result, dict) and file_result.get("success") and file_result.get("file_id"):
                                    await mem.add_generated_file(
                                        session_id=session_id,
                                        user_id=user_id,
                                        file_id=UUID(file_result["file_id"]),
                                        file_type=file_result.get("file_type", "other"),
                                        filename=file_result["filename"],
                                        file_path=file_result.get("file_path", ""),
                                        size_bytes=file_result.get("size_bytes", 0)
                                    )
                                    generated_files.append({
                                        "file_id": file_result["file_id"],
                                        "filename": file_result["filename"],
                                        "file_type": file_result["file_type"]
                                    })
                            except Exception as e:
                                print(f"[AGENT] Error processing file result: {e}")
            
            # Get final assistant message content - only from AIMessage types
            msg_type = type(msg).__name__
            if msg_type == 'AIMessage':
                raw_content = getattr(msg, 'content', None)
                has_tc = hasattr(msg, 'tool_calls') and bool(msg.tool_calls)
                
                # Handle different content types
                if isinstance(raw_content, str) and raw_content:
                    content_str = raw_content
                elif isinstance(raw_content, list):
                    # Responses API may return list of content blocks
                    text_parts = []
                    for item in raw_content:
                        if isinstance(item, dict) and item.get('type') == 'text':
                            text_parts.append(item.get('text', ''))
                        elif isinstance(item, str):
                            text_parts.append(item)
                    content_str = ''.join(text_parts)
                else:
                    content_str = str(raw_content) if raw_content else ''
                
                print(f"[DEBUG] AIMessage: has_tool_calls={has_tc}, content_type={type(raw_content).__name__}, content_len={len(content_str)}")
                
                # Skip if content is too short and has tool_calls (likely just greeting before tool call)
                if content_str and (not has_tc or len(content_str) >= 20):
                    response_content = content_str
                    print(f"[DEBUG] Set response_content: '{content_str[:50]}...'")
        
        # Fallback if no response found
        if not response_content:
            response_content = "抱歉，我无法处理您的请求。请重试。"
        
        # Add AI response to memory
        ai_msg = AIMessage(content=response_content)
        await mem.add_message(session_id, ai_msg)
        
        # Check if summarization is needed (also extracts long-term memories)
        new_summary = await mem.maybe_summarize(session_id, user_id)
        
        # Extract and save important memories (async, don't wait)
        # This runs in background to not block response
        recent_messages = [user_msg, ai_msg]
        
        return {
            "message": response_content,
            "tool_calls": tool_results if tool_results else None,
            "generated_files": generated_files if generated_files else None,
            "memory_updated": new_summary is not None
        }
    
    async def chat_stream(
        self,
        session_id: UUID,
        user_id: str,
        message: str,
        memory: ConversationMemoryManager | None = None
    ) -> AsyncGenerator[dict[str, Any], None]:
        """
        Stream a chat response using Agent's built-in multi-round tool support.
        """
        import time
        start_time = time.time()
        
        mem = memory or self._memory
        
        # Set user context for memory search tool
        set_current_user_id(user_id)
        
        # Build context from memory
        t1 = time.time()
        summary, history_messages, memories = await mem.build_context(
            session_id, user_id, message
        )
        print(f"[TIMING] build_context: {(time.time() - t1)*1000:.0f}ms")
        
        # Add user message to memory
        t2 = time.time()
        user_msg = HumanMessage(content=message)
        await mem.add_message(session_id, user_msg)
        print(f"[TIMING] add_user_message: {(time.time() - t2)*1000:.0f}ms")

        # Build memory context
        memory_context = self._build_memory_context(summary, memories)
        
        # Create system prompt
        system_prompt = SYSTEM_PROMPT.format(memory_context=memory_context)
        
        # Build messages for agent
        messages = [SystemMessage(content=system_prompt)]
        messages.extend(history_messages)
        messages.append(user_msg)
        
        print(f"[DEBUG-STREAM] Starting agent stream with {len(messages)} messages")
        
        # Create agent (same as chat method - handles multi-round automatically)
        t3 = time.time()
        llm = self._get_llm()
        agent = create_agent(llm, self._tools, system_prompt=system_prompt)
        print(f"[TIMING] create_agent: {(time.time() - t3)*1000:.0f}ms")
        
        # Track state
        full_content = ""
        generated_files = []
        tool_results = []
        first_token_time = None
        
        try:
            # Use astream_events for fine-grained streaming control
            t4 = time.time()
            print(f"[TIMING] Total setup before LLM call: {(t4 - start_time)*1000:.0f}ms")
            
            # Limit recursion to prevent infinite tool calling loops
            config = {"recursion_limit": 10}  # Max 10 agent cycles
            async for event in agent.astream_events({"messages": messages}, version="v2", config=config):
                event_type = event.get("event")
                
                # Handle streaming tokens
                if event_type == "on_chat_model_stream":
                    chunk = event.get("data", {}).get("chunk")
                    if chunk and hasattr(chunk, 'content') and chunk.content:
                        raw_content = chunk.content
                        if isinstance(raw_content, str):
                            content_str = raw_content
                        elif isinstance(raw_content, list):
                            text_parts = []
                            for item in raw_content:
                                if isinstance(item, dict) and item.get('type') == 'text':
                                    text_parts.append(item.get('text', ''))
                                elif isinstance(item, str):
                                    text_parts.append(item)
                            content_str = ''.join(text_parts)
                        else:
                            content_str = str(raw_content) if raw_content else ''
                        
                        if content_str:
                            if first_token_time is None:
                                first_token_time = time.time()
                                print(f"[TIMING] Time to first token: {(first_token_time - t4)*1000:.0f}ms")
                            full_content += content_str
                            yield {"type": "content", "content": content_str}
                
                # Handle tool calls
                elif event_type == "on_tool_start":
                    tool_name = event.get("name", "unknown")
                    tool_input = event.get("data", {}).get("input", {})
                    tool_start_times = getattr(self, '_tool_start_times', {})
                    tool_start_times[tool_name] = time.time()
                    self._tool_start_times = tool_start_times
                    print(f"[TIMING] Tool {tool_name} started")
                    yield {"type": "status", "content": f"正在调用 {tool_name}..."}
                
                elif event_type == "on_tool_end":
                    tool_name = event.get("name", "unknown")
                    tool_output = event.get("data", {}).get("output")
                    tool_start_times = getattr(self, '_tool_start_times', {})
                    if tool_name in tool_start_times:
                        tool_duration = (time.time() - tool_start_times[tool_name]) * 1000
                        print(f"[TIMING] Tool {tool_name} completed: {tool_duration:.0f}ms")
                    else:
                        print(f"[DEBUG-STREAM] Tool end: {tool_name}")
                    
                    if tool_output:
                        # Handle file generation tools
                        if isinstance(tool_output, dict) and tool_output.get("success") and tool_output.get("file_id"):
                            file_info = {
                                "file_id": tool_output["file_id"],
                                "filename": tool_output["filename"],
                                "file_type": tool_output.get("file_type", "other")
                            }
                            try:
                                await mem.add_generated_file(
                                    session_id=session_id,
                                    user_id=user_id,
                                    file_id=UUID(tool_output["file_id"]),
                                    file_type=tool_output.get("file_type", "other"),
                                    filename=tool_output["filename"],
                                    file_path=tool_output.get("file_path", ""),
                                    size_bytes=tool_output.get("size_bytes", 0)
                                )
                            except Exception as e:
                                print(f"[AGENT-STREAM] Failed to save file record: {e}")
                            generated_files.append(file_info)
                            yield {"type": "file", "content": file_info}
                        
                        tool_results.append({"name": tool_name, "result": tool_output})
                        yield {
                            "type": "tool_result",
                            "content": {
                                "tool": tool_name,
                                "result": tool_output.get("message", str(tool_output)) if isinstance(tool_output, dict) else str(tool_output)
                            }
                        }
        
        except Exception as e:
            print(f"[DEBUG-STREAM] Error in agent stream: {e}")
            import traceback
            traceback.print_exc()
            yield {"type": "error", "content": str(e)}
        
        llm_complete_time = time.time()
        print(f"[TIMING] LLM stream completed: {(llm_complete_time - t4)*1000:.0f}ms")
        print(f"[DEBUG-STREAM] Stream completed, full_content length: {len(full_content)}")
        
        # Fallback if no content was generated
        if not full_content and tool_results:
            tool_summaries = [tr.get("result", {}).get("message", str(tr.get("result", ""))) 
                            if isinstance(tr.get("result"), dict) else str(tr.get("result", ""))
                            for tr in tool_results]
            full_content = "工具执行完成。" + " ".join(tool_summaries)
        
        # Add AI response to memory
        t5 = time.time()
        if full_content:
            ai_msg = AIMessage(content=full_content)
            await mem.add_message(session_id, ai_msg)
        print(f"[TIMING] save_ai_message: {(time.time() - t5)*1000:.0f}ms")
        
        # Check summarization
        t6 = time.time()
        new_summary = await mem.maybe_summarize(session_id, user_id)
        print(f"[TIMING] maybe_summarize: {(time.time() - t6)*1000:.0f}ms")
        
        total_time = time.time() - start_time
        print(f"[TIMING] TOTAL request time: {total_time*1000:.0f}ms")
        
        yield {
            "type": "done",
            "content": {
                "memory_updated": new_summary is not None,
                "generated_files": generated_files
            }
        }


# Global agent instance
conversation_agent = ConversationAgent(memory_manager=memory_manager)
