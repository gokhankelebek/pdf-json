"""PDFPlumber backend for extracting text and images."""

from typing import List, Optional, Dict, Any, Tuple
from pathlib import Path
import uuid
import hashlib
from PIL import Image
import io

import pdfplumber
from pdfplumber.utils import extract_text, get_bbox_overlap

from .base import ExtractionBackend, ExtractionError
from ..models.elements import (
    Element, ElementType, TextElement, ImageElement, 
    TableElement, BBox, FontInfo
)

try:
    from .table_be import extract_tables_with_camelot
    CAMELOT_AVAILABLE = True
except ImportError:
    CAMELOT_AVAILABLE = False


class PDFPlumberBackend(ExtractionBackend):
    """Extract elements using pdfplumber."""
    
    def __init__(
        self, 
        min_text_length: int = 1,
        merge_nearby_text: bool = True,
        merge_threshold: float = 5.0,  # Points
        extract_images: bool = True,
        extract_tables: bool = True,
        assets_dir: Optional[Path] = None,
    ):
        """Initialize pdfplumber backend.
        
        Args:
            min_text_length: Minimum text length to keep
            merge_nearby_text: Whether to merge nearby text blocks
            merge_threshold: Distance threshold for merging text blocks
            extract_images: Whether to extract images
            extract_tables: Whether to detect tables
            assets_dir: Directory to save extracted images
        """
        self.min_text_length = min_text_length
        self.merge_nearby_text = merge_nearby_text
        self.merge_threshold = merge_threshold
        self.extract_images = extract_images
        self.extract_tables = extract_tables
        self.assets_dir = Path(assets_dir) if assets_dir else Path("assets")
        self._pdf = None
        self._extracted_images = []  # Track extracted images
        self.use_camelot = CAMELOT_AVAILABLE  # Use Camelot if available
    
    def get_capabilities(self) -> Dict[str, bool]:
        """Get backend capabilities."""
        return {
            "text": True,
            "images": self.extract_images,
            "tables": self.extract_tables,
            "math": False,  # Math detection requires additional processing
            "ocr": False,   # PDFPlumber doesn't do OCR
        }
    
    def extract_elements(
        self, 
        pdf_path: Path,
        page_nums: Optional[List[int]] = None,
        **kwargs
    ) -> Dict[int, List[Element]]:
        """Extract elements from PDF pages."""
        if not pdf_path.exists():
            raise ExtractionError(f"PDF not found: {pdf_path}")
        
        elements_by_page = {}
        
        # Extract tables with Camelot first if available
        camelot_tables = {}
        if self.extract_tables and self.use_camelot:
            try:
                camelot_tables = extract_tables_with_camelot(
                    pdf_path, page_nums, self.assets_dir
                )
            except Exception as e:
                print(f"Camelot extraction failed, falling back to pdfplumber: {str(e)}")
                camelot_tables = {}
        
        try:
            with pdfplumber.open(pdf_path) as pdf:
                # Determine pages to process
                if page_nums is None:
                    page_nums = list(range(1, len(pdf.pages) + 1))
                
                for page_num in page_nums:
                    if page_num < 1 or page_num > len(pdf.pages):
                        continue
                    
                    page = pdf.pages[page_num - 1]
                    elements = []
                    
                    # Extract text elements
                    text_elements = self._extract_text_elements(page, page_num)
                    elements.extend(text_elements)
                    
                    # Extract images
                    if self.extract_images and page.images:
                        image_elements = self._extract_image_elements(page, page_num)
                        elements.extend(image_elements)
                    
                    # Add Camelot tables if available, otherwise use pdfplumber
                    if self.extract_tables:
                        if page_num in camelot_tables:
                            elements.extend(camelot_tables[page_num])
                        else:
                            table_elements = self._extract_table_elements(page, page_num)
                            elements.extend(table_elements)
                    
                    elements_by_page[page_num] = elements
                    
        except Exception as e:
            raise ExtractionError(f"Failed to extract elements: {str(e)}")
        
        return elements_by_page
    
    def _extract_text_elements(self, page: pdfplumber.page.Page, 
                              page_num: int) -> List[TextElement]:
        """Extract text elements from a page."""
        text_elements = []
        
        # Extract words with positioning
        words = page.extract_words(
            keep_blank_chars=False,
            use_text_flow=True,
            extra_attrs=["fontname", "size"]
        )
        
        if not words:
            return text_elements
        
        # Group words into text blocks
        if self.merge_nearby_text:
            text_blocks = self._group_words_into_blocks(words)
        else:
            # Each word is its own block
            text_blocks = [[w] for w in words]
        
        # Convert to TextElement objects
        for block in text_blocks:
            if not block:
                continue
                
            # Combine text
            text = " ".join(w["text"] for w in block)
            if len(text.strip()) < self.min_text_length:
                continue
            
            # Calculate bounding box for block
            x0 = min(w["x0"] for w in block)
            y0 = min(w["bottom"] for w in block)
            x1 = max(w["x1"] for w in block)
            y1 = max(w["top"] for w in block)
            
            bbox = BBox(x0=x0, y0=y0, x1=x1, y1=y1)
            
            # Extract font info from first word (assuming consistent within block)
            font_info = None
            if "fontname" in block[0] and "size" in block[0]:
                font_info = FontInfo(
                    name=block[0]["fontname"],
                    size=block[0]["size"],
                )
            
            element = TextElement(
                page=page_num,
                text=text,
                bbox=bbox,
                font_info=font_info,
                confidence=1.0,  # PDFPlumber extracts with high confidence
            )
            text_elements.append(element)
        
        return text_elements
    
    def _group_words_into_blocks(self, words: List[Dict]) -> List[List[Dict]]:
        """Group nearby words into text blocks."""
        if not words:
            return []
        
        # Sort words by position (top to bottom, left to right)
        sorted_words = sorted(words, key=lambda w: (-w["top"], w["x0"]))
        
        blocks = []
        current_block = [sorted_words[0]]
        current_line_y = sorted_words[0]["top"]
        
        for word in sorted_words[1:]:
            # Check if word is on same line (within threshold)
            if abs(word["top"] - current_line_y) <= self.merge_threshold:
                # Check horizontal distance to last word in block
                last_word = current_block[-1]
                if word["x0"] - last_word["x1"] <= self.merge_threshold * 3:
                    current_block.append(word)
                else:
                    # Start new block
                    blocks.append(current_block)
                    current_block = [word]
            else:
                # New line - check if it's close to previous line
                if abs(word["top"] - current_block[-1]["bottom"]) <= self.merge_threshold * 2:
                    # Continue block on new line
                    current_block.append(word)
                    current_line_y = word["top"]
                else:
                    # Start new block
                    blocks.append(current_block)
                    current_block = [word]
                    current_line_y = word["top"]
        
        if current_block:
            blocks.append(current_block)
        
        return blocks
    
    def _extract_image_elements(self, page: pdfplumber.page.Page, 
                               page_num: int) -> List[ImageElement]:
        """Extract image elements from a page."""
        image_elements = []
        
        # Ensure assets directory exists
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        
        for i, img_obj in enumerate(page.images):
            # Generate unique asset ID
            asset_id = f"img_{page_num:03d}_{i:03d}"
            
            # Extract bounding box
            bbox = BBox(
                x0=img_obj.get("x0", 0),
                y0=img_obj.get("bottom", 0),
                x1=img_obj.get("x1", 0), 
                y1=img_obj.get("top", 0)
            )
            
            # Try to extract the actual image
            image_path = None
            try:
                # Method 1: Try to extract from the page using bbox
                # Crop the page to the image bbox and save
                cropped = page.within_bbox(
                    (img_obj["x0"], img_obj["top"], img_obj["x1"], img_obj["bottom"])
                )
                
                # Convert to image
                pil_img = cropped.to_image(resolution=150).original
                
                # Save image
                image_path = self.assets_dir / f"{asset_id}.png"
                pil_img.save(image_path, "PNG")
                
                self._extracted_images.append({
                    "asset_id": asset_id,
                    "path": str(image_path),
                    "page": page_num,
                    "bbox": bbox
                })
                
            except Exception as e:
                # If extraction fails, we still record the image location
                print(f"Warning: Could not extract image {asset_id}: {str(e)}")
            
            element = ImageElement(
                page=page_num,
                asset_id=asset_id,
                path=str(image_path) if image_path else None,
                bbox=bbox,
                confidence=0.9 if image_path else 0.5,
            )
            image_elements.append(element)
        
        return image_elements
    
    def get_extracted_images(self) -> List[Dict[str, Any]]:
        """Get list of extracted images with metadata."""
        return self._extracted_images.copy()
    
    def _extract_table_elements(self, page: pdfplumber.page.Page,
                               page_num: int) -> List[TableElement]:
        """Extract table elements from a page."""
        table_elements = []
        
        # Use pdfplumber's table detection
        tables = page.find_tables()
        
        for i, table in enumerate(tables):
            # Extract table data
            try:
                rows = table.extract()
                if not rows or not any(rows):
                    continue
                
                # Clean up rows (convert None to empty string)
                cleaned_rows = []
                for row in rows:
                    cleaned_row = [str(cell) if cell is not None else "" for cell in row]
                    cleaned_rows.append(cleaned_row)
                
                # Generate asset ID
                asset_id = f"table_{page_num:03d}_{i:03d}"
                
                # Get table bounding box
                bbox = BBox(
                    x0=table.bbox[0],
                    y0=table.bbox[1],
                    x1=table.bbox[2],
                    y1=table.bbox[3]
                )
                
                # Convert to markdown (simple format)
                markdown = self._table_to_markdown(cleaned_rows)
                
                element = TableElement(
                    page=page_num,
                    asset_id=asset_id,
                    rows=cleaned_rows,
                    markdown=markdown,
                    bbox=bbox,
                    confidence=0.8,  # Table detection is less certain
                )
                table_elements.append(element)
                
            except Exception:
                # Skip tables that can't be extracted
                continue
        
        return table_elements
    
    def _table_to_markdown(self, rows: List[List[str]]) -> str:
        """Convert table rows to markdown format."""
        if not rows:
            return ""
        
        # Ensure all rows have same number of columns
        max_cols = max(len(row) for row in rows)
        normalized_rows = []
        for row in rows:
            normalized_row = row + [""] * (max_cols - len(row))
            normalized_rows.append(normalized_row)
        
        # Build markdown
        lines = []
        
        # Header row
        if normalized_rows:
            header = normalized_rows[0]
            lines.append("| " + " | ".join(header) + " |")
            lines.append("| " + " | ".join(["---"] * len(header)) + " |")
            
            # Data rows
            for row in normalized_rows[1:]:
                lines.append("| " + " | ".join(row) + " |")
        
        return "\n".join(lines)
    
    def close(self) -> None:
        """Clean up resources."""
        if self._pdf is not None:
            self._pdf.close()
            self._pdf = None