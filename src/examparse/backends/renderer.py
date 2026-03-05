"""PDF page renderer using pypdfium2."""

from pathlib import Path
from typing import List, Optional, Tuple, Dict, Any
import tempfile
from contextlib import contextmanager

import pypdfium2 as pdfium
from PIL import Image
from pydantic import BaseModel, Field


class CoordinateMapping:
    """Mapping between PDF coordinates and image pixel coordinates."""
    
    def __init__(self, pdf_width: float, pdf_height: float, 
                 img_width: int, img_height: int):
        """Initialize coordinate mapping.
        
        Args:
            pdf_width: PDF page width in points
            pdf_height: PDF page height in points
            img_width: Rendered image width in pixels
            img_height: Rendered image height in pixels
        """
        self.pdf_width = pdf_width
        self.pdf_height = pdf_height
        self.img_width = img_width
        self.img_height = img_height
        
        # Calculate scaling factors
        self.x_scale = img_width / pdf_width
        self.y_scale = img_height / pdf_height
    
    def pdf_to_pixels(self, x: float, y: float) -> Tuple[int, int]:
        """Convert PDF coordinates to pixel coordinates.
        
        Args:
            x: X coordinate in PDF points
            y: Y coordinate in PDF points (bottom-up)
            
        Returns:
            (x, y) in pixels (top-down)
        """
        # Convert x coordinate
        px = int(x * self.x_scale)
        
        # Convert y coordinate (flip for top-down pixel coordinates)
        py = int((self.pdf_height - y) * self.y_scale)
        
        return (px, py)
    
    def pixels_to_pdf(self, px: int, py: int) -> Tuple[float, float]:
        """Convert pixel coordinates to PDF coordinates.
        
        Args:
            px: X coordinate in pixels
            py: Y coordinate in pixels (top-down)
            
        Returns:
            (x, y) in PDF points (bottom-up)
        """
        # Convert x coordinate
        x = px / self.x_scale
        
        # Convert y coordinate (flip from top-down to bottom-up)
        y = self.pdf_height - (py / self.y_scale)
        
        return (x, y)
    
    def pdf_bbox_to_pixels(self, x0: float, y0: float, 
                          x1: float, y1: float) -> Tuple[int, int, int, int]:
        """Convert PDF bounding box to pixel bounding box.
        
        Args:
            x0, y0: Bottom-left corner in PDF points
            x1, y1: Top-right corner in PDF points
            
        Returns:
            (left, top, right, bottom) in pixels
        """
        # Convert corners
        left, bottom = self.pdf_to_pixels(x0, y0)
        right, top = self.pdf_to_pixels(x1, y1)
        
        # Ensure correct ordering
        if left > right:
            left, right = right, left
        if top > bottom:
            top, bottom = bottom, top
            
        return (left, top, right, bottom)


class RenderedPage(BaseModel):
    """Information about a rendered page."""
    page_num: int = Field(..., ge=1, description="Page number (1-indexed)")
    image_path: Path = Field(..., description="Path to rendered image")
    width: int = Field(..., gt=0, description="Image width in pixels")
    height: int = Field(..., gt=0, description="Image height in pixels")
    pdf_width: float = Field(..., gt=0, description="PDF page width in points")
    pdf_height: float = Field(..., gt=0, description="PDF page height in points")
    dpi: int = Field(..., gt=0, description="Rendering DPI")
    
    @property
    def coordinate_mapping(self) -> CoordinateMapping:
        """Get coordinate mapping for this page."""
        return CoordinateMapping(
            self.pdf_width, self.pdf_height,
            self.width, self.height
        )


