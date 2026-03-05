# ExamParse 📄➡️📊

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

A powerful Python library for converting exam PDFs (AP/SAT/ACT) to structured JSON with high-fidelity extraction of questions, choices, math (LaTeX), images/figures, and tables.

## 📋 Table of Contents
- [Features](#-features)
- [Installation](#-installation)
- [Quick Start](#-quick-start)
- [Usage Examples](#-usage-examples)
- [JSON Output Format](#-json-output-format)
- [Architecture](#-architecture)
- [Development](#-development)
- [License](#-license)

## 🚀 Features

### Core Capabilities
- ✅ **Comprehensive Extraction**: Questions, multiple-choice options, math formulas (LaTeX), images, figures, and tables
- ✅ **Adaptive Testing Ready**: Full support for skills, difficulty, IRT parameters, and constraints
- ✅ **Multi-Backend Support**: Pluggable architecture for different extraction strategies
- ✅ **Smart Layout Detection**: Handles multi-column layouts and page-spanning questions
- ✅ **Intelligent Asset Attachment**: Automatically associates figures/tables with relevant questions

### Advanced Features
- 🔬 **OCR Support**: Automatic OCR for scanned pages using Tesseract
- 🧮 **Math Recognition**: LaTeX conversion of formulas using pix2tex
- 🎯 **Debug Tools**: Visual overlay generation with color-coded bounding boxes
- 📊 **Confidence Scoring**: Quality metrics and validation flags for review
- 📝 **Multiple Export Formats**: JSON and Markdown with customizable options

## 📦 Installation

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

## 🎯 Quick Start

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

## 📋 Usage Examples

### Converting Different PDF Types

```bash
# Digital PDF with math formulas
examparse convert math_exam.pdf --math-ocr --assets-dir ./assets/

# Scanned PDF requiring OCR
examparse convert scanned_exam.pdf --ocr always --dpi 300

# Mixed digital/scanned content
examparse convert mixed_exam.pdf --ocr auto

# Two-column layout
examparse convert ap_exam.pdf --assets-dir ./assets/
```

### Working with Results

```python
from examparse import convert, validate

# Convert and analyze
result = convert("exam.pdf")
print(f"Found {result.total_questions} questions")
print(f"MCQs: {result.mcq_count}")
print(f"Questions needing review: {len(result.needs_review)}")

# Export to different formats
result.to_json("output.json")
result.to_markdown("output.md")
```

## 📄 JSON Output Format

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

## 🏗️ Architecture

ExamParse uses a multi-stage pipeline:

1. **Preflight**: Analyze PDF to determine parsing strategy per page
2. **Rendering**: Convert pages to images for OCR/debugging
3. **Extraction**: Extract text, images, tables, and math using appropriate backends
4. **Reading Order**: Reconstruct logical reading order from layout
5. **Question Detection**: Identify question boundaries using patterns and heuristics
6. **Choice Parsing**: Extract multiple-choice options
7. **Asset Attachment**: Associate figures/tables with questions
8. **Validation**: Score confidence and flag issues

## 🔧 Development

### Running Tests
```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest tests/

# Run with coverage
pytest --cov=examparse tests/
```

### Contributing
1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

### Project Structure
```
examparse/
├── src/examparse/
│   ├── models/          # Pydantic data models
│   ├── core/            # Core processing pipeline
│   ├── backends/        # Extraction backends
│   ├── debug/           # Debug and visualization tools
│   └── cli.py           # Command-line interface
├── tests/               # Test suite
├── pyproject.toml       # Project configuration
└── README.md
```

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🙏 Acknowledgments

- Built with [pdfplumber](https://github.com/jsvine/pdfplumber) for PDF extraction
- OCR powered by [Tesseract](https://github.com/tesseract-ocr/tesseract)
- Math recognition using [pix2tex](https://github.com/lukas-blecher/LaTeX-OCR)
- Table extraction with [Camelot](https://github.com/camelot-dev/camelot)

## 📧 Contact

For questions or support, please open an issue on GitHub.