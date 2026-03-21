"""Tests for CLI commands via typer test runner."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from ade_cli.main import app

runner = CliRunner()


# ── Config commands ──────────────────────────────────────────────────────────


def test_config_set_key(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("ade_cli.config.CONFIG_DIR", tmp_path)

    result = runner.invoke(app, ["config", "set-key", "test_key_123"])
    assert result.exit_code == 0

    data = json.loads(config_file.read_text())
    assert data["api_key"] == "test_key_123"


def test_config_set_region(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("ade_cli.config.CONFIG_DIR", tmp_path)

    result = runner.invoke(app, ["config", "set-region", "eu"])
    assert result.exit_code == 0

    data = json.loads(config_file.read_text())
    assert data["region"] == "eu"


def test_config_set_region_invalid(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("ade_cli.config.CONFIG_DIR", tmp_path)

    result = runner.invoke(app, ["config", "set-region", "mars"])
    assert result.exit_code == 1


def test_config_show(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps({"api_key": "sk_test", "region": "us"}))
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    monkeypatch.delenv("VISION_AGENT_API_KEY", raising=False)

    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0


# ── Version ──────────────────────────────────────────────────────────────────


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "ade-cli" in result.stdout


# ── Help ─────────────────────────────────────────────────────────────────────


def test_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "process" in result.stdout
    assert "parse" in result.stdout
    assert "extract" in result.stdout


def test_process_help():
    result = runner.invoke(app, ["process", "--help"])
    assert result.exit_code == 0
    assert "--schema" in result.stdout
    assert "--json" in result.stdout


def test_extract_help():
    result = runner.invoke(app, ["extract", "--help"])
    assert result.exit_code == 0
    assert "--schema" in result.stdout


def test_parse_help():
    result = runner.invoke(app, ["parse", "--help"])
    assert result.exit_code == 0
    assert "--model" in result.stdout


def test_split_help():
    result = runner.invoke(app, ["split", "--help"])
    assert result.exit_code == 0
    assert "--classes" in result.stdout


def test_jobs_help():
    result = runner.invoke(app, ["jobs", "--help"])
    assert result.exit_code == 0
    assert "list" in result.stdout
    assert "get" in result.stdout
    assert "wait" in result.stdout


# ── Process command ──────────────────────────────────────────────────────────


def test_process_missing_input():
    result = runner.invoke(app, ["process", "/nonexistent/file.pdf"])
    assert result.exit_code == 1


def test_process_single_file_parse(tmp_path, mock_parse_response, monkeypatch):
    pdf = tmp_path / "invoice.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")

    mock_client = MagicMock()
    mock_client.parse.return_value = mock_parse_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(app, ["process", str(pdf)])
    assert result.exit_code == 0

    parse_md = tmp_path / "invoice.parse.md"
    assert parse_md.exists()
    assert "Invoice" in parse_md.read_text()


def test_process_single_file_json(tmp_path, mock_parse_response, monkeypatch):
    pdf = tmp_path / "invoice.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")

    mock_client = MagicMock()
    mock_client.parse.return_value = mock_parse_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(app, ["process", str(pdf), "--json"])
    assert result.exit_code == 0

    data = json.loads(result.stdout)
    assert "markdown" in data


def test_process_with_schema(
    tmp_path, mock_parse_response, mock_extract_response, monkeypatch, sample_schema_file
):
    pdf = tmp_path / "invoice.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")

    mock_client = MagicMock()
    mock_client.parse.return_value = mock_parse_response
    mock_client.extract.return_value = mock_extract_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(
        app, ["process", str(pdf), "--schema", str(sample_schema_file)]
    )
    assert result.exit_code == 0

    extract_json = tmp_path / "invoice.extract.json"
    assert extract_json.exists()


def test_process_directory(tmp_path, mock_parse_response, monkeypatch):
    for name in ["a.pdf", "b.pdf"]:
        (tmp_path / name).write_bytes(b"%PDF-1.4 dummy")

    mock_client = MagicMock()
    mock_client.parse.return_value = mock_parse_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(app, ["process", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / "a.parse.md").exists()
    assert (tmp_path / "b.parse.md").exists()


def test_process_empty_directory(tmp_path, monkeypatch):
    (tmp_path / "readme.txt").write_text("no docs here")

    mock_client = MagicMock()
    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(app, ["process", str(tmp_path)])
    assert result.exit_code == 1


# ── Parse command ────────────────────────────────────────────────────────────


def test_parse_single_file(tmp_path, mock_parse_response, monkeypatch):
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")

    mock_client = MagicMock()
    mock_client.parse.return_value = mock_parse_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(app, ["parse", str(pdf)])
    assert result.exit_code == 0
    assert (tmp_path / "doc.parse.md").exists()


# ── Extract command ──────────────────────────────────────────────────────────


def test_extract_from_parse_md(
    tmp_path, mock_extract_response, monkeypatch, sample_schema_file
):
    parse_md = tmp_path / "invoice.parse.md"
    parse_md.write_text("# Invoice\nTotal: $500")

    mock_client = MagicMock()
    mock_client.extract.return_value = mock_extract_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(
        app, ["extract", str(parse_md), "--schema", str(sample_schema_file)]
    )
    assert result.exit_code == 0
    assert (tmp_path / "invoice.extract.json").exists()


def test_extract_json_output(
    tmp_path, mock_extract_response, monkeypatch, sample_schema_file
):
    parse_md = tmp_path / "invoice.parse.md"
    parse_md.write_text("# Invoice\nTotal: $500")

    mock_client = MagicMock()
    mock_client.extract.return_value = mock_extract_response

    monkeypatch.setattr("ade_cli.main.get_client", lambda region=None: mock_client)

    result = runner.invoke(
        app,
        ["extract", str(parse_md), "--schema", str(sample_schema_file), "--json"],
    )
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["total"] == 500.00


# ── No API key ───────────────────────────────────────────────────────────────


def test_no_api_key_error(tmp_path, monkeypatch):
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4")

    monkeypatch.delenv("VISION_AGENT_API_KEY", raising=False)
    monkeypatch.setattr("ade_cli.config.get_api_key", lambda: None)

    result = runner.invoke(app, ["process", str(pdf)])
    assert result.exit_code == 1
