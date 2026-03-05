"""End-to-end tests for the pipeline."""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
import tempfile
import shutil

from examparse.core.pipeline import ExamPipeline, convert
from examparse.models import DocumentResult, Question, QuestionKind


class TestPipelineE2E:
    """Test the complete pipeline end-to-end."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for tests."""
        temp_dir = tempfile.mkdtemp()
        yield Path(temp_dir)
        shutil.rmtree(temp_dir)
    
    @patch('examparse.core.pipeline.preflight')
    @patch('examparse.core.pipeline.PDFPlumberBackend')
    def test_simple_mcq_extraction(self, mock_backend_class, mock_preflight, temp_dir):
        """Test extracting a simple MCQ from mocked data."""
        # Mock preflight
        mock_parse_plan = Mock()
        mock_parse_plan.needs_ocr = False
        mock_parse_plan.total_pages = 1
        mock_parse_plan.file_hash = "test_hash"
        mock_parse_plan.metadata = {}
        mock_parse_plan.get_strategy.return_value.value = "DIGITAL"
        mock_preflight.return_value = mock_parse_plan
        
        # Mock backend
        mock_backend = Mock()
        mock_backend_class.return_value = mock_backend
        
        # Create mock elements
        from examparse.models.elements import TextElement, BBox
        
        elements = [
            TextElement(
                page=1,
                text="1. What is 2 + 2?",
                bbox=BBox(x0=100, y0=700, x1=300, y1=720),
                confidence=1.0
            ),
            TextElement(
                page=1,
                text="A) 3",
                bbox=BBox(x0=100, y0=680, x1=150, y1=700),
                confidence=1.0
            ),
            TextElement(
                page=1,
                text="B) 4",
                bbox=BBox(x0=100, y0=660, x1=150, y1=680),
                confidence=1.0
            ),
            TextElement(
                page=1,
                text="C) 5",
                bbox=BBox(x0=100, y0=640, x1=150, y1=660),
                confidence=1.0
            ),
            TextElement(
                page=1,
                text="D) 6",
                bbox=BBox(x0=100, y0=620, x1=150, y1=640),
                confidence=1.0
            ),
        ]
        
        mock_backend.extract_elements.return_value = {1: elements}
        mock_backend.close = Mock()
        
        # Create pipeline and convert
        pipeline = ExamPipeline(backend=mock_backend, assets_dir=temp_dir / "assets")
        
        # Create a fake PDF path
        fake_pdf = temp_dir / "test.pdf"
        fake_pdf.touch()
        
        result = pipeline.convert(fake_pdf, ocr_mode="never", math_ocr=False)
        
        # Verify result
        assert isinstance(result, DocumentResult)
        assert result.total_questions == 1
        assert result.mcq_count == 1
        
        question = result.questions[0]
        assert question.kind == QuestionKind.MCQ
        assert len(question.choices) == 4
        assert [c.label for c in question.choices] == ["A", "B", "C", "D"]
        
        # Verify stem content
        assert len(question.stem) >= 1
        assert "What is 2 + 2?" in question.stem[0].md
    
    def test_convert_function(self, temp_dir):
        """Test the convenience convert function."""
        with patch('examparse.core.pipeline.ExamPipeline.convert') as mock_convert:
            mock_convert.return_value = DocumentResult(
                source=Mock(file="test.pdf", sha256="test"),
                pages=[],
                questions=[]
            )
            
            fake_pdf = temp_dir / "test.pdf"
            fake_pdf.touch()
            
            result = convert(fake_pdf, assets_dir=temp_dir / "assets")
            
            assert isinstance(result, DocumentResult)
            mock_convert.assert_called_once()