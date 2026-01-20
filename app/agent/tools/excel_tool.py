"""
Excel spreadsheet generation tool using openpyxl.
Allows the AI agent to create Excel files.
"""
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.tools import tool
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter

from app.config import settings


def _ensure_output_dir() -> Path:
    """Ensure the output directory exists."""
    output_dir = settings.generated_files_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _create_excel(
    title: str,
    sheets: list[dict[str, Any]]
) -> tuple[str, str, int]:
    """
    Create an Excel workbook.
    
    Args:
        title: Workbook title (used for default sheet if only data provided)
        sheets: List of sheet definitions, each with:
            - name: Sheet name
            - headers: List of column headers
            - data: List of rows (each row is a list of values)
            - column_widths: Optional dict mapping column index to width
            
    Returns:
        Tuple of (file_id, file_path, size_bytes)
    """
    wb = Workbook()
    
    # Remove default sheet, we'll create our own
    default_sheet = wb.active
    
    # Style definitions
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin")
    )
    
    for idx, sheet_data in enumerate(sheets):
        if idx == 0:
            ws = default_sheet
            ws.title = sheet_data.get("name", title)[:31]  # Excel sheet name limit
        else:
            ws = wb.create_sheet(title=sheet_data.get("name", f"Sheet{idx + 1}")[:31])
        
        headers = sheet_data.get("headers", [])
        data = sheet_data.get("data", [])
        column_widths = sheet_data.get("column_widths", {})
        
        # Add headers
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border
        
        # Add data rows
        for row_idx, row_data in enumerate(data, 2):
            for col_idx, value in enumerate(row_data, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.border = thin_border
                cell.alignment = Alignment(vertical="center")
        
        # Set column widths
        for col_idx in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_idx)
            if col_idx - 1 in column_widths:
                ws.column_dimensions[col_letter].width = column_widths[col_idx - 1]
            else:
                # Auto-fit based on content (approximate)
                max_length = len(str(headers[col_idx - 1])) if col_idx <= len(headers) else 10
                for row_data in data:
                    if col_idx <= len(row_data):
                        max_length = max(max_length, len(str(row_data[col_idx - 1])))
                ws.column_dimensions[col_letter].width = min(max_length + 2, 50)
    
    # Save the workbook
    file_id = uuid4()
    filename = f"spreadsheet_{file_id.hex[:8]}.xlsx"
    output_dir = _ensure_output_dir()
    file_path = output_dir / filename
    
    wb.save(str(file_path))
    size_bytes = file_path.stat().st_size
    
    return str(file_id), str(file_path), size_bytes


@tool
def generate_excel(
    title: str,
    sheets: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    生成Excel电子表格。
    
    Args:
        title: 工作簿标题
        sheets: 工作表列表，每个工作表包含:
            - name: 工作表名称
            - headers: 列标题列表
            - data: 数据行列表（每行是一个值列表）
            - column_widths: 可选的列宽字典
    
    Returns:
        包含文件信息的字典，包括下载链接
        
    Example:
        generate_excel(
            title="销售数据",
            sheets=[{
                "name": "2024年销售",
                "headers": ["月份", "销售额", "利润"],
                "data": [
                    ["一月", 10000, 2000],
                    ["二月", 12000, 2500],
                    ["三月", 15000, 3000]
                ]
            }]
        )
    """
    try:
        file_id, file_path, size_bytes = _create_excel(title, sheets)
        
        total_rows = sum(len(s.get("data", [])) for s in sheets)
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": os.path.basename(file_path),
            "file_type": "excel",
            "file_path": str(file_path),
            "size_bytes": size_bytes,
            "message": f"成功生成Excel文件，共 {len(sheets)} 个工作表，{total_rows} 行数据"
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "message": f"生成Excel失败: {str(e)}"
        }
