"""
PPT generation tool using python-pptx.
Allows the AI agent to create PowerPoint presentations with rich layouts.
"""
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.tools import tool
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

from app.config import settings


# 预设配色方案
COLOR_THEMES = {
    "blue": {
        "primary": RGBColor(0, 112, 192),      # 蓝色
        "secondary": RGBColor(68, 84, 106),    # 深灰蓝
        "accent": RGBColor(91, 155, 213),      # 浅蓝
        "background": RGBColor(242, 242, 242), # 浅灰
    },
    "green": {
        "primary": RGBColor(0, 128, 0),        # 绿色
        "secondary": RGBColor(56, 87, 35),     # 深绿
        "accent": RGBColor(146, 208, 80),      # 浅绿
        "background": RGBColor(226, 239, 218), # 淡绿背景
    },
    "red": {
        "primary": RGBColor(192, 0, 0),        # 红色
        "secondary": RGBColor(139, 0, 0),      # 深红
        "accent": RGBColor(255, 102, 102),     # 浅红
        "background": RGBColor(255, 230, 230), # 淡红背景
    },
    "purple": {
        "primary": RGBColor(112, 48, 160),     # 紫色
        "secondary": RGBColor(91, 0, 112),     # 深紫
        "accent": RGBColor(177, 160, 199),     # 浅紫
        "background": RGBColor(242, 230, 255), # 淡紫背景
    },
    "dark": {
        "primary": RGBColor(255, 255, 255),    # 白色文字
        "secondary": RGBColor(200, 200, 200),  # 浅灰
        "accent": RGBColor(0, 176, 240),       # 亮蓝
        "background": RGBColor(32, 32, 32),    # 深色背景
    },
}


def _ensure_output_dir() -> Path:
    """Ensure the output directory exists."""
    output_dir = settings.generated_files_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _apply_text_style(paragraph, font_size: int = 18, bold: bool = False, 
                      color: RGBColor = None, align: str = "left"):
    """Apply styling to a paragraph."""
    paragraph.font.size = Pt(font_size)
    paragraph.font.bold = bold
    if color:
        paragraph.font.color.rgb = color
    
    if align == "center":
        paragraph.alignment = PP_ALIGN.CENTER
    elif align == "right":
        paragraph.alignment = PP_ALIGN.RIGHT
    else:
        paragraph.alignment = PP_ALIGN.LEFT


def _add_shape_background(slide, color: RGBColor, left=0, top=0, width=None, height=None):
    """Add a colored rectangle as background."""
    from pptx.util import Inches
    width = width or Inches(10)
    height = height or Inches(7.5)
    
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(left), Inches(top), width, height
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    
    # Move to back
    spTree = slide.shapes._spTree
    sp = shape._element
    spTree.remove(sp)
    spTree.insert(2, sp)


def _create_title_slide(prs, title: str, subtitle: str, theme: dict):
    """Create an enhanced title slide."""
    slide_layout = prs.slide_layouts[6]  # Blank layout for full control
    slide = prs.slides.add_slide(slide_layout)
    
    # Add background color
    _add_shape_background(slide, theme["background"])
    
    # Add accent bar at top
    accent_bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0), Inches(0), Inches(10), Inches(0.3)
    )
    accent_bar.fill.solid()
    accent_bar.fill.fore_color.rgb = theme["primary"]
    accent_bar.line.fill.background()
    
    # Add title
    title_box = slide.shapes.add_textbox(Inches(0.5), Inches(2.5), Inches(9), Inches(1.5))
    tf = title_box.text_frame
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(44)
    p.font.bold = True
    p.font.color.rgb = theme["primary"]
    p.alignment = PP_ALIGN.CENTER
    
    # Add subtitle
    sub_box = slide.shapes.add_textbox(Inches(0.5), Inches(4.2), Inches(9), Inches(1))
    tf = sub_box.text_frame
    p = tf.paragraphs[0]
    p.text = subtitle
    p.font.size = Pt(20)
    p.font.color.rgb = theme["secondary"]
    p.alignment = PP_ALIGN.CENTER
    
    return slide


