"""Math detection and processing in the pipeline."""

from typing import List, Dict, Optional
from pathlib import Path

from ..models.elements import Element, MathElement
from ..backends.renderer import RenderedPage

try:
    from ..backends.math_ocr import create_math_processor
    MATH_OCR_AVAILABLE = True
except ImportError:
    MATH_OCR_AVAILABLE = False
    
    def create_math_processor():
        return None


def process_math_in_elements(
    elements_by_page: Dict[int, List[Element]],
    rendered_pages: Optional[List[RenderedPage]] = None,
    enable_math_ocr: bool = True,
) -> Dict[int, List[Element]]:
    """Process elements to detect and convert mathematical content.
    
    Args:
        elements_by_page: Elements grouped by page
        rendered_pages: Rendered page images for OCR
        enable_math_ocr: Whether to enable math OCR
        
    Returns:
        Updated elements with math conversions
    """
    if not enable_math_ocr or not MATH_OCR_AVAILABLE or not rendered_pages:
        return elements_by_page
    
    # Create math processor
    processor = create_math_processor()
    if not processor:
        return elements_by_page
    
    # Create rendered pages lookup
    rendered_lookup = {rp.page_num: rp for rp in rendered_pages}
    
    # Process each page
    updated_elements = {}
    total_math_found = 0
    
    for page_num, elements in elements_by_page.items():
        if page_num in rendered_lookup:
            # Process elements for this page
            updated, math_elements = processor.process_elements(
                elements, {page_num: rendered_lookup[page_num]}
            )
            updated_elements[page_num] = updated
            total_math_found += len(math_elements)
        else:
            # No rendered page available
            updated_elements[page_num] = elements
    
    if total_math_found > 0:
        print(f"Detected and converted {total_math_found} math expressions")
    
    return updated_elements