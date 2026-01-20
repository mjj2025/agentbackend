"""
Tests for file generation tools.
"""
import os
import pytest
from pathlib import Path

# Set up test environment
os.environ["OPENAI_API_KEY"] = "test-key"
os.environ["GENERATED_FILES_DIR"] = "./test_generated_files"

from app.agent.tools.ppt_tool import generate_ppt, _create_ppt
from app.agent.tools.word_tool import generate_word, _create_word_doc
from app.agent.tools.excel_tool import generate_excel, _create_excel
from app.agent.tools.pdf_tool import generate_pdf, _create_pdf


@pytest.fixture(autouse=True)
def setup_test_dir():
    """Create and cleanup test directory."""
    test_dir = Path("./test_generated_files")
    test_dir.mkdir(exist_ok=True)
    yield
    # Cleanup after tests
    for f in test_dir.iterdir():
        f.unlink()
    test_dir.rmdir()


class TestPPTTool:
    """Tests for PPT generation."""
    
    def test_create_ppt_basic(self):
        """Test basic PPT creation."""
        file_id, file_path, size = _create_ppt(
            title="Test Presentation",
            slides=[
                {"title": "Slide 1", "content": ["Point 1", "Point 2"]},
                {"title": "Slide 2", "content": ["Point 3", "Point 4"]}
            ]
        )
        
        assert file_id is not None
        assert Path(file_path).exists()
        assert size > 0
        assert file_path.endswith(".pptx")
    
    def test_generate_ppt_tool(self):
        """Test the generate_ppt tool function."""
        result = generate_ppt.invoke({
            "title": "Tool Test PPT",
            "slides": [{"title": "Test", "content": ["Content"]}]
        })
        
        assert result["success"] is True
        assert "file_id" in result
        assert result["file_type"] == "ppt"


class TestWordTool:
    """Tests for Word document generation."""
    
    def test_create_word_basic(self):
        """Test basic Word document creation."""
        file_id, file_path, size = _create_word_doc(
            title="Test Document",
            sections=[
                {"heading": "Introduction", "level": 1, "content": "This is a test."},
                {"heading": "Details", "level": 2, "content": ["Para 1", "Para 2"]}
            ]
        )
        
        assert file_id is not None
        assert Path(file_path).exists()
        assert size > 0
        assert file_path.endswith(".docx")
    
    def test_word_with_table(self):
        """Test Word document with table."""
        file_id, file_path, size = _create_word_doc(
            title="Table Test",
            sections=[{
                "heading": "Data Table",
                "level": 1,
                "content": "See table below:",
                "table": [["Name", "Age"], ["Alice", "30"], ["Bob", "25"]]
            }]
        )
        
        assert Path(file_path).exists()


class TestExcelTool:
    """Tests for Excel spreadsheet generation."""
    
    def test_create_excel_basic(self):
        """Test basic Excel creation."""
        file_id, file_path, size = _create_excel(
            title="Test Spreadsheet",
            sheets=[{
                "name": "Data",
                "headers": ["Name", "Value", "Status"],
                "data": [
                    ["Item 1", 100, "Active"],
                    ["Item 2", 200, "Inactive"]
                ]
            }]
        )
        
        assert file_id is not None
        assert Path(file_path).exists()
        assert size > 0
        assert file_path.endswith(".xlsx")
    
    def test_excel_multiple_sheets(self):
        """Test Excel with multiple sheets."""
        file_id, file_path, size = _create_excel(
            title="Multi-sheet",
            sheets=[
                {"name": "Sheet1", "headers": ["A", "B"], "data": [[1, 2]]},
                {"name": "Sheet2", "headers": ["C", "D"], "data": [[3, 4]]}
            ]
        )
        
        assert Path(file_path).exists()


class TestPDFTool:
    """Tests for PDF document generation."""
    
    def test_create_pdf_basic(self):
        """Test basic PDF creation."""
        file_id, file_path, size = _create_pdf(
            title="Test PDF",
            sections=[
                {"heading": "Section 1", "level": 1, "content": "Test content"},
                {"heading": "Section 2", "level": 2, "content": ["Line 1", "Line 2"]}
            ]
        )
        
        assert file_id is not None
        assert Path(file_path).exists()
        assert size > 0
        assert file_path.endswith(".pdf")
    
    def test_pdf_with_table(self):
        """Test PDF with table."""
        file_id, file_path, size = _create_pdf(
            title="Table PDF",
            sections=[{
                "heading": "Data",
                "level": 1,
                "table": [["Col1", "Col2"], ["A", "B"], ["C", "D"]]
            }]
        )
        
        assert Path(file_path).exists()
