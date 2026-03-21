"""Tests for ade_cli.client module."""

from __future__ import annotations

from pathlib import Path

import pytest

from ade_cli.client import collect_files, is_url


def test_is_url_http():
    assert is_url("http://example.com/doc.pdf") is True


def test_is_url_https():
    assert is_url("https://example.com/doc.pdf") is True


def test_is_url_ftp():
    assert is_url("ftp://files.example.com/doc.pdf") is True


def test_is_url_file_path():
    assert is_url("/path/to/file.pdf") is False


def test_is_url_relative():
    assert is_url("./docs/file.pdf") is False


def test_collect_files_finds_supported(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    (tmp_path / "b.png").write_bytes(b"png")
    (tmp_path / "c.docx").write_bytes(b"docx")
    (tmp_path / "d.txt").write_text("text")
    (tmp_path / "e.csv").write_text("csv")

    files = collect_files(tmp_path)
    names = {f.name for f in files}
    assert names == {"a.pdf", "b.png", "c.docx"}


def test_collect_files_recursive(tmp_path):
    sub = tmp_path / "subdir"
    sub.mkdir()
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    (sub / "b.pdf").write_bytes(b"pdf")

    files = collect_files(tmp_path)
    assert len(files) == 2


def test_collect_files_empty(tmp_path):
    (tmp_path / "readme.txt").write_text("no docs")
    files = collect_files(tmp_path)
    assert files == []
