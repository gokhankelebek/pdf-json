"""JSON Schema generation for validation."""

from typing import Dict, Any
import json
from pathlib import Path

from .document import DocumentResult


def generate_json_schema() -> Dict[str, Any]:
    """Generate JSON Schema for DocumentResult."""
    return DocumentResult.model_json_schema()


def save_json_schema(path: str) -> None:
    """Save JSON Schema to file."""
    schema = generate_json_schema()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    
    with open(path, "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=2)


def get_compact_schema() -> Dict[str, Any]:
    """Get a simplified schema focusing on key fields."""
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "ExamParseDocument",
        "type": "object",
        "required": ["source", "pages", "questions"],
        "properties": {
            "source": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {"type": "string"},
                    "sha256": {"type": "string"},
                    "created_at": {"type": "string", "format": "date-time"}
                }
            },
            "pages": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["page", "width", "height"],
                    "properties": {
                        "page": {"type": "integer", "minimum": 1},
                        "width": {"type": "number", "exclusiveMinimum": 0},
                        "height": {"type": "number", "exclusiveMinimum": 0}
                    }
                }
            },
            "assets": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "type", "path", "page"],
                    "properties": {
                        "id": {"type": "string"},
                        "type": {"type": "string", "enum": ["image", "table", "figure", "diagram"]},
                        "path": {"type": "string"},
                        "page": {"type": "integer", "minimum": 1},
                        "bbox": {
                            "type": "object",
                            "required": ["x0", "y0", "x1", "y1"],
                            "properties": {
                                "x0": {"type": "number"},
                                "y0": {"type": "number"},
                                "x1": {"type": "number"},
                                "y1": {"type": "number"}
                            }
                        }
                    }
                }
            },
            "stimuli": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "blocks"],
                    "properties": {
                        "id": {"type": "string"},
                        "blocks": {"type": "array"}
                    }
                }
            },
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "kind", "page_range", "stem", "quality"],
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {"type": "string", "enum": ["mcq", "frq", "gridin", "multi_select", "unknown"]},
                        "page_range": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 2,
                            "items": {"type": "integer", "minimum": 1}
                        },
                        "stimulus_ref": {"type": "string"},
                        "stem": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["type"],
                                "properties": {
                                    "type": {"type": "string", "enum": ["text", "math", "asset_ref"]},
                                    "md": {"type": "string"},
                                    "latex": {"type": "string"},
                                    "display": {"type": "boolean"},
                                    "asset_id": {"type": "string"}
                                }
                            }
                        },
                        "choices": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["label", "content"],
                                "properties": {
                                    "label": {"type": "string"},
                                    "content": {"type": "array"}
                                }
                            }
                        },
                        "answer_key": {
                            "type": "object",
                            "required": ["type"],
                            "properties": {
                                "type": {"type": "string"},
                                "value": {}
                            }
                        },
                        "skills": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["id", "weight"],
                                "properties": {
                                    "id": {"type": "string"},
                                    "weight": {"type": "number", "minimum": 0, "maximum": 1}
                                }
                            }
                        },
                        "difficulty": {
                            "type": "object",
                            "properties": {
                                "scale": {"type": "string"},
                                "value": {"type": "number"}
                            }
                        },
                        "quality": {
                            "type": "object",
                            "required": ["source_confidence", "needs_review", "flags"],
                            "properties": {
                                "source_confidence": {"type": "number", "minimum": 0, "maximum": 1},
                                "needs_review": {"type": "boolean"},
                                "flags": {"type": "array", "items": {"type": "string"}}
                            }
                        }
                    }
                }
            }
        }
    }