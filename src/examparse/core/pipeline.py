"""Main processing pipeline that orchestrates all stages."""

from pathlib import Path
from typing import List, Optional, Dict, Any, Union
import tempfile
import shutil
from datetime import datetime
import uuid

from ..models.document import (
    DocumentResult, SourceInfo, PageInfo, Asset, AssetType
)
from ..models.question import (
    Question, QuestionKind, Quality, TextBlock, ContentBlockUnion
)
from ..models.elements import Element, ImageElement, TableElement

from .preflight import preflight, ParseStrategy
from .reading_order import reconstruct_reading_order
from .question_detect import detect_questions
from .choice_parse import parse_choices
from .validate import validate_document
from .attach_assets import attach_assets_to_questions
from .math_detect import process_math_in_elements

from ..backends.base import ExtractionBackend
from ..backends.pdfplumber_be import PDFPlumberBackend
from ..backends.renderer import render_pdf_pages

try:
    from ..backends.ocr import HybridOCRBackend, TesseractOCRBackend
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False


class ExamPipeline:
    """Main pipeline for converting exam PDFs to structured data."""
    
    def __init__(
        self,
        backend: Optional[ExtractionBackend] = None,
        ocr_backend: Optional[ExtractionBackend] = None,
        assets_dir: Optional[Path] = None,
        temp_dir: Optional[Path] = None,
        dpi: int = 300,
    ):
        """Initialize pipeline.
        
        Args:
            backend: Primary extraction backend (defaults to PDFPlumber)
            ocr_backend: OCR backend for scanned pages
            assets_dir: Directory for saving assets
            temp_dir: Temporary directory for processing
            dpi: DPI for page rendering
        """
        self.assets_dir = Path(assets_dir) if assets_dir else Path("assets")
        self.backend = backend or PDFPlumberBackend(assets_dir=self.assets_dir)
        self.ocr_backend = ocr_backend  # Optional, for future OCR support
        self.temp_dir = Path(temp_dir) if temp_dir else None
        self.dpi = dpi
        
        # Processing state
        self._current_pdf = None
        self._rendered_pages = None
        self._temp_cleanup = []
    
    def convert(
        self,
        pdf_path: Path,
        ocr_mode: str = "auto",
        math_ocr: bool = True,
        **kwargs
    ) -> DocumentResult:
        """Convert PDF to structured document.
        
        Args:
            pdf_path: Path to PDF file
            ocr_mode: OCR mode - "auto", "always", "never"
            math_ocr: Whether to enable math OCR
            **kwargs: Additional options
            
        Returns:
            DocumentResult with extracted questions
        """
        try:
            self._current_pdf = Path(pdf_path)
            
            # Create temporary directory if needed
            if self.temp_dir is None:
                temp_dir = tempfile.mkdtemp(prefix="examparse_")
                self._temp_cleanup.append(temp_dir)
                self.temp_dir = Path(temp_dir)
            
            # Ensure assets directory exists
            self.assets_dir.mkdir(parents=True, exist_ok=True)
            
            # Stage A: Preflight analysis
            print(f"Analyzing PDF structure...")
            parse_plan = preflight(self._current_pdf)
            
            # Stage B: Render pages (for OCR/debugging)
            rendered_pages = None
            if parse_plan.needs_ocr or kwargs.get("render_pages", False):
                print(f"Rendering {parse_plan.total_pages} pages...")
                rendered_pages = render_pdf_pages(
                    self._current_pdf,
                    output_dir=self.temp_dir / "pages",
                    dpi=self.dpi
                )
                self._rendered_pages = rendered_pages
            
            # Stage C: Extract elements
            print(f"Extracting elements...")
            elements_by_page = self._extract_elements(
                parse_plan, rendered_pages, ocr_mode
            )
            
            # Process math if enabled
            if math_ocr and rendered_pages:
                print(f"Processing mathematical content...")
                elements_by_page = process_math_in_elements(
                    elements_by_page, rendered_pages, enable_math_ocr=True
                )
            
            # Stage D: Reading order reconstruction
            print(f"Reconstructing reading order...")
            ordered_elements = reconstruct_reading_order(elements_by_page)
            
            # Stage E: Question boundary detection
            print(f"Detecting questions...")
            question_spans = detect_questions(ordered_elements)
            
            # Stage F: Parse choices and build questions
            print(f"Parsing questions and choices...")
            questions = self._build_questions(ordered_elements, question_spans)
            
            # Stage G: Extract and attach assets
            print(f"Processing assets...")
            assets = self._extract_assets(elements_by_page)
            
            # Attach assets to questions
            if assets and questions:
                print(f"Attaching {len(assets)} assets to questions...")
                questions = attach_assets_to_questions(
                    ordered_elements, question_spans, questions
                )
            
            # Stage H: Basic validation
            print(f"Validating results...")
            document = self._build_document(
                parse_plan, questions, assets, rendered_pages
            )
            
            issues = validate_document(document)
            print(f"Found {len(issues)} validation issues")
            
            # Update extraction metadata
            document.extraction_metadata = {
                "pipeline_version": "0.1.0",
                "ocr_mode": ocr_mode,
                "math_ocr": math_ocr,
                "total_elements": len(ordered_elements),
                "question_spans": len(question_spans),
                "validation_issues": len(issues),
            }
            
            return document
            
        finally:
            self._cleanup()
    
    def _extract_elements(
        self,
        parse_plan,
        rendered_pages: Optional[List] = None,
        ocr_mode: str = "auto"
    ) -> Dict[int, List[Element]]:
        """Extract elements from PDF pages."""
        # Handle OCR modes
        if ocr_mode == "always" and OCR_AVAILABLE:
            # Use OCR for all pages
            print("Using OCR for all pages...")
            backend = TesseractOCRBackend(dpi=self.dpi)
            return backend.extract_elements(self._current_pdf)
        
        elif ocr_mode == "auto" and parse_plan.needs_ocr and OCR_AVAILABLE:
            # Use hybrid backend for mixed documents
            print("Using hybrid extraction (digital + OCR)...")
            ocr_backend = TesseractOCRBackend(dpi=self.dpi)
            backend = HybridOCRBackend(self.backend, ocr_backend)
            return backend.extract_elements(self._current_pdf)
        
        else:
            # Use primary backend only
            return self.backend.extract_elements(self._current_pdf)
    
    def _build_questions(
        self,
        ordered_elements: List[Element],
        question_spans: List
    ) -> List[Question]:
        """Build Question objects from detected spans."""
        questions = []
        
        for i, span in enumerate(question_spans):
            # Parse choices
            choices, is_mcq = parse_choices(
                ordered_elements,
                span.start_idx,
                span.end_idx
            )
            
            # Extract stem elements
            stem_elements = ordered_elements[span.start_idx:span.end_idx + 1]
            
            # Build stem content blocks (simplified - just text for now)
            stem_blocks: List[ContentBlockUnion] = []
            for elem in stem_elements:
                if hasattr(elem, 'text'):  # TextElement
                    # Skip if it's a choice label
                    is_choice = False
                    if choices:
                        for choice in choices:
                            if elem.text.strip().startswith(f"{choice.label})") or \
                               elem.text.strip().startswith(f"({choice.label})"):
                                is_choice = True
                                break
                    
                    if not is_choice:
                        stem_blocks.append(TextBlock(type="text", md=elem.text))
            
            # Create question
            question = Question(
                id=f"q_{i+1:03d}",
                kind=QuestionKind.MCQ if is_mcq else QuestionKind.FRQ,
                page_range=[span.page_range[0], span.page_range[1]],
                stem=stem_blocks,
                choices=choices if is_mcq else None,
                quality=Quality(
                    source_confidence=span.confidence,
                    needs_review=False,
                    flags=[]
                )
            )
            
            if span.question_num:
                question.meta["detected_number"] = span.question_num
            
            questions.append(question)
        
        return questions
    
    def _extract_assets(
        self,
        elements_by_page: Dict[int, List[Element]]
    ) -> List[Asset]:
        """Extract assets from elements."""
        assets = []
        asset_count = 0
        
        for page_num, elements in elements_by_page.items():
            for element in elements:
                if isinstance(element, ImageElement):
                    asset_count += 1
                    asset = Asset(
                        id=element.asset_id or f"img_{asset_count:03d}",
                        type=AssetType.IMAGE,
                        path=f"assets/{element.asset_id or f'img_{asset_count:03d}'}.png",
                        page=page_num,
                        bbox=element.bbox
                    )
                    assets.append(asset)
                    
                elif isinstance(element, TableElement):
                    asset_count += 1
                    asset = Asset(
                        id=element.asset_id or f"table_{asset_count:03d}",
                        type=AssetType.TABLE,
                        path=f"assets/{element.asset_id or f'table_{asset_count:03d}'}.png",
                        page=page_num,
                        bbox=element.bbox,
                        metadata={"rows": len(element.rows)} if element.rows else {}
                    )
                    assets.append(asset)
        
        return assets
    
    def _build_document(
        self,
        parse_plan,
        questions: List[Question],
        assets: List[Asset],
        rendered_pages: Optional[List] = None
    ) -> DocumentResult:
        """Build final document result."""
        # Build page info
        pages = []
        if rendered_pages:
            for rp in rendered_pages:
                page_info = PageInfo(
                    page=rp.page_num,
                    width=rp.pdf_width,
                    height=rp.pdf_height,
                    parse_strategy=parse_plan.get_strategy(rp.page_num).value
                )
                pages.append(page_info)
        else:
            # Use parse plan info
            for i in range(1, parse_plan.total_pages + 1):
                page_info = PageInfo(
                    page=i,
                    width=612,  # Default US Letter width
                    height=792,  # Default US Letter height
                    parse_strategy=parse_plan.get_strategy(i).value
                )
                pages.append(page_info)
        
        # Build source info
        source = SourceInfo(
            file=self._current_pdf.name,
            sha256=parse_plan.file_hash,
            created_at=datetime.now(),
            metadata=parse_plan.metadata
        )
        
        return DocumentResult(
            source=source,
            pages=pages,
            assets=assets,
            questions=questions,
            stimuli=[],  # TODO: Implement stimulus detection
        )
    
    def _cleanup(self):
        """Clean up temporary files."""
        if self._temp_cleanup:
            for path in self._temp_cleanup:
                try:
                    if Path(path).exists():
                        shutil.rmtree(path)
                except Exception:
                    pass
            self._temp_cleanup = []
        
        if self.backend:
            self.backend.close()
        
        if self.ocr_backend:
            self.ocr_backend.close()


def convert(
    pdf_path: Union[str, Path],
    assets_dir: Optional[Union[str, Path]] = None,
    ocr: str = "auto",
    math_ocr: bool = True,
    dpi: int = 300,
    **kwargs
) -> DocumentResult:
    """Convert a PDF to structured document format.
    
    Args:
        pdf_path: Path to PDF file
        assets_dir: Directory for saving assets
        ocr: OCR mode - "auto", "always", "never"
        math_ocr: Whether to enable math OCR
        dpi: DPI for page rendering
        **kwargs: Additional options
        
    Returns:
        DocumentResult with extracted questions
    """
    pipeline = ExamPipeline(
        assets_dir=Path(assets_dir) if assets_dir else None,
        dpi=dpi
    )
    
    return pipeline.convert(
        Path(pdf_path),
        ocr_mode=ocr,
        math_ocr=math_ocr,
        **kwargs
    )