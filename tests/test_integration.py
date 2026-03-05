"""Integration tests for the complete pipeline."""

import pytest
import tempfile
import shutil
from pathlib import Path
from io import BytesIO

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter

from examparse import convert, validate
from examparse.core.export import export_document
from examparse.debug.overlay import generate_debug_overlays


class TestIntegration:
    """Test complete pipeline integration."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create temporary directory."""
        temp = tempfile.mkdtemp()
        yield Path(temp)
        shutil.rmtree(temp)
    
    def create_simple_pdf(self, path: Path) -> None:
        """Create a simple test PDF with MCQ questions."""
        c = canvas.Canvas(str(path), pagesize=letter)
        width, height = letter
        
        # Page 1
        y = height - 100
        
        # Title
        c.setFont("Helvetica-Bold", 16)
        c.drawString(100, y, "Sample Exam")
        y -= 40
        
        # Question 1
        c.setFont("Helvetica-Bold", 12)
        c.drawString(100, y, "1. What is the capital of France?")
        y -= 25
        
        c.setFont("Helvetica", 11)
        c.drawString(120, y, "A) London")
        y -= 20
        c.drawString(120, y, "B) Berlin")
        y -= 20
        c.drawString(120, y, "C) Paris")
        y -= 20
        c.drawString(120, y, "D) Madrid")
        y -= 40
        
        # Question 2
        c.setFont("Helvetica-Bold", 12)
        c.drawString(100, y, "2. Calculate: 15 + 27")
        y -= 25
        
        c.setFont("Helvetica", 11)
        c.drawString(120, y, "A) 40")
        y -= 20
        c.drawString(120, y, "B) 41")
        y -= 20
        c.drawString(120, y, "C) 42")
        y -= 20
        c.drawString(120, y, "D) 43")
        y -= 40
        
        # Question 3 (spans pages)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(100, y, "3. Which of the following statements about Python is true?")
        y -= 25
        
        c.setFont("Helvetica", 11)
        c.drawString(120, y, "Python is a programming language that supports multiple")
        y -= 20
        c.drawString(120, y, "programming paradigms including object-oriented,")
        y -= 20
        c.drawString(120, y, "functional, and procedural programming.")
        
        # Page 2
        c.showPage()
        y = height - 100
        
        c.setFont("Helvetica", 11)
        c.drawString(120, y, "A) Python is only for web development")
        y -= 20
        c.drawString(120, y, "B) Python requires compilation before execution")
        y -= 20
        c.drawString(120, y, "C) Python supports multiple programming paradigms")
        y -= 20
        c.drawString(120, y, "D) Python cannot handle mathematical operations")
        
        c.save()
    
    def test_full_pipeline(self, temp_dir):
        """Test the complete pipeline from PDF to JSON to Markdown."""
        # Create test PDF
        pdf_path = temp_dir / "test_exam.pdf"
        self.create_simple_pdf(pdf_path)
        
        # Step 1: Convert PDF to JSON
        assets_dir = temp_dir / "assets"
        result = convert(
            pdf_path,
            assets_dir=assets_dir,
            ocr="never",
            math_ocr=False,
        )
        
        # Verify extraction
        assert result.total_pages == 2
        assert result.total_questions >= 3
        assert result.mcq_count >= 3
        
        # Check question content
        q1 = result.questions[0]
        assert "capital of France" in " ".join(b.md for b in q1.stem if hasattr(b, 'md'))
        assert q1.choices is not None
        assert len(q1.choices) == 4
        assert [c.label for c in q1.choices] == ["A", "B", "C", "D"]
        
        # Step 2: Validate the result
        issues = validate(result)
        errors = [i for i in issues if i.level == "error"]
        assert len(errors) == 0, f"Validation errors: {errors}"
        
        # Step 3: Export to JSON
        json_path = temp_dir / "output.json"
        json_content = export_document(result, "json", json_path)
        assert json_path.exists()
        assert len(json_content) > 100
        
        # Step 4: Export to Markdown
        md_path = temp_dir / "output.md"
        md_content = export_document(
            result, 
            "markdown", 
            md_path,
            include_adaptive=True,
            include_confidence=True,
        )
        assert md_path.exists()
        assert "## Questions" in md_content
        assert "### Question 1" in md_content
        
        # Step 5: Generate debug overlays
        debug_dir = temp_dir / "debug"
        overlay_paths = generate_debug_overlays(
            pdf_path,
            json_path,
            debug_dir,
            dpi=150
        )
        assert len(overlay_paths) == 2  # One per page
        for path in overlay_paths:
            assert path.exists()
    
    def test_error_handling(self, temp_dir):
        """Test error handling in the pipeline."""
        # Test with non-existent file
        with pytest.raises(Exception):
            convert(temp_dir / "nonexistent.pdf")
        
        # Test with empty PDF
        empty_pdf = temp_dir / "empty.pdf"
        c = canvas.Canvas(str(empty_pdf), pagesize=letter)
        c.save()
        
        result = convert(empty_pdf, assets_dir=temp_dir / "assets")
        assert result.total_questions == 0
        
        # Validation should flag empty document
        issues = validate(result)
        assert any(i.message == "No questions found in document" for i in issues)
    
    def test_adaptive_metadata_roundtrip(self, temp_dir):
        """Test that adaptive metadata survives JSON roundtrip."""
        # Create PDF
        pdf_path = temp_dir / "test.pdf"
        self.create_simple_pdf(pdf_path)
        
        # Convert
        result = convert(pdf_path, assets_dir=temp_dir / "assets")
        
        # Add adaptive metadata to first question
        if result.questions:
            q = result.questions[0]
            q.skills.append({
                "id": "math.arithmetic.addition",
                "weight": 1.0,
                "name": "Addition"
            })
            q.difficulty = {
                "scale": "0-1",
                "value": 0.3
            }
            q.constraints.exposure_max = 0.25
        
        # Export to JSON
        json_path = temp_dir / "adaptive.json"
        export_document(result, "json", json_path)
        
        # Re-import and verify
        import json
        with open(json_path) as f:
            data = json.load(f)
        
        reimported = DocumentResult.model_validate(data)
        
        if reimported.questions:
            q = reimported.questions[0]
            assert len(q.skills) == 1
            assert q.skills[0].id == "math.arithmetic.addition"
            assert q.difficulty.value == 0.3
            assert q.constraints.exposure_max == 0.25


if __name__ == "__main__":
    pytest.main([__file__, "-v"])