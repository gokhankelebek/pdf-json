"""Math OCR backend using pix2tex for LaTeX conversion."""

from typing import List, Dict, Optional, Tuple, Any
from pathlib import Path
from PIL import Image
import re

try:
    from pix2tex.cli import LatexOCR
    PIX2TEX_AVAILABLE = True
except ImportError:
    PIX2TEX_AVAILABLE = False
    print("Warning: pix2tex not available. Math OCR support disabled.")

from ..models.elements import Element, TextElement, MathElement, BBox


class MathDetector:
    """Detect mathematical regions in text and images."""
    
    def __init__(
        self,
        min_confidence: float = 0.7,
        math_indicators: Optional[List[str]] = None,
    ):
        """Initialize math detector.
        
        Args:
            min_confidence: Minimum confidence for detection
            math_indicators: List of regex patterns indicating math
        """
        self.min_confidence = min_confidence
        
        # Default math indicators
        default_indicators = [
            r'[\^_]',  # Superscript/subscript indicators
            r'\\[a-zA-Z]+',  # LaTeX commands
            r'[∫∑∏∂∇±≈≠≤≥]',  # Math symbols
            r'\d+\s*[+\-*/]\s*\d+',  # Basic arithmetic
            r'[a-zA-Z]\s*=\s*',  # Equations
            r'\\frac\{',  # Fractions
            r'\\sqrt[\{\[]',  # Square roots
            r'\([^)]{3,}\)',  # Parenthetical expressions
            r'[a-zA-Z]+\([^)]+\)',  # Functions
        ]
        
        self.math_indicators = math_indicators or default_indicators
        self.compiled_patterns = [
            re.compile(pattern) for pattern in self.math_indicators
        ]
    
    def detect_math_regions(
        self, 
        elements: List[Element]
    ) -> List[Tuple[Element, float]]:
        """Detect elements likely containing math.
        
        Returns:
            List of (element, confidence) tuples
        """
        math_candidates = []
        
        for element in elements:
            if isinstance(element, TextElement):
                confidence = self._score_text_for_math(element.text)
                if confidence >= self.min_confidence:
                    math_candidates.append((element, confidence))
        
        return math_candidates
    
    def _score_text_for_math(self, text: str) -> float:
        """Score text for likelihood of containing math."""
        if not text:
            return 0.0
        
        score = 0.0
        matches = 0
        
        # Check each pattern
        for pattern in self.compiled_patterns:
            if pattern.search(text):
                matches += 1
        
        # Base score on pattern matches
        if matches > 0:
            score = min(1.0, matches * 0.3)
        
        # Additional heuristics
        # High ratio of symbols/numbers to letters
        letters = sum(1 for c in text if c.isalpha())
        numbers = sum(1 for c in text if c.isdigit())
        symbols = sum(1 for c in text if not c.isalnum() and not c.isspace())
        
        total_chars = len(text.replace(' ', ''))
        if total_chars > 0:
            symbol_ratio = (numbers + symbols) / total_chars
            if symbol_ratio > 0.3:
                score += 0.2
        
        # Short expressions are more likely to be math
        if len(text) < 50 and (numbers > 0 or symbols > 2):
            score += 0.1
        
        return min(1.0, score)