def _create_content_slide(prs, slide_data: dict, theme: dict):
    """Create a content slide with title and bullet points."""
    slide_layout = prs.slide_layouts[6]  # Blank layout
    slide = prs.slides.add_slide(slide_layout)
    
    # Add background
    _add_shape_background(slide, theme["background"])
    
    # Add header bar
    header_bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0), Inches(0), Inches(10), Inches(1.2)
    )
    header_bar.fill.solid()
    header_bar.fill.fore_color.rgb = theme["primary"]
    header_bar.line.fill.background()
    
    # Add title
    title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.35), Inches(9), Inches(0.6))
    tf = title_box.text_frame
    p = tf.paragraphs[0]
    p.text = slide_data.get("title", "")
    p.font.size = Pt(32)
    p.font.bold = True
    p.font.color.rgb = RGBColor(255, 255, 255)
    
    # Add content
    content = slide_data.get("content", [])
    content_box = slide.shapes.add_textbox(Inches(0.7), Inches(1.5), Inches(8.6), Inches(5.5))
    tf = content_box.text_frame
    tf.word_wrap = True
    
    if isinstance(content, list):
        for i, item in enumerate(content):
            if i == 0:
                p = tf.paragraphs[0]
            else:
                p = tf.add_paragraph()
            p.text = f"• {item}"
            p.font.size = Pt(20)
            p.font.color.rgb = theme["secondary"]
            p.space_after = Pt(12)
    else:
        tf.paragraphs[0].text = str(content)
        tf.paragraphs[0].font.size = Pt(20)
        tf.paragraphs[0].font.color.rgb = theme["secondary"]
    
    return slide


def _create_two_column_slide(prs, slide_data: dict, theme: dict):
    """Create a two-column layout slide."""
    slide_layout = prs.slide_layouts[6]  # Blank layout
    slide = prs.slides.add_slide(slide_layout)
    
    # Add background
    _add_shape_background(slide, theme["background"])
    
    # Add header bar
    header_bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0), Inches(0), Inches(10), Inches(1.2)
    )
    header_bar.fill.solid()
    header_bar.fill.fore_color.rgb = theme["primary"]
    header_bar.line.fill.background()
    
    # Add title
    title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.35), Inches(9), Inches(0.6))
    tf = title_box.text_frame
    p = tf.paragraphs[0]
    p.text = slide_data.get("title", "")
    p.font.size = Pt(32)
    p.font.bold = True
    p.font.color.rgb = RGBColor(255, 255, 255)
    
    # Left column
    left_content = slide_data.get("left_column", [])
    left_box = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(4.3), Inches(5.5))
    tf = left_box.text_frame
    tf.word_wrap = True
    
    if isinstance(left_content, list):
        for i, item in enumerate(left_content):
            if i == 0:
                p = tf.paragraphs[0]
            else:
                p = tf.add_paragraph()
            p.text = f"• {item}"
            p.font.size = Pt(18)
            p.font.color.rgb = theme["secondary"]
            p.space_after = Pt(8)
    
    # Right column
    right_content = slide_data.get("right_column", [])
    right_box = slide.shapes.add_textbox(Inches(5.2), Inches(1.5), Inches(4.3), Inches(5.5))
    tf = right_box.text_frame
    tf.word_wrap = True
    
    if isinstance(right_content, list):
        for i, item in enumerate(right_content):
            if i == 0:
                p = tf.paragraphs[0]
            else:
                p = tf.add_paragraph()
            p.text = f"• {item}"
            p.font.size = Pt(18)
            p.font.color.rgb = theme["secondary"]
            p.space_after = Pt(8)
    
    # Add divider line
    divider = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(4.9), Inches(1.5), Inches(0.02), Inches(5)
    )
    divider.fill.solid()
    divider.fill.fore_color.rgb = theme["accent"]
    divider.line.fill.background()
    
    return slide


def _create_quote_slide(prs, slide_data: dict, theme: dict):
    """Create a quote/highlight slide."""
    slide_layout = prs.slide_layouts[6]  # Blank layout
    slide = prs.slides.add_slide(slide_layout)
    
    # Full color background
    _add_shape_background(slide, theme["primary"])
    
    # Quote text
    quote = slide_data.get("quote", slide_data.get("content", ""))
    if isinstance(quote, list):
        quote = " ".join(quote)
    
    quote_box = slide.shapes.add_textbox(Inches(1), Inches(2.5), Inches(8), Inches(2.5))
    tf = quote_box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = f'"{quote}"'
    p.font.size = Pt(36)
    p.font.italic = True
    p.font.color.rgb = RGBColor(255, 255, 255)
    p.alignment = PP_ALIGN.CENTER
    
    # Author/source
    author = slide_data.get("author", "")
    if author:
        author_box = slide.shapes.add_textbox(Inches(1), Inches(5.2), Inches(8), Inches(0.5))
        tf = author_box.text_frame
        p = tf.paragraphs[0]
        p.text = f"— {author}"
        p.font.size = Pt(20)
        p.font.color.rgb = theme["accent"]
        p.alignment = PP_ALIGN.CENTER
    
    return slide


