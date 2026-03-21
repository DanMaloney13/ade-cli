"""Thin wrapper around the landingai-ade SDK.

Provides a single get_client() factory and typed helper functions
that handle file/URL dispatch, error wrapping, and retry logic.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Optional

import landingai_ade

from ade_cli.config import get_api_key, get_environment

SUPPORTED_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg",
    ".doc", ".docx", ".ppt", ".pptx",
    ".xls", ".xlsx", ".tif", ".tiff",
    ".bmp", ".webp", ".heic",
}


class ADEError(Exception):
    """Wrapper for ADE API errors with clean messages."""

    def __init__(self, message: str, status_code: int | None = None):
        self.status_code = status_code
        super().__init__(message)


def get_client(region: Optional[str] = None) -> landingai_ade.LandingAIADE:
    """Create and return an authenticated SDK client."""
    api_key = get_api_key()
    if not api_key:
        from rich.console import Console
        console = Console(stderr=True)
        console.print(
            "[red]Error: No API key found.[/red]\n"
            "Set VISION_AGENT_API_KEY env var or run: [bold]ade config set-key <your_key>[/bold]"
        )
        sys.exit(1)

    return landingai_ade.LandingAIADE(
        apikey=api_key,
        environment=get_environment(region),
    )


def parse_document(
    client: landingai_ade.LandingAIADE,
    input_path: Path | None = None,
    input_url: str | None = None,
    model: str = "dpt-2-latest",
) -> Any:
    """Parse a single document, returning the SDK response."""
    kwargs: dict[str, Any] = {"model": model}
    if input_url:
        kwargs["document_url"] = input_url
    elif input_path:
        kwargs["document"] = input_path
    else:
        raise ADEError("No input provided")

    try:
        return client.parse(**kwargs)
    except landingai_ade.AuthenticationError:
        raise ADEError("Authentication failed. Check your API key.", 401)
    except landingai_ade.RateLimitError:
        raise ADEError("Rate limited by API. Try again shortly.", 429)
    except landingai_ade.APIStatusError as e:
        raise ADEError(f"API error: {e.message}", e.status_code)
    except landingai_ade.APIConnectionError:
        raise ADEError("Failed to connect to ADE API. Check your network.")


def extract_data(
    client: landingai_ade.LandingAIADE,
    schema: dict,
    markdown: str | Path,
) -> Any:
    """Extract structured data from markdown using a schema."""
    # SDK expects schema as a JSON string, not a dict
    schema_str = json.dumps(schema) if isinstance(schema, dict) else schema
    kwargs: dict[str, Any] = {"schema": schema_str}
    if isinstance(markdown, Path):
        kwargs["markdown"] = markdown
    else:
        kwargs["markdown"] = markdown

    try:
        return client.extract(**kwargs)
    except landingai_ade.AuthenticationError:
        raise ADEError("Authentication failed. Check your API key.", 401)
    except landingai_ade.RateLimitError:
        raise ADEError("Rate limited by API. Try again shortly.", 429)
    except landingai_ade.APIStatusError as e:
        raise ADEError(f"API error: {e.message}", e.status_code)
    except landingai_ade.APIConnectionError:
        raise ADEError("Failed to connect to ADE API. Check your network.")


def split_document(
    client: landingai_ade.LandingAIADE,
    classes: list[dict],
    markdown: str,
    model: str = "split-latest",
) -> Any:
    """Split/classify a parsed document."""
    try:
        return client.split(
            split_class=json.dumps(classes),
            markdown=markdown,
            model=model,
        )
    except landingai_ade.AuthenticationError:
        raise ADEError("Authentication failed. Check your API key.", 401)
    except landingai_ade.RateLimitError:
        raise ADEError("Rate limited by API. Try again shortly.", 429)
    except landingai_ade.APIStatusError as e:
        raise ADEError(f"API error: {e.message}", e.status_code)
    except landingai_ade.APIConnectionError:
        raise ADEError("Failed to connect to ADE API. Check your network.")


def create_parse_job(
    client: landingai_ade.LandingAIADE,
    input_path: Path | None = None,
    input_url: str | None = None,
    model: str = "dpt-2-latest",
) -> Any:
    """Create an async parse job."""
    kwargs: dict[str, Any] = {"model": model}
    if input_url:
        kwargs["document_url"] = input_url
    elif input_path:
        kwargs["document"] = input_path

    try:
        return client.parse_jobs.create(**kwargs)
    except landingai_ade.APIStatusError as e:
        raise ADEError(f"API error: {e.message}", e.status_code)
    except landingai_ade.APIConnectionError:
        raise ADEError("Failed to connect to ADE API. Check your network.")


def get_parse_job(client: landingai_ade.LandingAIADE, job_id: str) -> Any:
    """Get status of an async parse job."""
    try:
        return client.parse_jobs.get(job_id)
    except landingai_ade.APIStatusError as e:
        raise ADEError(f"API error: {e.message}", e.status_code)


def list_parse_jobs(
    client: landingai_ade.LandingAIADE,
    status: str | None = None,
    page: int = 0,
    page_size: int = 20,
) -> Any:
    """List async parse jobs."""
    kwargs: dict[str, Any] = {"page": page, "page_size": page_size}
    if status:
        kwargs["status"] = status
    try:
        return client.parse_jobs.list(**kwargs)
    except landingai_ade.APIStatusError as e:
        raise ADEError(f"API error: {e.message}", e.status_code)


def poll_job(
    client: landingai_ade.LandingAIADE,
    job_id: str,
    callback: Any = None,
    interval: float = 2.0,
    max_wait: float = 3600.0,
) -> Any:
    """Poll a parse job until complete."""
    start = time.time()
    while time.time() - start < max_wait:
        job = get_parse_job(client, job_id)
        status = getattr(job, "status", "unknown")
        progress = getattr(job, "progress", None)

        if callback:
            callback(status, progress)

        if status == "completed":
            return job
        if status in ("failed", "error"):
            raise ADEError(f"Job {job_id} failed: {status}")

        time.sleep(interval)

    raise ADEError(f"Job {job_id} timed out after {max_wait}s")


def is_url(s: str) -> bool:
    """Check if a string looks like a URL."""
    return s.startswith(("http://", "https://", "ftp://"))


def collect_files(directory: Path) -> list[Path]:
    """Recursively collect supported document files from a directory."""
    files = []
    for f in sorted(directory.rglob("*")):
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append(f)
    return files
