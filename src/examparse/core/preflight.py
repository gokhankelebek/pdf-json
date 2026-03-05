"""Preflight analysis to determine parsing strategy for each page."""

from enum import Enum
from typing import List, Dict, Any, Optional
from pathlib import Path
import hashlib

import pdfplumber
from pydantic import BaseModel, Field


class ParseStrategy(str, Enum):
    """Parsing strategy for a page."""
    DIGITAL = "DIGITAL"      # Text can be extracted directly
    SCANNED = "SCANNED"      # No text, needs OCR
    HYBRID = "HYBRID"        # Some text, but may need OCR supplement
    UNKNOWN = "UNKNOWN"      # Unable to determine


class PageAnalysis(BaseModel):
    """Analysis result for a single page."""
    page_num: int = Field(..., ge=1, description="Page number (1-indexed)")
    strategy: ParseStrategy = Field(..., description="Recommended parsing strategy")
    char_count: int = Field(0, ge=0, description="Number of extractable characters")
    has_images: bool = Field(False, description="Whether page contains images")
    has_tables: bool = Field(False, description="Whether page contains table-like structures")
    confidence: float = Field(1.0, ge=0.0, le=1.0, description="Confidence in analysis")
    notes: List[str] = Field(default_factory=list, description="Analysis notes")
    
    class Config:
        use_enum_values = True


class ParsePlan(BaseModel):
    """Parsing plan for entire document."""
    file_path: str = Field(..., description="Path to PDF file")
    file_hash: str = Field(..., description="SHA256 hash of file")
    total_pages: int = Field(..., ge=1, description="Total number of pages")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="PDF metadata")
    page_analyses: List[PageAnalysis] = Field(..., description="Per-page analysis")
    
    @property
    def needs_ocr(self) -> bool:
        """Check if any page needs OCR."""
        return any(
            p.strategy in [ParseStrategy.SCANNED, ParseStrategy.HYBRID]
            for p in self.page_analyses
        )
    
    @property
    def is_fully_digital(self) -> bool:
        """Check if all pages are digital (no OCR needed)."""
        return all(p.strategy == ParseStrategy.DIGITAL for p in self.page_analyses)
    
    @property
    def ocr_page_count(self) -> int:
        """Count pages that need OCR."""
        return sum(
            1 for p in self.page_analyses
            if p.strategy in [ParseStrategy.SCANNED, ParseStrategy.HYBRID]
        )
    
    def get_strategy(self, page_num: int) -> ParseStrategy:
        """Get strategy for specific page."""
        for analysis in self.page_analyses:
            if analysis.page_num == page_num:
                return analysis.strategy
        return ParseStrategy.UNKNOWN


class PreflightAnalyzer:
    """Analyze PDF to determine parsing strategy."""
    
    def __init__(
        self,
        min_chars_for_digital: int = 100,
        min_chars_for_hybrid: int = 20,
        confidence_threshold: float = 0.8,
    ):
        """Initialize analyzer with configurable thresholds.
        
        Args:
            min_chars_for_digital: Minimum characters to classify as DIGITAL
            min_chars_for_hybrid: Minimum characters to classify as HYBRID (vs SCANNED)
            confidence_threshold: Minimum confidence for classification
        """
        self.min_chars_for_digital = min_chars_for_digital
        self.min_chars_for_hybrid = min_chars_for_hybrid
        self.confidence_threshold = confidence_threshold
    
    def analyze(self, pdf_path: Path) -> ParsePlan:
        """Analyze PDF and create parsing plan.
        
        Args:
            pdf_path: Path to PDF file
            
        Returns:
            ParsePlan with per-page analysis
        """
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")
        
        # Calculate file hash
        file_hash = self._calculate_hash(pdf_path)
        
        page_analyses = []
        metadata = {}
        
        with pdfplumber.open(pdf_path) as pdf:
            # Extract metadata
            if pdf.metadata:
                metadata = {
                    k: str(v) if v else None
                    for k, v in pdf.metadata.items()
                }
            
            # Analyze each page
            for i, page in enumerate(pdf.pages, 1):
                analysis = self._analyze_page(page, i)
                page_analyses.append(analysis)
        
        return ParsePlan(
            file_path=str(pdf_path),
            file_hash=file_hash,
            total_pages=len(page_analyses),
            metadata=metadata,
            page_analyses=page_analyses,
        )
    
    def _analyze_page(self, page: pdfplumber.page.Page, page_num: int) -> PageAnalysis:
        """Analyze a single page.
        
        Args:
            page: pdfplumber Page object
            page_num: Page number (1-indexed)
            
        Returns:
            PageAnalysis for the page
        """
        notes = []
        confidence = 1.0
        
        # Extract text
        text = page.extract_text() or ""
        char_count = len(text.strip())
        
        # Check for images
        has_images = bool(page.images)
        if has_images:
            notes.append(f"Contains {len(page.images)} image(s)")
        
        # Check for table-like structures
        # Look for many horizontal/vertical lines which might indicate tables
        has_tables = False
        if page.lines:
            h_lines = [l for l in page.lines if abs(l["y0"] - l["y1"]) < 1]
            v_lines = [l for l in page.lines if abs(l["x0"] - l["x1"]) < 1]
            if len(h_lines) > 3 and len(v_lines) > 3:
                has_tables = True
                notes.append("Contains table-like structures")
        
        # Determine strategy
        if char_count >= self.min_chars_for_digital:
            strategy = ParseStrategy.DIGITAL
            notes.append(f"Sufficient text extracted ({char_count} chars)")
        elif char_count >= self.min_chars_for_hybrid:
            strategy = ParseStrategy.HYBRID
            notes.append(f"Limited text extracted ({char_count} chars), may need OCR")
            confidence = 0.7
        elif has_images and char_count == 0:
            strategy = ParseStrategy.SCANNED
            notes.append("No text extracted, appears to be scanned")
            confidence = 0.9
        else:
            strategy = ParseStrategy.UNKNOWN
            notes.append("Unable to determine page type")
            confidence = 0.5
        
        # Adjust confidence based on content
        if has_images and strategy == ParseStrategy.DIGITAL:
            # Images in a digital PDF might contain important content
            notes.append("Digital page with images - check if images contain text")
            confidence = min(confidence, 0.85)
        
        return PageAnalysis(
            page_num=page_num,
            strategy=strategy,
            char_count=char_count,
            has_images=has_images,
            has_tables=has_tables,
            confidence=confidence,
            notes=notes,
        )
    
    def _calculate_hash(self, file_path: Path) -> str:
        """Calculate SHA256 hash of file.
        
        Args:
            file_path: Path to file
            
        Returns:
            Hex string of SHA256 hash
        """
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()


def preflight(
    pdf_path: Path,
    min_chars_for_digital: int = 100,
    min_chars_for_hybrid: int = 20,
) -> ParsePlan:
    """Convenience function to analyze a PDF.
    
    Args:
        pdf_path: Path to PDF file
        min_chars_for_digital: Minimum characters to classify as DIGITAL
        min_chars_for_hybrid: Minimum characters to classify as HYBRID
        
    Returns:
        ParsePlan with analysis results
    """
    analyzer = PreflightAnalyzer(
        min_chars_for_digital=min_chars_for_digital,
        min_chars_for_hybrid=min_chars_for_hybrid,
    )
    return analyzer.analyze(pdf_path)