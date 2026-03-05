"""ExamParse: Convert exam PDFs to structured JSON.

A library for extracting questions, choices, math formulas, images, and tables
from exam PDFs (AP/SAT/ACT) into adaptive-testing-ready JSON format.
"""

__version__ = "0.1.0"

from .core.pipeline import convert
from .core.validate import validate_document as validate
from .models import DocumentResult, Question, Asset

__all__ = [
    "__version__",
    "convert",
    "validate",
    "DocumentResult",
    "Question",
    "Asset",
]