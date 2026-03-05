"""OCR backend using pytesseract for scanned pages."""

from typing import List, Dict, Optional, Any
from pathlib import Path
import tempfile

try:
    import pytesseract
    from PIL import Image
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False
    print("Warning: pytesseract not available. OCR support disabled.")

from .base import ExtractionBackend, ExtractionError
from ..models.elements import Element, TextElement, BBox
from ..backends.renderer import render_pdf_pages, RenderedPage


class TesseractOCRBackend(ExtractionBackend):
    """Extract text using Tesseract OCR."""
    
    def __init__(
        self,
        lang: str = 'eng',
        config: str = '--psm 1',  # Page segmentation mode
        dpi: int = 300,
        confidence_threshold: float = 30.0,
    ):
        """Initialize Tesseract OCR backend.
        
        Args:
            lang: Language(s) for OCR (e.g., 'eng', 'eng+fra')
            config: Tesseract config string
            dpi: DPI for rendering pages
            confidence_threshold: Minimum confidence for text
        """
        if not TESSERACT_AVAILABLE:
            raise ImportError(
                "pytesseract is required for OCR. "
                "Install with: pip install pytesseract pillow"
            )
        
        # Check if tesseract is installed
        try:
            pytesseract.get_tesseract_version()
        except pytesseract.TesseractNotFoundError:
            raise ImportError(
                "Tesseract not found. Install with:\n"
                "  Ubuntu/Debian: sudo apt-get install tesseract-ocr\n"
                "  macOS: brew install tesseract\n"
                "  Windows: Download from https://github.com/UB-Mannheim/tesseract/wiki"
            )
        
        self.lang = lang
        self.config = config
        self.dpi = dpi
        self.confidence_threshold = confidence_threshold
        self._temp_dir = None
    
    def get_capabilities(self) -> Dict[str, bool]:
        """Get backend capabilities."""
        return {
            "text": True,
            "images": False,  # OCR doesn't extract images
            "tables": False,  # OCR doesn't understand table structure
            "math": False,    # Standard OCR is poor at math
            "ocr": True,
        }
    
    def extract_elements(
        self,
        pdf_path: Path,
        page_nums: Optional[List[int]] = None,
        **kwargs
    ) -> Dict[int, List[Element]]:
        """Extract text elements using OCR."""
        if not pdf_path.exists():
            raise ExtractionError(f"PDF not found: {pdf_path}")
        
        # Create temp directory for rendered pages
        self._temp_dir = tempfile.mkdtemp(prefix="examparse_ocr_")
        temp_path = Path(self._temp_dir)
        
        try:
            # Render pages to images
            print(f"Rendering pages for OCR at {self.dpi} DPI...")
            rendered_pages = render_pdf_pages(
                pdf_path,
                page_nums=page_nums,
                output_dir=temp_path,
                dpi=self.dpi,
                format="png"
            )
            
            # OCR each page
            elements_by_page = {}
            
            for rendered_page in rendered_pages:
                print(f"Running OCR on page {rendered_page.page_num}...")
                page_elements = self._ocr_page(rendered_page)
                elements_by_page[rendered_page.page_num] = page_elements
            
            return elements_by_page
            
        finally:
            # Cleanup temp directory
            if self._temp_dir and Path(self._temp_dir).exists():
                import shutil
                shutil.rmtree(self._temp_dir)
    
    def _ocr_page(self, rendered_page: RenderedPage) -> List[Element]:
        """OCR a single page image."""
        elements = []
        
        # Open image
        image = Image.open(rendered_page.image_path)
        
        # Get detailed OCR data
        ocr_data = pytesseract.image_to_data(
            image,
            lang=self.lang,
            config=self.config,
            output_type=pytesseract.Output.DICT
        )
        
        # Get coordinate mapping
        coord_map = rendered_page.coordinate_mapping
        
        # Group words into text blocks
        current_block = []
        current_bbox = None
        
        n_boxes = len(ocr_data['text'])
        
        for i in range(n_boxes):
            # Skip empty text
            text = ocr_data['text'][i].strip()
            if not text:
                # End current block if we hit empty text
                if current_block:
                    element = self._create_text_element(
                        current_block, current_bbox, 
                        rendered_page.page_num, coord_map
                    )
                    if element:
                        elements.append(element)
                    current_block = []
                    current_bbox = None
                continue
            
            # Get confidence
            conf = float(ocr_data['conf'][i])
            if conf < self.confidence_threshold:
                continue
            
            # Get bounding box in pixels
            x = ocr_data['left'][i]
            y = ocr_data['top'][i]
            w = ocr_data['width'][i]
            h = ocr_data['height'][i]
            
            word_bbox = (x, y, x + w, y + h)
            
            # Check if this word is part of current block
            if current_bbox and self._should_merge_words(current_bbox, word_bbox):
                # Extend current block
                current_block.append(text)
                current_bbox = self._merge_bboxes(current_bbox, word_bbox)
            else:
                # Start new block
                if current_block:
                    element = self._create_text_element(
                        current_block, current_bbox,
                        rendered_page.page_num, coord_map
                    )
                    if element:
                        elements.append(element)
                
                current_block = [text]
                current_bbox = word_bbox
        
        # Don't forget last block
        if current_block:
            element = self._create_text_element(
                current_block, current_bbox,
                rendered_page.page_num, coord_map
            )
            if element:
                elements.append(element)
        
        return elements
    
    def _should_merge_words(
        self, 
        bbox1: tuple, 
        bbox2: tuple,
        h_threshold: float = 50,
        v_threshold: float = 10
    ) -> bool:
        """Check if two words should be merged into same text block."""
        x1_min, y1_min, x1_max, y1_max = bbox1
        x2_min, y2_min, x2_max, y2_max = bbox2
        
        # Check vertical alignment (same line)
        v_overlap = min(y1_max, y2_max) - max(y1_min, y2_min)
        if v_overlap < v_threshold:
            return False
        
        # Check horizontal distance
        h_distance = x2_min - x1_max
        if h_distance > h_threshold:
            return False
        
        return True
    
    def _merge_bboxes(self, bbox1: tuple, bbox2: tuple) -> tuple:
        """Merge two bounding boxes."""
        x1_min, y1_min, x1_max, y1_max = bbox1
        x2_min, y2_min, x2_max, y2_max = bbox2
        
        return (
            min(x1_min, x2_min),
            min(y1_min, y2_min),
            max(x1_max, x2_max),
            max(y1_max, y2_max)
        )
    
    def _create_text_element(
        self,
        words: List[str],
        pixel_bbox: tuple,
        page_num: int,
        coord_map: Any
    ) -> Optional[TextElement]:
        """Create TextElement from OCR words."""
        if not words:
            return None
        
        text = " ".join(words)
        
        # Convert pixel bbox to PDF coordinates
        px_min, py_min, px_max, py_max = pixel_bbox
        
        # Convert corners
        x0, y0 = coord_map.pixels_to_pdf(px_min, py_max)  # Bottom-left
        x1, y1 = coord_map.pixels_to_pdf(px_max, py_min)  # Top-right
        
        bbox = BBox(x0=x0, y0=y0, x1=x1, y1=y1)
        
        return TextElement(
            page=page_num,
            text=text,
            bbox=bbox,
            confidence=0.8,  # OCR confidence is lower than digital text
        )
    
    def close(self) -> None:
        """Clean up resources."""
        if self._temp_dir and Path(self._temp_dir).exists():
            import shutil
            shutil.rmtree(self._temp_dir)


