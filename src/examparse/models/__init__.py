"""Data models for exam parsing."""

from .elements import (
    Element, ElementType, BBox, FontInfo,
    TextElement, ImageElement, TableElement, MathElement
)
from .adaptive import (
    SkillTag, DifficultyScale, Difficulty, 
    IRTModel, IRTParams, Constraints, 
    CalibrationStatus, Calibration
)
from .question import (
    ContentType, ContentBlock, TextBlock, MathBlock, AssetRefBlock,
    ContentBlockUnion, Choice, QuestionKind, AnswerKey,
    Quality, Question, Stimulus
)
from .document import (
    AssetType, Asset, PageInfo, SourceInfo, DocumentResult
)
from .schema import generate_json_schema, save_json_schema, get_compact_schema

__all__ = [
    # Elements
    "Element", "ElementType", "BBox", "FontInfo",
    "TextElement", "ImageElement", "TableElement", "MathElement",
    
    # Adaptive
    "SkillTag", "DifficultyScale", "Difficulty",
    "IRTModel", "IRTParams", "Constraints",
    "CalibrationStatus", "Calibration",
    
    # Question
    "ContentType", "ContentBlock", "TextBlock", "MathBlock", "AssetRefBlock",
    "ContentBlockUnion", "Choice", "QuestionKind", "AnswerKey",
    "Quality", "Question", "Stimulus",
    
    # Document
    "AssetType", "Asset", "PageInfo", "SourceInfo", "DocumentResult",
    
    # Schema
    "generate_json_schema", "save_json_schema", "get_compact_schema"
]