"""Tests for preflight module."""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock

from examparse.core.preflight import (
    ParseStrategy, PageAnalysis, ParsePlan, 
    PreflightAnalyzer, preflight
)


class TestPageAnalysis:
    """Test PageAnalysis model."""
    
    def test_page_analysis_creation(self):
        """Test creating a PageAnalysis."""
        analysis = PageAnalysis(
            page_num=1,
            strategy=ParseStrategy.DIGITAL,
            char_count=500,
            has_images=True,
            has_tables=False,
            confidence=0.95,
            notes=["Test note"]
        )
        
        assert analysis.page_num == 1
        assert analysis.strategy == ParseStrategy.DIGITAL
        assert analysis.char_count == 500
        assert analysis.has_images is True
        assert analysis.has_tables is False
        assert analysis.confidence == 0.95
        assert "Test note" in analysis.notes
    
    def test_page_analysis_validation(self):
        """Test PageAnalysis validation."""
        # Page number must be >= 1
        with pytest.raises(ValueError):
            PageAnalysis(page_num=0, strategy=ParseStrategy.DIGITAL)
        
        # Confidence must be between 0 and 1
        with pytest.raises(ValueError):
            PageAnalysis(page_num=1, strategy=ParseStrategy.DIGITAL, confidence=1.5)


class TestParsePlan:
    """Test ParsePlan model."""
    
    def test_parse_plan_properties(self):
        """Test ParsePlan computed properties."""
        plan = ParsePlan(
            file_path="/test.pdf",
            file_hash="abcd1234",
            total_pages=3,
            page_analyses=[
                PageAnalysis(page_num=1, strategy=ParseStrategy.DIGITAL),
                PageAnalysis(page_num=2, strategy=ParseStrategy.SCANNED),
                PageAnalysis(page_num=3, strategy=ParseStrategy.HYBRID),
            ]
        )
        
        assert plan.needs_ocr is True
        assert plan.is_fully_digital is False
        assert plan.ocr_page_count == 2
        assert plan.get_strategy(1) == ParseStrategy.DIGITAL
        assert plan.get_strategy(2) == ParseStrategy.SCANNED
        assert plan.get_strategy(3) == ParseStrategy.HYBRID
        assert plan.get_strategy(99) == ParseStrategy.UNKNOWN
    
    def test_fully_digital_plan(self):
        """Test plan with all digital pages."""
        plan = ParsePlan(
            file_path="/test.pdf",
            file_hash="abcd1234",
            total_pages=2,
            page_analyses=[
                PageAnalysis(page_num=1, strategy=ParseStrategy.DIGITAL),
                PageAnalysis(page_num=2, strategy=ParseStrategy.DIGITAL),
            ]
        )
        
        assert plan.needs_ocr is False
        assert plan.is_fully_digital is True
        assert plan.ocr_page_count == 0


class TestPreflightAnalyzer:
    """Test PreflightAnalyzer."""
    
    def test_analyzer_initialization(self):
        """Test analyzer initialization with custom thresholds."""
        analyzer = PreflightAnalyzer(
            min_chars_for_digital=200,
            min_chars_for_hybrid=50,
            confidence_threshold=0.9
        )
        
        assert analyzer.min_chars_for_digital == 200
        assert analyzer.min_chars_for_hybrid == 50
        assert analyzer.confidence_threshold == 0.9
    
    @patch('examparse.core.preflight.pdfplumber.open')
    def test_analyze_digital_page(self, mock_pdf_open):
        """Test analyzing a digital page with extractable text."""
        # Mock page with text
        mock_page = Mock()
        mock_page.extract_text.return_value = "This is a test page with lots of text. " * 10
        mock_page.images = []
        mock_page.lines = []
        
        # Mock PDF
        mock_pdf = MagicMock()
        mock_pdf.pages = [mock_page]
        mock_pdf.metadata = {"Title": "Test PDF"}
        mock_pdf.__enter__.return_value = mock_pdf
        mock_pdf_open.return_value = mock_pdf
        
        # Create test file
        test_path = Path("/tmp/test.pdf")
        with patch.object(Path, 'exists', return_value=True):
            with patch('builtins.open', create=True):
                analyzer = PreflightAnalyzer()
                plan = analyzer.analyze(test_path)
        
        assert plan.total_pages == 1
        assert len(plan.page_analyses) == 1
        assert plan.page_analyses[0].strategy == ParseStrategy.DIGITAL
        assert plan.page_analyses[0].char_count > 100
        assert not plan.page_analyses[0].has_images
        assert not plan.page_analyses[0].has_tables
    
    @patch('examparse.core.preflight.pdfplumber.open')
    def test_analyze_scanned_page(self, mock_pdf_open):
        """Test analyzing a scanned page with no text."""
        # Mock page with no text but images
        mock_page = Mock()
        mock_page.extract_text.return_value = ""
        mock_page.images = [{"x0": 0, "y0": 0, "x1": 100, "y1": 100}]
        mock_page.lines = []
        
        # Mock PDF
        mock_pdf = MagicMock()
        mock_pdf.pages = [mock_page]
        mock_pdf.metadata = {}
        mock_pdf.__enter__.return_value = mock_pdf
        mock_pdf_open.return_value = mock_pdf
        
        # Create test file
        test_path = Path("/tmp/test.pdf")
        with patch.object(Path, 'exists', return_value=True):
            with patch('builtins.open', create=True):
                analyzer = PreflightAnalyzer()
                plan = analyzer.analyze(test_path)
        
        assert plan.page_analyses[0].strategy == ParseStrategy.SCANNED
        assert plan.page_analyses[0].char_count == 0
        assert plan.page_analyses[0].has_images
        assert plan.needs_ocr
    
    @patch('examparse.core.preflight.pdfplumber.open')
    def test_analyze_hybrid_page(self, mock_pdf_open):
        """Test analyzing a hybrid page with limited text."""
        # Mock page with limited text
        mock_page = Mock()
        mock_page.extract_text.return_value = "Question 1"  # Only 10 chars
        mock_page.images = [{"x0": 0, "y0": 0, "x1": 100, "y1": 100}]
        mock_page.lines = []
        
        # Mock PDF
        mock_pdf = MagicMock()
        mock_pdf.pages = [mock_page]
        mock_pdf.metadata = {}
        mock_pdf.__enter__.return_value = mock_pdf
        mock_pdf_open.return_value = mock_pdf
        
        # Create test file
        test_path = Path("/tmp/test.pdf")
        with patch.object(Path, 'exists', return_value=True):
            with patch('builtins.open', create=True):
                analyzer = PreflightAnalyzer(
                    min_chars_for_digital=100,
                    min_chars_for_hybrid=5
                )
                plan = analyzer.analyze(test_path)
        
        assert plan.page_analyses[0].strategy == ParseStrategy.HYBRID
        assert 5 <= plan.page_analyses[0].char_count < 100
        assert plan.page_analyses[0].has_images
    
    def test_file_not_found(self):
        """Test handling of missing file."""
        analyzer = PreflightAnalyzer()
        
        with pytest.raises(FileNotFoundError):
            analyzer.analyze(Path("/nonexistent/file.pdf"))


def test_preflight_function():
    """Test convenience preflight function."""
    with patch('examparse.core.preflight.PreflightAnalyzer.analyze') as mock_analyze:
        mock_analyze.return_value = ParsePlan(
            file_path="/test.pdf",
            file_hash="test",
            total_pages=1,
            page_analyses=[]
        )
        
        result = preflight(Path("/test.pdf"), min_chars_for_digital=150)
        
        assert isinstance(result, ParsePlan)
        mock_analyze.assert_called_once()