class PDFRenderer:
    """Render PDF pages to images using pypdfium2."""
    
    def __init__(self, dpi: int = 300, format: str = "png"):
        """Initialize renderer.
        
        Args:
            dpi: Dots per inch for rendering
            format: Image format (png, jpg, etc.)
        """
        self.dpi = dpi
        self.format = format.lower()
    
    @contextmanager
    def _open_pdf(self, pdf_path: Path):
        """Context manager to open PDF with pypdfium2.
        
        Args:
            pdf_path: Path to PDF file
            
        Yields:
            pdfium.PdfDocument object
        """
        pdf = pdfium.PdfDocument(str(pdf_path))
        try:
            yield pdf
        finally:
            pdf.close()
    
    def render_page(self, pdf_path: Path, page_num: int, 
                   output_path: Optional[Path] = None) -> RenderedPage:
        """Render a single PDF page to image.
        
        Args:
            pdf_path: Path to PDF file
            page_num: Page number to render (1-indexed)
            output_path: Optional output path for image
            
        Returns:
            RenderedPage with image information
        """
        with self._open_pdf(pdf_path) as pdf:
            if page_num < 1 or page_num > len(pdf):
                raise ValueError(f"Invalid page number: {page_num}")
            
            # Get page (0-indexed internally)
            page = pdf[page_num - 1]
            
            # Get page dimensions in points (72 points = 1 inch)
            pdf_width = page.get_width()
            pdf_height = page.get_height()
            
            # Calculate pixel dimensions based on DPI
            scale = self.dpi / 72.0
            pixel_width = int(pdf_width * scale)
            pixel_height = int(pdf_height * scale)
            
            # Render page to bitmap
            bitmap = page.render(
                scale=scale,
                rotation=0,
                crop=(0, 0, 0, 0),
                greyscale=False,
                optimise_mode=pdfium.OptimiseMode.NONE,
            )
            
            # Convert to PIL Image
            pil_image = bitmap.to_pil()
            
            # Generate output path if not provided
            if output_path is None:
                temp_dir = tempfile.mkdtemp(prefix="examparse_render_")
                output_path = Path(temp_dir) / f"page_{page_num}.{self.format}"
            
            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Save image
            pil_image.save(str(output_path), format=self.format.upper())
            
            # Close bitmap
            bitmap.close()
            
            return RenderedPage(
                page_num=page_num,
                image_path=output_path,
                width=pixel_width,
                height=pixel_height,
                pdf_width=pdf_width,
                pdf_height=pdf_height,
                dpi=self.dpi,
            )
    
    def render_all_pages(self, pdf_path: Path, 
                        output_dir: Optional[Path] = None) -> List[RenderedPage]:
        """Render all pages of a PDF.
        
        Args:
            pdf_path: Path to PDF file
            output_dir: Optional output directory for images
            
        Returns:
            List of RenderedPage objects
        """
        rendered_pages = []
        
        with self._open_pdf(pdf_path) as pdf:
            total_pages = len(pdf)
            
            # Create output directory if needed
            if output_dir is None:
                output_dir = Path(tempfile.mkdtemp(prefix="examparse_render_"))
            else:
                output_dir.mkdir(parents=True, exist_ok=True)
            
            # Render each page
            for page_num in range(1, total_pages + 1):
                output_path = output_dir / f"page_{page_num:03d}.{self.format}"
                rendered = self.render_page(pdf_path, page_num, output_path)
                rendered_pages.append(rendered)
        
        return rendered_pages
    
    def render_pages(self, pdf_path: Path, page_nums: List[int],
                    output_dir: Optional[Path] = None) -> List[RenderedPage]:
        """Render specific pages of a PDF.
        
        Args:
            pdf_path: Path to PDF file
            page_nums: List of page numbers to render (1-indexed)
            output_dir: Optional output directory for images
            
        Returns:
            List of RenderedPage objects
        """
        if not page_nums:
            return []
        
        # Create output directory if needed
        if output_dir is None:
            output_dir = Path(tempfile.mkdtemp(prefix="examparse_render_"))
        else:
            output_dir.mkdir(parents=True, exist_ok=True)
        
        rendered_pages = []
        for page_num in page_nums:
            output_path = output_dir / f"page_{page_num:03d}.{self.format}"
            rendered = self.render_page(pdf_path, page_num, output_path)
            rendered_pages.append(rendered)
        
        return rendered_pages
    
    def get_page_info(self, pdf_path: Path) -> List[Dict[str, Any]]:
        """Get information about all pages without rendering.
        
        Args:
            pdf_path: Path to PDF file
            
        Returns:
            List of page info dictionaries
        """
        page_info = []
        
        with self._open_pdf(pdf_path) as pdf:
            for i, page in enumerate(pdf):
                info = {
                    "page_num": i + 1,
                    "width": page.get_width(),
                    "height": page.get_height(),
                    "rotation": page.get_rotation(),
                }
                page_info.append(info)
        
        return page_info


def render_pdf_pages(
    pdf_path: Path,
    page_nums: Optional[List[int]] = None,
    output_dir: Optional[Path] = None,
    dpi: int = 300,
    format: str = "png"
) -> List[RenderedPage]:
    """Convenience function to render PDF pages.
    
    Args:
        pdf_path: Path to PDF file
        page_nums: Optional list of page numbers to render (all if None)
        output_dir: Optional output directory
        dpi: Rendering DPI
        format: Image format
        
    Returns:
        List of RenderedPage objects
    """
    renderer = PDFRenderer(dpi=dpi, format=format)
    
    if page_nums is None:
        return renderer.render_all_pages(pdf_path, output_dir)
    else:
        return renderer.render_pages(pdf_path, page_nums, output_dir)