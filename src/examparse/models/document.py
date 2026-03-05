"""Document-level models."""

from enum import Enum
from typing import List, Optional, Dict, Any
from datetime import datetime
from pathlib import Path
import hashlib
import json

from pydantic import BaseModel, Field

from .elements import BBox
from .question import Question, Stimulus


class AssetType(str, Enum):
    """Type of extracted asset."""
    IMAGE = "image"
    TABLE = "table"
    FIGURE = "figure"
    DIAGRAM = "diagram"


class Asset(BaseModel):
    """Extracted asset (image, table, etc.)."""
    id: str = Field(..., description="Unique asset identifier")
    type: AssetType = Field(..., description="Asset type")
    path: str = Field(..., description="Path to asset file")
    page: int = Field(..., ge=1, description="Page number where asset appears")
    bbox: Optional[BBox] = Field(None, description="Bounding box on page")
    caption: Optional[str] = Field(None, description="Detected caption")
    referenced_by: List[str] = Field(
        default_factory=list,
        description="Question IDs that reference this asset"
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Additional metadata"
    )
    
    class Config:
        use_enum_values = True


class PageInfo(BaseModel):
    """Information about a PDF page."""
    page: int = Field(..., ge=1, description="Page number (1-indexed)")
    width: float = Field(..., gt=0, description="Page width in points")
    height: float = Field(..., gt=0, description="Page height in points")
    rotation: int = Field(0, description="Page rotation in degrees")
    parse_strategy: Optional[str] = Field(
        None,
        description="Parsing strategy used (DIGITAL, SCANNED, HYBRID)"
    )


class SourceInfo(BaseModel):
    """Source document information."""
    file: str = Field(..., description="Original filename")
    sha256: Optional[str] = Field(None, description="SHA256 hash of file")
    created_at: datetime = Field(
        default_factory=datetime.now,
        description="Timestamp of extraction"
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="PDF metadata (title, author, etc.)"
    )


class DocumentResult(BaseModel):
    """Complete extraction result for a document."""
    source: SourceInfo = Field(..., description="Source document info")
    pages: List[PageInfo] = Field(..., description="Page information")
    assets: List[Asset] = Field(
        default_factory=list,
        description="Extracted assets"
    )
    stimuli: List[Stimulus] = Field(
        default_factory=list,
        description="Shared stimuli"
    )
    questions: List[Question] = Field(
        default_factory=list,
        description="Extracted questions"
    )
    extraction_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Extraction process metadata"
    )
    
    def to_json(self, path: Optional[str] = None, indent: int = 2) -> str:
        """Convert to JSON string or save to file."""
        json_str = self.model_dump_json(indent=indent, exclude_none=False)
        
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(json_str)
        
        return json_str
    
    def to_markdown(self, path: Optional[str] = None) -> str:
        """Export questions to markdown format."""
        lines = [f"# {self.source.file}", ""]
        
        for i, question in enumerate(self.questions, 1):
            lines.append(f"## Question {i} (ID: {question.id})")
            lines.append("")
            
            # Render stem
            lines.append("**Stem:**")
            for block in question.stem:
                if block.type == "text":
                    lines.append(block.md)
                elif block.type == "math":
                    if block.display:
                        lines.append(f"\n$${block.latex}$$\n")
                    else:
                        lines.append(f"${block.latex}$")
                elif block.type == "asset_ref":
                    asset = self.get_asset(block.asset_id)
                    if asset:
                        lines.append(f"\n![{asset.caption or asset.type}]({asset.path})\n")
            
            lines.append("")
            
            # Render choices
            if question.choices:
                lines.append("**Choices:**")
                for choice in question.choices:
                    content_parts = []
                    for block in choice.content:
                        if block.type == "text":
                            content_parts.append(block.md)
                        elif block.type == "math":
                            if block.display:
                                content_parts.append(f"$${block.latex}$$")
                            else:
                                content_parts.append(f"${block.latex}$")
                        elif block.type == "asset_ref":
                            asset = self.get_asset(block.asset_id)
                            if asset:
                                content_parts.append(f"[{asset.type}:{asset.id}]")
                    
                    lines.append(f"- **{choice.label}**: {' '.join(content_parts)}")
            
            # Add metadata
            lines.append("")
            lines.append(f"*Type: {question.kind} | Pages: {question.page_range} | "
                        f"Confidence: {question.quality.source_confidence:.2f}*")
            
            if question.quality.flags:
                lines.append(f"*Flags: {', '.join(question.quality.flags)}*")
            
            lines.append("")
            lines.append("---")
            lines.append("")
        
        markdown = "\n".join(lines)
        
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(markdown)
        
        return markdown
    
    def get_asset(self, asset_id: str) -> Optional[Asset]:
        """Get asset by ID."""
        for asset in self.assets:
            if asset.id == asset_id:
                return asset
        return None
    
    def get_questions_by_page(self, page: int) -> List[Question]:
        """Get all questions that appear on a specific page."""
        return [q for q in self.questions if page in q.pages]
    
    def get_questions_by_skill(self, skill_id: str) -> List[Question]:
        """Get all questions tagged with a specific skill."""
        return [q for q in self.questions 
                if any(s.id == skill_id for s in q.skills)]
    
    @property
    def total_pages(self) -> int:
        """Total number of pages in document."""
        return len(self.pages)
    
    @property
    def total_questions(self) -> int:
        """Total number of questions extracted."""
        return len(self.questions)
    
    @property
    def mcq_count(self) -> int:
        """Number of multiple choice questions."""
        return sum(1 for q in self.questions if q.kind == "mcq")
    
    @property
    def needs_review(self) -> List[str]:
        """List of question IDs that need review."""
        return [q.id for q in self.questions if q.quality.needs_review]
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }