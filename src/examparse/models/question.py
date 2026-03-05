"""Question and choice models."""

from enum import Enum
from typing import List, Optional, Union, Dict, Any
from pydantic import BaseModel, Field, validator

from .adaptive import SkillTag, Difficulty, IRTParams, Constraints, Calibration


class ContentType(str, Enum):
    """Type of content block."""
    TEXT = "text"
    MATH = "math"
    ASSET_REF = "asset_ref"


class ContentBlock(BaseModel):
    """A block of content (text, math, or asset reference)."""
    type: ContentType
    
    class Config:
        use_enum_values = True
        extra = "forbid"


class TextBlock(ContentBlock):
    """Text content block."""
    type: ContentType = Field(ContentType.TEXT, const=True)
    md: str = Field(..., description="Text content in markdown format")


class MathBlock(ContentBlock):
    """Math content block."""
    type: ContentType = Field(ContentType.MATH, const=True)
    latex: str = Field(..., description="LaTeX representation of math")
    display: bool = Field(False, description="Display math (vs inline)")


class AssetRefBlock(ContentBlock):
    """Reference to an asset (image or table)."""
    type: ContentType = Field(ContentType.ASSET_REF, const=True)
    asset_id: str = Field(..., description="ID of referenced asset")


# Union type for all content blocks
ContentBlockUnion = Union[TextBlock, MathBlock, AssetRefBlock]


class Choice(BaseModel):
    """Multiple choice option."""
    label: str = Field(..., description="Choice label (A, B, C, etc.)")
    content: List[ContentBlockUnion] = Field(
        ..., 
        description="Content blocks making up this choice"
    )
    
    @validator("content", each_item=True)
    def validate_content_blocks(cls, v):
        """Ensure content blocks are properly typed."""
        if isinstance(v, dict):
            content_type = v.get("type")
            if content_type == ContentType.TEXT:
                return TextBlock(**v)
            elif content_type == ContentType.MATH:
                return MathBlock(**v)
            elif content_type == ContentType.ASSET_REF:
                return AssetRefBlock(**v)
        return v


class QuestionKind(str, Enum):
    """Type of question."""
    MCQ = "mcq"  # Multiple choice
    FRQ = "frq"  # Free response
    GRIDIN = "gridin"  # Grid-in/numeric response
    MULTI_SELECT = "multi_select"  # Multiple correct answers
    UNKNOWN = "unknown"


class AnswerKey(BaseModel):
    """Answer key for a question."""
    type: str = Field(..., description="Answer type: 'single', 'multiple', 'numeric', 'text'")
    value: Union[str, List[str], float, None] = Field(
        None, 
        description="Correct answer(s)"
    )
    tolerance: Optional[float] = Field(
        None,
        description="Tolerance for numeric answers"
    )
    explanation: Optional[str] = Field(
        None,
        description="Explanation of the answer"
    )


class Quality(BaseModel):
    """Quality metrics for extraction."""
    source_confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Overall extraction confidence"
    )
    needs_review: bool = Field(
        False,
        description="Flag indicating manual review needed"
    )
    flags: List[str] = Field(
        default_factory=list,
        description="Quality flags (e.g., 'low_ocr_confidence', 'missing_choices')"
    )
    
    def add_flag(self, flag: str) -> None:
        """Add a quality flag."""
        if flag not in self.flags:
            self.flags.append(flag)


class Question(BaseModel):
    """A complete question with metadata."""
    id: str = Field(..., description="Unique question identifier")
    kind: QuestionKind = Field(..., description="Question type")
    page_range: List[int] = Field(
        ...,
        min_items=1,
        max_items=2,
        description="Page range [start, end] where question appears"
    )
    stimulus_ref: Optional[str] = Field(
        None,
        description="Reference to shared stimulus"
    )
    stem: List[ContentBlockUnion] = Field(
        ...,
        description="Question stem content blocks"
    )
    choices: Optional[List[Choice]] = Field(
        None,
        description="Multiple choice options (for MCQ)"
    )
    answer_key: Optional[AnswerKey] = Field(
        None,
        description="Answer key (if available)"
    )
    
    # Adaptive testing metadata
    skills: List[SkillTag] = Field(
        default_factory=list,
        description="Skills tested by this question"
    )
    difficulty: Optional[Difficulty] = Field(
        None,
        description="Question difficulty"
    )
    irt: Optional[IRTParams] = Field(
        None,
        description="IRT parameters"
    )
    constraints: Constraints = Field(
        default_factory=Constraints,
        description="Testing constraints"
    )
    calibration: Calibration = Field(
        default_factory=Calibration,
        description="Calibration information"
    )
    quality: Quality = Field(
        ...,
        description="Extraction quality metrics"
    )
    
    # Additional metadata
    meta: Dict[str, Any] = Field(
        default_factory=dict,
        description="Additional metadata"
    )
    
    @validator("stem", "choices", each_item=True)
    def validate_content_blocks(cls, v):
        """Ensure content blocks are properly typed."""
        if isinstance(v, dict):
            content_type = v.get("type")
            if content_type == ContentType.TEXT:
                return TextBlock(**v)
            elif content_type == ContentType.MATH:
                return MathBlock(**v)
            elif content_type == ContentType.ASSET_REF:
                return AssetRefBlock(**v)
        return v
    
    @validator("page_range")
    def validate_page_range(cls, v):
        """Ensure page range is valid."""
        if len(v) == 1:
            return [v[0], v[0]]  # Single page
        elif len(v) == 2:
            if v[0] > v[1]:
                raise ValueError("Invalid page range: start > end")
            return v
        else:
            raise ValueError("Page range must have 1 or 2 elements")
        
    @property
    def pages(self) -> List[int]:
        """Get list of all pages this question spans."""
        if len(self.page_range) == 1:
            return [self.page_range[0]]
        return list(range(self.page_range[0], self.page_range[1] + 1))
    
    class Config:
        use_enum_values = True


class Stimulus(BaseModel):
    """Shared stimulus (passage, figure, etc.) referenced by multiple questions."""
    id: str = Field(..., description="Unique stimulus identifier")
    blocks: List[ContentBlockUnion] = Field(
        ...,
        description="Stimulus content blocks"
    )
    page: Optional[int] = Field(
        None,
        description="Primary page where stimulus appears"
    )
    question_ids: List[str] = Field(
        default_factory=list,
        description="IDs of questions referencing this stimulus"
    )
    
    @validator("blocks", each_item=True)
    def validate_content_blocks(cls, v):
        """Ensure content blocks are properly typed."""
        if isinstance(v, dict):
            content_type = v.get("type")
            if content_type == ContentType.TEXT:
                return TextBlock(**v)
            elif content_type == ContentType.MATH:
                return MathBlock(**v)
            elif content_type == ContentType.ASSET_REF:
                return AssetRefBlock(**v)
        return v