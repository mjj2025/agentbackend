"""
Word document generation tool using python-docx.
Allows the AI agent to create Word documents.
"""
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from langchain_core.tools import tool

from app.config import settings


def _ensure_output_dir() -> Path:
    """Ensure the output directory exists."""
    output_dir = settings.generated_files_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _create_word_doc(
    title: str,
    sections: list[dict[str, Any]],
    author: str = "AI Assistant"
) -> tuple[str, str, int]:
    """
    Create a Word document.
    
    Args:
        title: Document title
        sections: List of section definitions, each with:
            - heading: Section heading
            - content: Text content or list of paragraphs
            - level: Heading level (1-3)
            - table: Optional table data as list of rows
        author: Author name
        
    Returns:
        Tuple of (file_id, file_path, size_bytes)
    """
    doc = Document()
    
    # Set document properties
    doc.core_properties.title = title
    doc.core_properties.author = author
    doc.core_properties.created = datetime.utcnow()
    
    # Add title
    title_para = doc.add_heading(title, level=0)
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    # Add creation info
    info_para = doc.add_paragraph()
    info_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    info_run = info_para.add_run(f"Generated on {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    info_run.italic = True
    
    doc.add_paragraph()  # Empty line
    
    # Add sections
    for section in sections:
        level = section.get("level", 1)
        heading = section.get("heading", "")
        
        if heading:
            doc.add_heading(heading, level=min(level, 3))
        
        content = section.get("content", "")
        if isinstance(content, list):
            for para_text in content:
                doc.add_paragraph(str(para_text))
        elif content:
            doc.add_paragraph(str(content))
        
        # Handle table if present
        table_data = section.get("table")
        if table_data and isinstance(table_data, list) and len(table_data) > 0:
            num_cols = len(table_data[0]) if table_data else 0
            if num_cols > 0:
                table = doc.add_table(rows=len(table_data), cols=num_cols)
                table.style = 'Table Grid'
                
                for i, row_data in enumerate(table_data):
                    row = table.rows[i]
                    for j, cell_value in enumerate(row_data):
                        row.cells[j].text = str(cell_value)
    
    # Save the document
    file_id = uuid4()
    filename = f"document_{file_id.hex[:8]}.docx"
    output_dir = _ensure_output_dir()
    file_path = output_dir / filename
    
    doc.save(str(file_path))
    size_bytes = file_path.stat().st_size
    
    return str(file_id), str(file_path), size_bytes


@tool
def generate_word(
    title: str,
    sections: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    生成Word文档。
    
    Args:
        title: 文档标题
        sections: 章节列表，每个章节包含:
            - heading: 章节标题
            - content: 文本内容或段落列表
            - level: 标题级别 (1-3)
            - table: 可选的表格数据（二维列表）
    
    Returns:
        包含文件信息的字典，包括下载链接
        
    Example:
        generate_word(
            title="项目报告",
            sections=[
                {"heading": "概述", "level": 1, "content": "这是项目概述..."},
                {"heading": "详细内容", "level": 1, "content": ["段落1", "段落2"]},
                {"heading": "数据表格", "level": 2, "table": [["姓名", "年龄"], ["张三", "25"]]}
            ]
        )
    """
    try:
        file_id, file_path, size_bytes = _create_word_doc(title, sections)
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": os.path.basename(file_path),
            "file_type": "word",
            "file_path": str(file_path),
            "size_bytes": size_bytes,
            "message": f"成功生成Word文档，共 {len(sections)} 个章节"
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"生成Word文档失败: {str(e)}"
        }
