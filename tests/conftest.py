"""Pytest configuration and shared fixtures."""

import pytest
from pathlib import Path


@pytest.fixture
def fixtures_dir():
    """Return path to test fixtures directory."""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_pdf_path(fixtures_dir):
    """Return path to a sample PDF file."""
    return fixtures_dir / "pdfs" / "sample_exam.pdf"


@pytest.fixture
def expected_json_path(fixtures_dir):
    """Return path to expected JSON output."""
    return fixtures_dir / "expected" / "sample_exam.json"