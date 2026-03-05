"""Regression tests with sample PDFs and expected outputs."""

import pytest
import json
from pathlib import Path
import tempfile
import shutil
from typing import Dict, Any

from examparse import convert, validate
from examparse.models import DocumentResult


class TestRegression:
    """Regression tests for complete pipeline."""
    
    @pytest.fixture
    def regression_dir(self):
        """Get regression test data directory."""
        return Path(__file__).parent / "regression"
    
    @pytest.fixture
    def temp_assets_dir(self):
        """Create temporary assets directory."""
        temp_dir = tempfile.mkdtemp()
        yield Path(temp_dir)
        shutil.rmtree(temp_dir)
    
    def test_sample_mcq_pdf(self, regression_dir, temp_assets_dir):
        """Test extraction from a sample MCQ PDF."""
        # Note: This test requires a sample PDF to be added manually
        pdf_path = regression_dir / "sample_mcq.pdf"
        expected_path = regression_dir / "sample_mcq_expected.json"
        
        if not pdf_path.exists():
            pytest.skip(f"Sample PDF not found: {pdf_path}")
        
        # Convert PDF
        result = convert(
            pdf_path,
            assets_dir=temp_assets_dir,
            ocr="never",  # Use digital extraction only
            math_ocr=False,  # Disable math OCR for speed
        )
        
        # Basic assertions
        assert isinstance(result, DocumentResult)
        assert result.total_questions > 0
        
        # If expected output exists, compare
        if expected_path.exists():
            with open(expected_path, 'r') as f:
                expected = json.load(f)
            
            # Compare key fields
            assert result.total_questions == len(expected.get("questions", []))
            assert result.total_pages == len(expected.get("pages", []))
            
            # Validate structure
            issues = validate(result)
            errors = [i for i in issues if i.level == "error"]
            assert len(errors) == 0, f"Validation errors: {errors}"
    
    def test_mixed_content_pdf(self, regression_dir, temp_assets_dir):
        """Test extraction from PDF with mixed content types."""
        pdf_path = regression_dir / "mixed_content.pdf"
        
        if not pdf_path.exists():
            pytest.skip(f"Sample PDF not found: {pdf_path}")
        
        result = convert(pdf_path, assets_dir=temp_assets_dir)
        
        # Check for various content types
        has_text = False
        has_math = False
        has_images = False
        has_tables = False
        
        for question in result.questions:
            for block in question.stem:
                if hasattr(block, 'md'):
                    has_text = True
                elif hasattr(block, 'latex'):
                    has_math = True
                elif hasattr(block, 'asset_id'):
                    asset = result.get_asset(block.asset_id)
                    if asset:
                        if asset.type == "image":
                            has_images = True
                        elif asset.type == "table":
                            has_tables = True
        
        # At least text should be found
        assert has_text, "No text content found"
    
    def test_scanned_pdf_with_ocr(self, regression_dir, temp_assets_dir):
        """Test OCR extraction from scanned PDF."""
        pdf_path = regression_dir / "scanned_exam.pdf"
        
        if not pdf_path.exists():
            pytest.skip(f"Scanned PDF not found: {pdf_path}")
        
        try:
            import pytesseract
            pytesseract.get_tesseract_version()
        except:
            pytest.skip("Tesseract not available")
        
        result = convert(
            pdf_path,
            assets_dir=temp_assets_dir,
            ocr="always",  # Force OCR
        )
        
        # Should extract some questions even from scanned PDF
        assert result.total_questions > 0
        
        # Check confidence scores (OCR typically has lower confidence)
        avg_confidence = sum(
            q.quality.source_confidence for q in result.questions
        ) / len(result.questions)
        
        assert 0.5 <= avg_confidence <= 0.95  # OCR confidence range
    
    def test_two_column_layout(self, regression_dir, temp_assets_dir):
        """Test extraction from two-column layout PDF."""
        pdf_path = regression_dir / "two_column.pdf"
        
        if not pdf_path.exists():
            pytest.skip(f"Two-column PDF not found: {pdf_path}")
        
        result = convert(pdf_path, assets_dir=temp_assets_dir)
        
        # Check that questions were found
        assert result.total_questions > 0
        
        # Check choice detection in two-column layout
        mcq_questions = [q for q in result.questions if q.kind == "mcq"]
        if mcq_questions:
            # Verify choices were properly parsed
            for q in mcq_questions:
                assert len(q.choices) >= 2
                # Check choice labels are in order
                labels = [c.label for c in q.choices]
                assert labels == sorted(labels)


def create_sample_pdfs():
    """Utility to create sample PDFs for testing.
    
    This is a placeholder - in reality you'd use a PDF library
    to create test PDFs programmatically.
    """
    regression_dir = Path(__file__).parent / "regression"
    regression_dir.mkdir(exist_ok=True)
    
    # Create a README for the regression directory
    readme_content = """# Regression Test PDFs

This directory should contain sample PDFs for regression testing.

Required files:
- sample_mcq.pdf: Simple MCQ questions
- sample_mcq_expected.json: Expected output for sample_mcq.pdf
- mixed_content.pdf: PDF with text, math, images, and tables
- scanned_exam.pdf: Scanned PDF for OCR testing
- two_column.pdf: PDF with two-column layout

You can generate sample PDFs using tools like:
- LaTeX for academic-style exams
- LibreOffice/Word for simple documents
- Online PDF generators

Expected JSON format should match the DocumentResult schema.
"""
    
    with open(regression_dir / "README.md", "w") as f:
        f.write(readme_content)
    
    # Create a sample expected JSON
    sample_expected = {
        "source": {
            "file": "sample_mcq.pdf",
            "sha256": "sample_hash",
            "created_at": "2024-01-01T00:00:00"
        },
        "pages": [
            {"page": 1, "width": 612, "height": 792}
        ],
        "assets": [],
        "stimuli": [],
        "questions": [
            {
                "id": "q_001",
                "kind": "mcq",
                "page_range": [1, 1],
                "stem": [
                    {"type": "text", "md": "What is 2 + 2?"}
                ],
                "choices": [
                    {"label": "A", "content": [{"type": "text", "md": "3"}]},
                    {"label": "B", "content": [{"type": "text", "md": "4"}]},
                    {"label": "C", "content": [{"type": "text", "md": "5"}]},
                    {"label": "D", "content": [{"type": "text", "md": "6"}]}
                ],
                "quality": {
                    "source_confidence": 0.95,
                    "needs_review": false,
                    "flags": []
                }
            }
        ]
    }
    
    with open(regression_dir / "sample_mcq_expected.json", "w") as f:
        json.dump(sample_expected, f, indent=2)
    
    print(f"Created regression test structure in {regression_dir}")


if __name__ == "__main__":
    # Run this to create the regression test structure
    create_sample_pdfs()