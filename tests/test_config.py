"""Tests for ade_cli.config module."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from ade_cli.config import (
    CONFIG_FILE,
    get_api_key,
    get_environment,
    mask_key,
    set_api_key,
    set_region,
    show_config,
)


def test_mask_key_normal():
    assert mask_key("land_sk_abc123xyz") == "****3xyz"


def test_mask_key_short():
    assert mask_key("abc") == "****"


def test_mask_key_exact_four():
    assert mask_key("abcd") == "****"


def test_get_api_key_from_env():
    with patch.dict(os.environ, {"VISION_AGENT_API_KEY": "env_key_123"}):
        assert get_api_key() == "env_key_123"


def test_get_api_key_from_config(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps({"api_key": "config_key_456"}))
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("VISION_AGENT_API_KEY", None)
        assert get_api_key() == "config_key_456"


def test_set_api_key(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("ade_cli.config.CONFIG_DIR", tmp_path)
    set_api_key("new_key_789")
    data = json.loads(config_file.read_text())
    assert data["api_key"] == "new_key_789"


def test_set_region(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("ade_cli.config.CONFIG_DIR", tmp_path)
    set_region("eu")
    data = json.loads(config_file.read_text())
    assert data["region"] == "eu"


def test_get_environment_us():
    assert get_environment("us") == "production"


def test_get_environment_eu():
    assert get_environment("eu") == "eu"


def test_get_environment_default():
    assert get_environment("unknown") == "production"


def test_show_config(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps({"api_key": "test_key", "region": "eu"}))
    monkeypatch.setattr("ade_cli.config.CONFIG_FILE", config_file)
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("VISION_AGENT_API_KEY", None)
        result = show_config()
        assert result["region"] == "eu"
        assert "test" not in result["api_key"]  # should be masked
        assert result["api_key_source"] == "config file"
