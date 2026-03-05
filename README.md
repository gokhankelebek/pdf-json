# ExamParse

A Python library for converting exam PDFs (AP/SAT/ACT) to structured JSON with high-fidelity extraction of questions, choices, math (LaTeX), images/figures, and tables.

## Features

- **Comprehensive Extraction**: Extract questions, multiple-choice options, math formulas (as LaTeX), images, figures, and tables
- **Adaptive Testing Ready**: JSON output includes fields for skills, difficulty, IRT parameters, and constraints
- **Multi-Backend Support**: Pluggable backends for different extraction strategies
- **OCR Fallback**: Automatic OCR for scanned pages using Tesseract
- **Math Recognition**: LaTeX conversion of mathematical formulas using pix2tex
- **Debug Tools**: Visual overlay generation showing extracted elements and bounding boxes
- **Confidence Scoring**: Quality metrics for extraction confidence and flags for review

## Installation

```bash
pip install examparse
```

For development:

```bash
git clone https://github.com/yourusername/examparse.git
cd examparse
pip install -e ".[dev]"
```

### System Requirements

Some dependencies require system packages:

- **Tesseract** (for OCR): `apt-get install tesseract-ocr` or `brew install tesseract`
- **Poppler** (for PDF rendering): `apt-get install poppler-utils` or `brew install poppler`
- **Ghostscript** (for camelot-py): `apt-get install ghostscript` or `brew install ghostscript`

## Quick Start

### Command Line

```bash
# Convert a PDF to JSON
examparse convert exam.pdf -o output.json --assets-dir assets/

# Validate extracted JSON
examparse validate output.json

# Generate debug overlays
examparse overlay exam.pdf output.json -o debug/
```

### Python API

```python
from examparse import convert, validate

# Convert PDF to structured data
result = convert(
    "exam.pdf",
    assets_dir="assets/",
    ocr="auto",          # "auto" | "always" | "never"
    math_ocr=True,       # run pix2tex on detected formula regions
    dpi=300,
)

# Access extracted data
for question in result.questions:
    print(f"Question {question.id}: {question.kind}")
    if question.choices:
        for choice in question.choices:
            print(f"  {choice.label}: {choice.content}")

# Save to JSON
result.to_json("output.json")

# Validate results
issues = validate(result)
for issue in issues:
    print(f"Warning: {issue}")
```

## JSON Output Format

The output JSON is designed for adaptive testing systems:

```json
{
  "source": {"file": "exam.pdf", "sha256": "..."},
  "pages": [{"page": 1, "width": 612, "height": 792}],
  "assets": [
    {"id": "img_001", "type": "image", "path": "assets/img_001.png", "page": 3, "bbox": [72, 220, 540, 520]}
  ],
  "stimuli": [
    {
      "id": "stim_01",
      "blocks": [
        {"type": "text", "md": "Read the following passage..."},
        {"type": "asset_ref", "asset_id": "img_001"}
      ]
    }
  ],
  "questions": [
    {
      "id": "q_001",
      "kind": "mcq",
      "page_range": [1, 2],
      "stimulus_ref": "stim_01",
      "stem": [
        {"type": "text", "md": "Which of the following..."},
        {"type": "math", "latex": "\\int_0^1 x^2\\,dx", "display": true}
      ],
      "choices": [
        {"label": "A", "content": [{"type": "math", "latex": "1/3"}]},
        {"label": "B", "content": [{"type": "math", "latex": "1/2"}]},
        {"label": "C", "content": [{"type": "text", "md": "None of the above"}]},
        {"label": "D", "content": [{"type": "math", "latex": "1"}]}
      ],
      "answer_key": null,
      "skills": [],
      "difficulty": {"scale": "0-1", "value": null},
      "irt": null,
      "constraints": {"exposure_max": null, "enemy_item_ids": []},
      "calibration": {"status": "uncalibrated", "sample_n": 0},
      "quality": {"source_confidence": 0.93, "needs_review": false, "flags": []}
    }
  ]
}
```

## Architecture

ExamParse uses a multi-stage pipeline:

1. **Preflight**: Analyze PDF to determine parsing strategy per page
2. **Rendering**: Convert pages to images for OCR/debugging
3. **Extraction**: Extract text, images, tables, and math using appropriate backends
4. **Reading Order**: Reconstruct logical reading order from layout
5. **Question Detection**: Identify question boundaries using patterns and heuristics
6. **Choice Parsing**: Extract multiple-choice options
7. **Asset Attachment**: Associate figures/tables with questions
8. **Validation**: Score confidence and flag issues

## License

MIT License - see LICENSE file for details