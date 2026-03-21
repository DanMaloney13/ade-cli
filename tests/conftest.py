"""Shared test fixtures for ade-cli tests."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def tmp_pdf(tmp_path: Path) -> Path:
    """Create a dummy PDF file for testing."""
    pdf = tmp_path / "test_doc.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy content")
    return pdf


@pytest.fixture
def tmp_dir_with_files(tmp_path: Path) -> Path:
    """Create a directory with multiple dummy document files."""
    for name in ["invoice.pdf", "receipt.pdf", "photo.png", "notes.txt"]:
        f = tmp_path / name
        if name.endswith(".pdf"):
            f.write_bytes(b"%PDF-1.4 dummy")
        elif name.endswith(".png"):
            f.write_bytes(b"\x89PNG dummy")
        else:
            f.write_text("not a document")
    return tmp_path


@pytest.fixture
def tmp_parse_md(tmp_path: Path) -> Path:
    """Create a dummy .parse.md file."""
    md = tmp_path / "test_doc.parse.md"
    md.write_text("# Parsed Document\n\nSome parsed content here.", encoding="utf-8")
    return md


@pytest.fixture
def sample_schema() -> dict:
    """Return a simple extraction schema."""
    return {
        "type": "object",
        "properties": {
            "total": {
                "type": "number",
                "description": "Invoice total",
            },
            "vendor": {
                "type": "string",
                "description": "Vendor name",
            },
        },
    }


@pytest.fixture
def sample_schema_file(tmp_path: Path, sample_schema: dict) -> Path:
    """Write sample schema to a JSON file."""
    f = tmp_path / "schema.json"
    f.write_text(json.dumps(sample_schema), encoding="utf-8")
    return f


@pytest.fixture
def mock_parse_response() -> MagicMock:
    """Mock SDK parse response."""
    response = MagicMock()
    response.markdown = "# Invoice\n\nVendor: Acme Corp\nTotal: $500.00"
    response.chunks = [MagicMock(), MagicMock(), MagicMock()]
    response.metadata = MagicMock()
    response.metadata.to_dict.return_value = {
        "page_count": 2,
        "duration": 1.5,
        "credits_used": 1,
    }
    response.to_dict.return_value = {
        "markdown": response.markdown,
        "chunks": [{"text": "chunk1"}, {"text": "chunk2"}, {"text": "chunk3"}],
        "metadata": {"page_count": 2, "duration": 1.5, "credits_used": 1},
    }
    return response


@pytest.fixture
def mock_extract_response() -> MagicMock:
    """Mock SDK extract response."""
    response = MagicMock()
    response.to_dict.return_value = {
        "total": 500.00,
        "vendor": "Acme Corp",
    }
    return response


@pytest.fixture
def mock_split_response() -> MagicMock:
    """Mock SDK split response."""
    response = MagicMock()
    response.to_dict.return_value = {
        "splits": [
            {"classification": "Invoice", "pages": [1, 2]},
            {"classification": "Receipt", "pages": [3]},
        ]
    }
    return response
