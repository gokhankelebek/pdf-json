"""Adaptive testing metadata models."""

from enum import Enum
from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, Field


class SkillTag(BaseModel):
    """Skill or knowledge component tag."""
    id: str = Field(..., description="Unique skill identifier (e.g., 'alg.linear_equations')")
    weight: float = Field(
        1.0, 
        ge=0.0, 
        le=1.0, 
        description="Weight of this skill in the question (0-1)"
    )
    name: Optional[str] = Field(None, description="Human-readable skill name")
    category: Optional[str] = Field(None, description="Skill category/hierarchy")


class DifficultyScale(str, Enum):
    """Difficulty scale type."""
    ZERO_TO_ONE = "0-1"
    ONE_TO_FIVE = "1-5"
    EASY_MEDIUM_HARD = "easy-medium-hard"
    CUSTOM = "custom"


class Difficulty(BaseModel):
    """Question difficulty specification."""
    scale: DifficultyScale = Field(DifficultyScale.ZERO_TO_ONE, description="Difficulty scale type")
    value: Optional[float] = Field(None, description="Difficulty value on the specified scale")
    raw_value: Optional[str] = Field(None, description="Original difficulty value if non-numeric")


class IRTModel(str, Enum):
    """Item Response Theory model type."""
    RASCH = "1PL"  # 1-parameter logistic
    TWO_PL = "2PL"  # 2-parameter logistic
    THREE_PL = "3PL"  # 3-parameter logistic
    GRADED = "GRM"  # Graded response model
    PARTIAL_CREDIT = "PCM"  # Partial credit model


class IRTParams(BaseModel):
    """Item Response Theory parameters."""
    model: IRTModel = Field(..., description="IRT model type")
    a: Optional[float] = Field(None, description="Discrimination parameter")
    b: Optional[float] = Field(None, description="Difficulty parameter")
    c: Optional[float] = Field(None, description="Guessing parameter (3PL only)")
    thresholds: Optional[List[float]] = Field(
        None, 
        description="Threshold parameters for polytomous models"
    )


class Constraints(BaseModel):
    """Question constraints for adaptive testing."""
    exposure_max: Optional[float] = Field(
        None, 
        ge=0.0, 
        le=1.0,
        description="Maximum exposure rate (0-1)"
    )
    enemy_item_ids: List[str] = Field(
        default_factory=list,
        description="Question IDs that should not appear in same test"
    )
    requires_item_ids: List[str] = Field(
        default_factory=list,
        description="Question IDs that must appear before this one"
    )
    content_group: Optional[str] = Field(
        None,
        description="Content balancing group (e.g., 'SAT_Math_HeartOfAlgebra')"
    )
    time_limit_seconds: Optional[int] = Field(
        None,
        ge=0,
        description="Time limit for this question in seconds"
    )
    min_responses: Optional[int] = Field(
        None,
        ge=0,
        description="Minimum responses needed before using in adaptive tests"
    )


class CalibrationStatus(str, Enum):
    """Calibration status of the question."""
    UNCALIBRATED = "uncalibrated"
    PILOT = "pilot"
    PROVISIONAL = "provisional"
    CALIBRATED = "calibrated"
    RETIRED = "retired"


class Calibration(BaseModel):
    """Question calibration information."""
    status: CalibrationStatus = Field(
        CalibrationStatus.UNCALIBRATED,
        description="Current calibration status"
    )
    sample_n: int = Field(
        0,
        ge=0,
        description="Number of responses used for calibration"
    )
    last_calibrated: Optional[datetime] = Field(
        None,
        description="Timestamp of last calibration"
    )
    fit_statistics: Optional[dict] = Field(
        None,
        description="Model fit statistics (chi-square, RMSEA, etc.)"
    )
    reliability: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Item reliability coefficient"
    )