def _create_ppt(
    title: str,
    slides: list[dict[str, Any]],
    theme: str = "blue",
    subtitle: str = None,
    author: str = "AI Assistant"
) -> tuple[str, str, int]:
    """
    Create an enhanced PowerPoint presentation.
    
    Args:
        title: Presentation title
        slides: List of slide definitions with:
            - title: Slide title
            - content: List of bullet points
            - layout: "content" | "two_column" | "quote"
            - left_column: For two_column layout
            - right_column: For two_column layout
            - quote: For quote layout
            - author: For quote layout
        theme: Color theme ("blue", "green", "red", "purple", "dark")
        subtitle: Optional subtitle for title slide
        author: Author name
        
    Returns:
        Tuple of (file_id, file_path, size_bytes)
    """
    prs = Presentation()
    prs.slide_width = Inches(10)
    prs.slide_height = Inches(7.5)
    
    prs.core_properties.title = title
    prs.core_properties.author = author
    prs.core_properties.created = datetime.utcnow()
    
    # Get color theme
    colors = COLOR_THEMES.get(theme, COLOR_THEMES["blue"])
    
    # Create title slide
    subtitle = subtitle or f"Generated on {datetime.now().strftime('%Y-%m-%d')}"
    _create_title_slide(prs, title, subtitle, colors)
    
    # Create content slides
    for slide_data in slides:
        layout = slide_data.get("layout", "content")
        
        if layout == "two_column":
            _create_two_column_slide(prs, slide_data, colors)
        elif layout == "quote":
            _create_quote_slide(prs, slide_data, colors)
        else:  # Default: content layout
            _create_content_slide(prs, slide_data, colors)
    
    # Save the presentation
    file_id = uuid4()
    filename = f"presentation_{file_id.hex[:8]}.pptx"
    output_dir = _ensure_output_dir()
    file_path = output_dir / filename
    
    prs.save(str(file_path))
    size_bytes = file_path.stat().st_size
    
    return str(file_id), str(file_path), size_bytes


@tool
def generate_ppt(
    title: str = None,
    slides: list[dict[str, Any]] = None,
    theme: str = "blue",
    subtitle: str = None
) -> dict[str, Any]:
    """
    生成精美的PowerPoint演示文稿。当用户要求生成PPT时**必须直接调用此工具**。
    
    **必须调用此工具的场景（强制）：**
    - 用户说"帮我生成PPT"、"做个PPT"、"创建演示文稿"
    - 用户说"帮我做年终总结PPT"、"项目介绍PPT"
    - 用户要求生成任何类型的演示文稿
    - 用户提供了PPT的主题和内容要求
    
    **不要问用户要不要生成，直接调用此工具！**
    
    Args:
        title: 演示文稿的标题（必填）
        slides: 幻灯片列表，每个幻灯片包含:
            - title: 幻灯片标题
            - content: 内容列表（要点）
            - layout: "content"(默认), "two_column", "quote"
        theme: 配色方案 - "blue"(默认), "green", "red", "purple", "dark"
        subtitle: 可选的副标题
    
    Returns:
        包含文件信息的字典
        
    Example:
        generate_ppt(
            title="年终总结",
            theme="blue",
            slides=[
                {"title": "概述", "content": ["要点1", "要点2"]},
                {"title": "成果展示", "content": ["成果1", "成果2"]}
            ]
        )
    """
    try:
        # Validate required parameters
        if not title:
            return {
                "success": False,
                "error": "missing_title",
                "message": "请提供演示文稿的标题 (title 参数)"
            }
        if not slides or not isinstance(slides, list):
            return {
                "success": False,
                "error": "missing_slides",
                "message": "请提供幻灯片内容列表 (slides 参数)，格式: [{\"title\": \"标题\", \"content\": [\"内容1\", \"内容2\"]}]"
            }
        
        file_id, file_path, size_bytes = _create_ppt(
            title=title,
            slides=slides,
            theme=theme,
            subtitle=subtitle
        )
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": os.path.basename(file_path),
            "file_type": "ppt",
            "file_path": str(file_path),
            "size_bytes": size_bytes,
            "message": f"成功生成PPT文件，共 {len(slides) + 1} 页幻灯片，使用{theme}主题"
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"生成PPT失败: {str(e)}"
        }
