"""
PDF document generation tool using reportlab.
Allows the AI agent to create PDF documents.
"""
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.tools import tool
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from app.config import settings


def _ensure_output_dir() -> Path:
    """Ensure the output directory exists."""
    output_dir = settings.generated_files_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _get_styles():
    """Get paragraph styles for PDF generation."""
    styles = getSampleStyleSheet()
    
    # Add custom styles
    styles.add(ParagraphStyle(
        name='ChineseTitle',
        parent=styles['Title'],
        fontSize=24,
        spaceAfter=30,
        alignment=1  # Center
    ))
    
    styles.add(ParagraphStyle(
        name='ChineseHeading1',
        parent=styles['Heading1'],
        fontSize=18,
        spaceAfter=12,
        spaceBefore=20
    ))
    
    styles.add(ParagraphStyle(
        name='ChineseHeading2',
        parent=styles['Heading2'],
        fontSize=14,
        spaceAfter=10,
        spaceBefore=15
    ))
    
    styles.add(ParagraphStyle(
        name='ChineseBody',
        parent=styles['Normal'],
        fontSize=12,
        spaceAfter=8,
        leading=18
    ))
    
    return styles


def _create_pdf(
    title: str,
    sections: list[dict[str, Any]],
    author: str = "AI Assistant"
) -> tuple[str, str, int]:
    """
    Create a PDF document.
    
    Args:
        title: Document title
        sections: List of section definitions, each with:
            - heading: Section heading
            - content: Text content or list of paragraphs
            - level: Heading level (1-2)
            - table: Optional table data as list of rows
        author: Author name
        
    Returns:
        Tuple of (file_id, file_path, size_bytes)
    """
    file_id = uuid4()
    filename = f"document_{file_id.hex[:8]}.pdf"
    output_dir = _ensure_output_dir()
    file_path = output_dir / filename
    
    doc = SimpleDocTemplate(
        str(file_path),
        pagesize=A4,
        rightMargin=2*cm,
        leftMargin=2*cm,
        topMargin=2*cm,
        bottomMargin=2*cm,
        title=title,
        author=author
    )
    
    styles = _get_styles()
    story = []
    
    # Add title
    story.append(Paragraph(title, styles['ChineseTitle']))
    story.append(Paragraph(
        f"Generated on {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        styles['Normal']
    ))
    story.append(Spacer(1, 0.5*inch))
    
    # Add sections
    for section in sections:
        level = section.get("level", 1)
        heading = section.get("heading", "")
        
        if heading:
            style_name = 'ChineseHeading1' if level == 1 else 'ChineseHeading2'
            story.append(Paragraph(heading, styles[style_name]))
        
        content = section.get("content", "")
        if isinstance(content, list):
            for para_text in content:
                story.append(Paragraph(str(para_text), styles['ChineseBody']))
        elif content:
            story.append(Paragraph(str(content), styles['ChineseBody']))
        
        # Handle table if present
        table_data = section.get("table")
        if table_data and isinstance(table_data, list) and len(table_data) > 0:
            # Convert all values to strings
            str_table = [[str(cell) for cell in row] for row in table_data]
            
            table = Table(str_table)
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4472C4')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTSIZE', (0, 0), (-1, 0), 12),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#E8F0FE')),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('FONTSIZE', (0, 1), (-1, -1), 10),
                ('TOPPADDING', (0, 1), (-1, -1), 6),
                ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
            ]))
            story.append(Spacer(1, 0.2*inch))
            story.append(table)
            story.append(Spacer(1, 0.2*inch))
    
    doc.build(story)
    size_bytes = file_path.stat().st_size
    
    return str(file_id), str(file_path), size_bytes


@tool
def generate_pdf(
    title: str,
    sections: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    生成PDF文档。
    
    Args:
        title: 文档标题
        sections: 章节列表，每个章节包含:
            - heading: 章节标题
            - content: 文本内容或段落列表
            - level: 标题级别 (1-2)
            - table: 可选的表格数据（二维列表，第一行为表头）
    
    Returns:
        包含文件信息的字典，包括下载链接
        
    Example:
        generate_pdf(
            title="项目报告",
            sections=[
                {"heading": "概述", "level": 1, "content": "这是项目概述..."},
                {"heading": "详细内容", "level": 1, "content": ["段落1", "段落2"]},
                {"heading": "数据表格", "level": 2, "table": [["姓名", "年龄"], ["张三", "25"]]}
            ]
        )
    """
    try:
        file_id, file_path, size_bytes = _create_pdf(title, sections)
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": os.path.basename(file_path),
            "file_type": "pdf",
            "file_path": str(file_path),
            "size_bytes": size_bytes,
            "message": f"成功生成PDF文档，共 {len(sections)} 个章节" # Reverted to len(sections) as 'content' is not defined here.
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"生成PDF失败: {str(e)}"
        }
