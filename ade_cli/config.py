"""Configuration management for ADE CLI.

Handles API key storage, region settings, and config file I/O.
Config lives at ~/.config/ade/config.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

CONFIG_DIR = Path.home() / ".config" / "ade"
CONFIG_FILE = CONFIG_DIR / "config.json"

ENV_KEY = "VISION_AGENT_API_KEY"

REGIONS = {
    "us": "production",
    "eu": "eu",
}


def _read_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _write_config(data: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(data, indent=2) + "\n")


def get_api_key() -> Optional[str]:
    """Get API key from env var or config file."""
    key = os.environ.get(ENV_KEY)
    if key:
        return key
    return _read_config().get("api_key")


def set_api_key(key: str) -> None:
    """Save API key to config file."""
    config = _read_config()
    config["api_key"] = key
    _write_config(config)


def get_region() -> str:
    """Get region from config file, default 'us'."""
    return _read_config().get("region", "us")


def set_region(region: str) -> None:
    """Save region to config file."""
    config = _read_config()
    config["region"] = region
    _write_config(config)


def get_environment(region: Optional[str] = None) -> str:
    """Convert region name to SDK environment string."""
    r = region or get_region()
    return REGIONS.get(r, "production")


def mask_key(key: str) -> str:
    """Mask API key for display: ****xxxx."""
    if len(key) <= 4:
        return "****"
    return "****" + key[-4:]


def show_config() -> dict:
    """Return config for display."""
    config = _read_config()
    api_key = get_api_key()
    return {
        "api_key": mask_key(api_key) if api_key else "(not set)",
        "api_key_source": "env" if os.environ.get(ENV_KEY) else "config file",
        "region": config.get("region", "us"),
        "config_file": str(CONFIG_FILE),
    }
