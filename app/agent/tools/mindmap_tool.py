"""
Mind map generation tool.
Generates multi-level mind map SVG images for visualization.
"""
import math
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.tools import tool

from app.config import settings


# Color schemes
STYLES = {
    "colorful": {
        "bg": "#ffffff",
        "center": "#4A90D9",
        "center_text": "#ffffff",
        "colors": ["#E74C3C", "#27AE60", "#F39C12", "#9B59B6", "#1ABC9C", "#E67E22"],
        "text": "#333333",
        "line": "#666666"
    },
    "minimal": {
        "bg": "#ffffff",
        "center": "#2C3E50",
        "center_text": "#ffffff",
        "colors": ["#7F8C8D", "#95A5A6", "#BDC3C7", "#7F8C8D", "#95A5A6", "#BDC3C7"],
        "text": "#2C3E50",
        "line": "#BDC3C7"
    },
    "dark": {
        "bg": "#1a1a2e",
        "center": "#e94560",
        "center_text": "#ffffff",
        "colors": ["#0f3460", "#16213e", "#533483", "#4a47a3", "#0f3460", "#16213e"],
        "text": "#ffffff",
        "line": "#4a4a6a"
    }
}


def _ensure_output_dir() -> Path:
    """Ensure the output directory exists."""
    output_dir = settings.generated_files_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _count_total_nodes(nodes: list) -> int:
    """Recursively count all nodes."""
    count = len(nodes)
    for node in nodes:
        if isinstance(node, dict) and "children" in node:
            count += _count_total_nodes(node["children"])
    return count


def _draw_node_recursive(
    svg_parts: list,
    node: dict | str,
    x: float,
    y: float,
    parent_x: float,
    parent_y: float,
    angle: float,
    level: int,
    color: str,
    colors: dict,
    max_level: int = 4
):
    """
    Recursively draw a node and its children.
    
    Args:
        svg_parts: List to append SVG elements
        node: Node data (dict with text/children or string)
        x, y: Node position
        parent_x, parent_y: Parent node position for line
        angle: Angle from parent
        level: Current depth level (1, 2, 3...)
        color: Node color
        colors: Color scheme
        max_level: Maximum depth to render
    """
    if level > max_level:
        return
    
    # Get node text
    if isinstance(node, dict):
        node_text = node.get("text", "节点")
        children = node.get("children", [])
    else:
        node_text = str(node)
        children = []
    
    # Draw connecting line
    if parent_x is not None:
        line_width = max(1, 3 - level * 0.5)
        dash = "" if level <= 2 else 'stroke-dasharray="5,3"'
        svg_parts.append(
            f'<line x1="{parent_x}" y1="{parent_y}" x2="{x}" y2="{y}" '
            f'stroke="{colors["line"]}" stroke-width="{line_width}" {dash}/>'
        )
    
    # Node size decreases with level
    if level == 1:
        rx = max(60, len(node_text) * 8)
        ry = 35
        font_size = 16
        opacity = 0.95
    elif level == 2:
        rx = max(50, len(node_text) * 7)
        ry = 25
        font_size = 14
        opacity = 0.85
    elif level == 3:
        rx = max(40, len(node_text) * 6)
        ry = 20
        font_size = 12
        opacity = 0.75
    else:
        rx = max(35, len(node_text) * 5)
        ry = 16
        font_size = 11
        opacity = 0.65
    
    # Draw node shape
    if level <= 2:
        # Ellipse for main levels
        svg_parts.append(
            f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" '
            f'fill="{color}" opacity="{opacity}" />'
        )
        text_color = "#ffffff"
    else:
        # Rounded rect for deeper levels
        svg_parts.append(
            f'<rect x="{x - rx}" y="{y - ry}" '
            f'width="{rx * 2}" height="{ry * 2}" rx="8" '
            f'fill="{color}" opacity="{opacity}" />'
        )
        text_color = colors["text"]
    
    # Draw text
    svg_parts.append(
        f'<text x="{x}" y="{y + 5}" text-anchor="middle" '
        f'fill="{text_color}" font-size="{font_size}" font-weight="500" '
        f'class="node-text">{node_text}</text>'
    )
    
    # Draw children
    if children and level < max_level:
        num_children = len(children)
        
        # Calculate radius based on level
        child_radius = 130 - level * 20
        
        # Calculate angle spread
        if num_children == 1:
            child_angles = [angle]
        else:
            # Spread children around the parent direction
            spread = min(math.pi / 2, (math.pi / 3) * (num_children / 3))
            child_angles = [
                angle - spread / 2 + spread * i / (num_children - 1)
                for i in range(num_children)
            ]
        
        # Lighter color for children
        child_color = color
        
        for i, child in enumerate(children):
            child_angle = child_angles[i]
            child_x = x + child_radius * math.cos(child_angle)
            child_y = y + child_radius * math.sin(child_angle)
            
            _draw_node_recursive(
                svg_parts=svg_parts,
                node=child,
                x=child_x,
                y=child_y,
                parent_x=x,
                parent_y=y,
                angle=child_angle,
                level=level + 1,
                color=child_color,
                colors=colors,
                max_level=max_level
            )


