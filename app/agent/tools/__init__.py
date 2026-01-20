"""Agent tools package - exports all available tools."""
from app.agent.tools.excel_tool import generate_excel
from app.agent.tools.memory_tool import save_user_memory, search_user_memory, set_current_user_id
from app.agent.tools.mindmap_tool import generate_mindmap
from app.agent.tools.pdf_tool import generate_pdf
from app.agent.tools.ppt_tool import generate_ppt
from app.agent.tools.search_tool import get_current_date, web_search
from app.agent.tools.word_tool import generate_word

# All available tools for the agent
ALL_TOOLS = [
    generate_ppt,
    generate_word,
    generate_excel,
    generate_pdf,
    generate_mindmap,
    web_search,
    get_current_date,
    search_user_memory,
    save_user_memory,
]

__all__ = [
    "ALL_TOOLS",
    "generate_excel",
    "generate_mindmap",
    "generate_pdf",
    "generate_ppt",
    "generate_word",
    "get_current_date",
    "save_user_memory",
    "search_user_memory",
    "set_current_user_id",
    "web_search",
]
