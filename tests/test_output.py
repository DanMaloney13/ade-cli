"""Tests for ade_cli.output module."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ade_cli.output import (
    extract_output_path,
    find_existing_parse,
    load_classes,
    load_schema,
    mirror_output_path,
    parse_output_path,
    save_json,
    save_markdown,
    split_output_path,
)


def test_parse_output_path():
    p = parse_output_path(Path("/docs/invoice.pdf"))
    assert p == Path("/docs/invoice.parse.md")


def test_parse_output_path_with_output_dir():
    p = parse_output_path(Path("/docs/invoice.pdf"), Path("/out"))
    assert p == Path("/out/invoice.parse.md")


def test_extract_output_path():
    p = extract_output_path(Path("/docs/invoice.pdf"))
    assert p == Path("/docs/invoice.extract.json")


def test_extract_output_path_from_parse_md():
    p = extract_output_path(Path("/docs/invoice.parse.md"))
    assert p == Path("/docs/invoice.extract.json")


def test_split_output_path():
    p = split_output_path(Path("/docs/packet.pdf"))
    assert p == Path("/docs/packet.split.json")


def test_mirror_output_path(tmp_path):
    input_dir = tmp_path / "inbox"
    input_file = input_dir / "client_a" / "invoice.pdf"
    output_dir = tmp_path / "results"

    result = mirror_output_path(input_file, input_dir, output_dir, ".extract.json")
    assert result == output_dir / "client_a" / "invoice.extract.json"
    assert result.parent.exists()


def test_save_markdown(tmp_path):
    out = tmp_path / "test.parse.md"
    save_markdown("# Hello", out)
    assert out.read_text() == "# Hello"


def test_save_json_dict(tmp_path):
    out = tmp_path / "test.json"
    save_json({"key": "value"}, out)
    data = json.loads(out.read_text())
    assert data == {"key": "value"}


def test_find_existing_parse(tmp_path):
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"dummy")
    assert find_existing_parse(pdf) is None

    parse_md = tmp_path / "doc.parse.md"
    parse_md.write_text("parsed")
    assert find_existing_parse(pdf) == parse_md


def test_load_schema_from_file(tmp_path):
    schema_file = tmp_path / "schema.json"
    schema_file.write_text('{"type": "object"}')
    result = load_schema(str(schema_file))
    assert result == {"type": "object"}


def test_load_schema_inline():
    result = load_schema('{"type": "object", "properties": {}}')
    assert result["type"] == "object"


def test_load_schema_invalid_json():
    with pytest.raises(ValueError, match="Invalid JSON schema"):
        load_schema('{"broken":}')


def test_load_schema_file_not_found():
    with pytest.raises(ValueError, match="Schema file not found"):
        load_schema("/nonexistent/schema.json")


def test_load_classes_array():
    result = load_classes('[{"name": "Invoice"}, {"name": "Receipt"}]')
    assert len(result) == 2
    assert result[0]["name"] == "Invoice"


def test_load_classes_single_object():
    result = load_classes('{"name": "Invoice"}')
    assert len(result) == 1