class HybridOCRBackend(ExtractionBackend):
    """Hybrid backend that merges digital text with OCR results."""
    
    def __init__(
        self,
        primary_backend: ExtractionBackend,
        ocr_backend: Optional[TesseractOCRBackend] = None,
        min_text_threshold: int = 20,  # Min chars to skip OCR
    ):
        """Initialize hybrid backend.
        
        Args:
            primary_backend: Backend for digital text extraction
            ocr_backend: OCR backend (creates default if None)
            min_text_threshold: Minimum text to consider page digital
        """
        self.primary_backend = primary_backend
        self.ocr_backend = ocr_backend or TesseractOCRBackend()
        self.min_text_threshold = min_text_threshold
    
    def get_capabilities(self) -> Dict[str, bool]:
        """Get combined capabilities."""
        primary_cap = self.primary_backend.get_capabilities()
        ocr_cap = self.ocr_backend.get_capabilities()
        
        # Combine capabilities
        return {
            "text": True,
            "images": primary_cap.get("images", False),
            "tables": primary_cap.get("tables", False),
            "math": primary_cap.get("math", False),
            "ocr": True,
        }
    
    def extract_elements(
        self,
        pdf_path: Path,
        page_nums: Optional[List[int]] = None,
        **kwargs
    ) -> Dict[int, List[Element]]:
        """Extract using primary backend, supplementing with OCR where needed."""
        # First, extract with primary backend
        primary_elements = self.primary_backend.extract_elements(
            pdf_path, page_nums, **kwargs
        )
        
        # Check which pages need OCR
        pages_needing_ocr = []
        
        for page_num, elements in primary_elements.items():
            # Count text characters
            text_chars = sum(
                len(elem.text) for elem in elements
                if hasattr(elem, 'text')
            )
            
            if text_chars < self.min_text_threshold:
                pages_needing_ocr.append(page_num)
        
        # Run OCR on pages that need it
        if pages_needing_ocr:
            print(f"Running OCR on {len(pages_needing_ocr)} pages with insufficient text...")
            ocr_elements = self.ocr_backend.extract_elements(
                pdf_path, pages_needing_ocr, **kwargs
            )
            
            # Merge results
            for page_num, ocr_elems in ocr_elements.items():
                if page_num in primary_elements:
                    # Merge, preferring digital text
                    primary_elements[page_num].extend(ocr_elems)
                else:
                    primary_elements[page_num] = ocr_elems
        
        return primary_elements
    
    def close(self) -> None:
        """Clean up resources."""
        self.primary_backend.close()
        self.ocr_backend.close()


def create_ocr_backend(
    lang: str = 'eng',
    dpi: int = 300,
) -> TesseractOCRBackend:
    """Create a Tesseract OCR backend.
    
    Args:
        lang: OCR language(s)
        dpi: DPI for page rendering
        
    Returns:
        TesseractOCRBackend instance
    """
    return TesseractOCRBackend(lang=lang, dpi=dpi)