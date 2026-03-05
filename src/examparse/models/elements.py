"""Element models representing extracted PDF components."""

from enum import Enum
from typing import Optional, List, Tuple
from pydantic import BaseModel, Field


class ElementType(str, Enum):
    """Type of extracted element."""
    TEXT = "text"
    IMAGE = "image"
    TABLE = "table"
    MATH = "math"
    UNKNOWN = "unknown"


class BBox(BaseModel):
    """Bounding box coordinates."""
    x0: float = Field(..., description="Left coordinate")
    y0: float = Field(..., description="Bottom coordinate (PDF coordinate system)")
    x1: float = Field(..., description="Right coordinate")
    y1: float = Field(..., description="Top coordinate (PDF coordinate system)")
    
    @property
    def width(self) -> float:
        """Width of bounding box."""
        return self.x1 - self.x0
    
    @property
    def height(self) -> float:
        """Height of bounding box."""
        return self.y1 - self.y0
    
    @property
    def center(self) -> Tuple[float, float]:
        """Center point of bounding box."""
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)
    
    def distance_to(self, other: "BBox") -> float:
        """Calculate distance between centers of two bounding boxes."""
        c1 = self.center
        c2 = other.center
        return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2) ** 0.5
    
    def overlaps(self, other: "BBox") -> bool:
        """Check if this bbox overlaps with another."""
        return not (self.x1 < other.x0 or self.x0 > other.x1 or 
                   self.y1 < other.y0 or self.y0 > other.y1)


class FontInfo(BaseModel):
    """Font information for text elements."""
    name: Optional[str] = Field(None, description="Font name")
    size: Optional[float] = Field(None, description="Font size in points")
    flags: Optional[int] = Field(None, description="Font flags (bold, italic, etc)")
    
    @property
    def is_bold(self) -> bool:
        """Check if font is bold."""
        return bool(self.flags and self.flags & (1 << 16))
    
    @property
    def is_italic(self) -> bool:
        """Check if font is italic."""
        return bool(self.flags and self.flags & (1 << 6))


class Element(BaseModel):
    """Base class for all extracted elements."""
    type: ElementType
    page: int = Field(..., ge=1, description="Page number (1-indexed)")
    bbox: Optional[BBox] = Field(None, description="Bounding box coordinates")
    confidence: float = Field(1.0, ge=0.0, le=1.0, description="Extraction confidence")
    
    class Config:
        use_enum_values = True


class TextElement(Element):
    """Text element with content and font information."""
    type: ElementType = Field(ElementType.TEXT, const=True)
    text: str = Field(..., description="Extracted text content")
    font_info: Optional[FontInfo] = Field(None, description="Font information")
    
    @property
    def is_likely_header(self) -> bool:
        """Check if text is likely a header based on font."""
        if not self.font_info:
            return False
        return (self.font_info.is_bold or 
                (self.font_info.size and self.font_info.size > 12))


class ImageElement(Element):
    """Image element with path to extracted image file."""
    type: ElementType = Field(ElementType.IMAGE, const=True)
    asset_id: str = Field(..., description="Unique identifier for the image asset")
    path: Optional[str] = Field(None, description="Path to extracted image file")
    caption: Optional[str] = Field(None, description="Detected image caption")


class TableElement(Element):
    """Table element with structured data."""
    type: ElementType = Field(ElementType.TABLE, const=True)
    asset_id: str = Field(..., description="Unique identifier for the table asset")
    rows: List[List[str]] = Field(..., description="Table cells as 2D array")
    markdown: Optional[str] = Field(None, description="Table in markdown format")
    path: Optional[str] = Field(None, description="Path to table image if saved")


class MathElement(Element):
    """Math element with LaTeX representation."""
    type: ElementType = Field(ElementType.MATH, const=True)
    latex: str = Field(..., description="LaTeX representation of math")
    display: bool = Field(False, description="Display math (vs inline)")
    raw_text: Optional[str] = Field(None, description="Original text before LaTeX conversion")