class Pix2TexMathOCR:
    """Extract LaTeX from math regions using pix2tex."""
    
    def __init__(
        self,
        temperature: float = 0.2,  # Lower = more consistent
        device: str = 'cpu',
    ):
        """Initialize pix2tex OCR.
        
        Args:
            temperature: Generation temperature
            device: Device to run on ('cpu' or 'cuda')
        """
        if not PIX2TEX_AVAILABLE:
            raise ImportError(
                "pix2tex is required for math OCR. "
                "Install with: pip install pix2tex"
            )
        
        self.temperature = temperature
        self.device = device
        self._model = None
    
    @property
    def model(self):
        """Lazy load the model."""
        if self._model is None:
            print("Loading pix2tex model...")
            self._model = LatexOCR()
        return self._model
    
    def process_math_regions(
        self,
        math_candidates: List[Tuple[Element, float]],
        rendered_pages: Dict[int, Any],  # RenderedPage objects
    ) -> List[MathElement]:
        """Convert math regions to LaTeX.
        
        Args:
            math_candidates: List of (element, confidence) tuples
            rendered_pages: Rendered page images for cropping
            
        Returns:
            List of MathElement objects
        """
        math_elements = []
        
        for element, confidence in math_candidates:
            if not element.bbox or element.page not in rendered_pages:
                continue
            
            try:
                # Get rendered page
                rendered_page = rendered_pages[element.page]
                
                # Crop math region from page image
                math_image = self._crop_region(
                    rendered_page.image_path,
                    element.bbox,
                    rendered_page.coordinate_mapping
                )
                
                if math_image:
                    # Run pix2tex
                    latex = self.model(math_image)
                    
                    if latex and latex.strip():
                        # Create MathElement
                        math_elem = MathElement(
                            page=element.page,
                            latex=latex,
                            display=self._is_display_math(element, latex),
                            bbox=element.bbox,
                            raw_text=element.text if isinstance(element, TextElement) else None,
                            confidence=confidence * 0.8,  # Adjust for OCR uncertainty
                        )
                        math_elements.append(math_elem)
                        
            except Exception as e:
                print(f"Math OCR failed for element on page {element.page}: {str(e)}")
        
        return math_elements
    
    def _crop_region(
        self,
        image_path: Path,
        bbox: BBox,
        coord_mapping: Any
    ) -> Optional[Image.Image]:
        """Crop a region from the page image."""
        try:
            # Open page image
            page_image = Image.open(image_path)
            
            # Convert PDF bbox to pixel coordinates
            left, top, right, bottom = coord_mapping.pdf_bbox_to_pixels(
                bbox.x0, bbox.y0, bbox.x1, bbox.y1
            )
            
            # Add small padding
            padding = 5
            left = max(0, left - padding)
            top = max(0, top - padding)
            right = min(page_image.width, right + padding)
            bottom = min(page_image.height, bottom + padding)
            
            # Crop image
            cropped = page_image.crop((left, top, right, bottom))
            
            # Convert to RGB if needed
            if cropped.mode != 'RGB':
                cropped = cropped.convert('RGB')
            
            return cropped
            
        except Exception as e:
            print(f"Failed to crop region: {str(e)}")
            return None
    
    def _is_display_math(self, element: Element, latex: str) -> bool:
        """Determine if math should be displayed (vs inline)."""
        # Check LaTeX content
        display_indicators = [
            r'\\begin\{equation',
            r'\\begin\{align',
            r'\\begin\{gather',
            r'\\int_',
            r'\\sum_',
            r'\\prod_',
            r'\\lim_',
            r'\\frac\{.*\}\{.*\}',
        ]
        
        for pattern in display_indicators:
            if re.search(pattern, latex):
                return True
        
        # Check position/size heuristics
        if element.bbox:
            # Centered elements are often display math
            # Large height suggests display math
            if element.bbox.height > 30:  # Points
                return True
        
        return False


class MathOCRProcessor:
    """Complete math OCR processing pipeline."""
    
    def __init__(
        self,
        detector: Optional[MathDetector] = None,
        ocr: Optional[Pix2TexMathOCR] = None,
    ):
        """Initialize math processor.
        
        Args:
            detector: Math region detector
            ocr: Math OCR engine
        """
        self.detector = detector or MathDetector()
        self.ocr = ocr or (Pix2TexMathOCR() if PIX2TEX_AVAILABLE else None)
    
    def process_elements(
        self,
        elements: List[Element],
        rendered_pages: Optional[Dict[int, Any]] = None,
    ) -> Tuple[List[Element], List[MathElement]]:
        """Process elements to detect and convert math.
        
        Args:
            elements: Input elements
            rendered_pages: Rendered page images
            
        Returns:
            Tuple of (updated_elements, new_math_elements)
        """
        if not self.ocr or not rendered_pages:
            return elements, []
        
        # Detect math regions
        math_candidates = self.detector.detect_math_regions(elements)
        
        if not math_candidates:
            return elements, []
        
        print(f"Found {len(math_candidates)} potential math regions")
        
        # Convert to LaTeX
        math_elements = self.ocr.process_math_regions(
            math_candidates, rendered_pages
        )
        
        print(f"Converted {len(math_elements)} math expressions")
        
        # Update elements list
        # Replace text elements that were converted to math
        updated_elements = []
        converted_elements = {
            elem for elem, _ in math_candidates 
            if any(m.bbox == elem.bbox for m in math_elements)
        }
        
        for elem in elements:
            if elem in converted_elements:
                # Find corresponding math element
                for math_elem in math_elements:
                    if math_elem.bbox == elem.bbox:
                        updated_elements.append(math_elem)
                        break
            else:
                updated_elements.append(elem)
        
        return updated_elements, math_elements


def create_math_processor() -> Optional[MathOCRProcessor]:
    """Create a math OCR processor if available.
    
    Returns:
        MathOCRProcessor or None if dependencies not available
    """
    if not PIX2TEX_AVAILABLE:
        return None
    
    return MathOCRProcessor()