def _create_mindmap_svg(
    title: str,
    nodes: list[dict[str, Any]],
    style: str = "colorful"
) -> tuple[str, str, int]:
    """
    Create a multi-level mind map as SVG.
    
    Args:
        title: Central topic
        nodes: List of node definitions with:
            - text: Node text
            - children: Optional list of child nodes (can be nested)
        style: "colorful" | "minimal" | "dark"
        
    Returns:
        Tuple of (file_id, file_path, size_bytes)
    """
    colors = STYLES.get(style, STYLES["colorful"])
    
    # Calculate canvas size based on node count
    total_nodes = _count_total_nodes(nodes)
    width = min(1600, max(1200, total_nodes * 50))
    height = min(1200, max(800, total_nodes * 40))
    center_x = width // 2
    center_y = height // 2
    
    # Start SVG
    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="{colors["bg"]}"/>',
        '<defs>',
        '<style>',
        '.node-text { font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif; }',
        '</style>',
        '</defs>',
    ]
    
    # Draw center node
    center_rx = max(90, len(title) * 14)
    center_ry = 55
    
    # Center shadow
    svg_parts.append(
        f'<ellipse cx="{center_x + 3}" cy="{center_y + 3}" rx="{center_rx}" ry="{center_ry}" '
        f'fill="#00000020" />'
    )
    
    # Center node
    svg_parts.append(
        f'<ellipse cx="{center_x}" cy="{center_y}" rx="{center_rx}" ry="{center_ry}" '
        f'fill="{colors["center"]}" />'
    )
    svg_parts.append(
        f'<text x="{center_x}" y="{center_y + 8}" text-anchor="middle" '
        f'fill="{colors["center_text"]}" font-size="26" font-weight="bold" '
        f'class="node-text">{title}</text>'
    )
    
    # Draw first level nodes
    num_nodes = len(nodes)
    if num_nodes > 0:
        radius = 280
        angle_step = 2 * math.pi / num_nodes
        start_angle = -math.pi / 2  # Start from top
        
        for i, node in enumerate(nodes):
            angle = start_angle + i * angle_step
            node_x = center_x + radius * math.cos(angle)
            node_y = center_y + radius * math.sin(angle)
            
            color = colors["colors"][i % len(colors["colors"])]
            
            _draw_node_recursive(
                svg_parts=svg_parts,
                node=node,
                x=node_x,
                y=node_y,
                parent_x=center_x,
                parent_y=center_y,
                angle=angle,
                level=1,
                color=color,
                colors=colors,
                max_level=4
            )
    
    svg_parts.append('</svg>')
    
    # Save file
    file_id = uuid4()
    filename = f"mindmap_{file_id.hex[:8]}.svg"
    output_dir = _ensure_output_dir()
    file_path = output_dir / filename
    
    svg_content = '\n'.join(svg_parts)
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(svg_content)
    
    size_bytes = file_path.stat().st_size
    
    return str(file_id), str(file_path), size_bytes


@tool
def generate_mindmap(
    title: str,
    nodes: list[dict[str, Any]],
    style: str = "colorful"
) -> dict[str, Any]:
    """
    生成多层级思维导图SVG图片，支持4层嵌套结构。
    
    Args:
        title: 中心主题
        nodes: 分支节点列表，每个节点包含:
            - text: 节点文字
            - children: 可选的子节点列表，支持多层嵌套
        style: 风格 - "colorful"(彩色), "minimal"(简约), "dark"(暗色)
    
    Returns:
        包含文件信息的字典，包括下载链接
        
    Example:
        generate_mindmap(
            title="软件开发",
            style="colorful",
            nodes=[
                {
                    "text": "前端",
                    "children": [
                        {"text": "React", "children": ["Hooks", "Redux"]},
                        {"text": "Vue", "children": ["Vuex", "Vue Router"]}
                    ]
                },
                {
                    "text": "后端",
                    "children": [
                        {"text": "Python", "children": ["Django", "FastAPI"]},
                        {"text": "Java", "children": ["Spring Boot"]}
                    ]
                }
            ]
        )
    """
    try:
        file_id, file_path, size_bytes = _create_mindmap_svg(
            title=title,
            nodes=nodes,
            style=style
        )
        
        # Count total nodes including nested
        total = _count_total_nodes(nodes)
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": os.path.basename(file_path),
            "file_type": "svg",
            "download_url": f"/api/files/{file_id}",
            "size_bytes": size_bytes,
            "message": f"成功生成思维导图，共 {total + 1} 个节点（含中心），使用{style}风格"
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"生成思维导图失败: {str(e)}"
        }
