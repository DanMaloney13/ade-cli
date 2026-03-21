"""File output helpers: naming conventions, saving, and parse cache detection."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def parse_output_path(input_path: Path, output_dir: Path | None = None) -> Path:
    """Generate .parse.md output path for an input file."""
    stem = input_path.stem
    parent = output_dir or input_path.parent
    return parent / f"{stem}.parse.md"


def extract_output_path(input_path: Path, output_dir: Path | None = None) -> Path:
    """Generate .extract.json output path for an input file."""
    stem = input_path.stem
    if input_path.suffix == ".md" and input_path.stem.endswith(".parse"):
        stem = input_path.stem.removesuffix(".parse")
    parent = output_dir or input_path.parent
    return parent / f"{stem}.extract.json"


def split_output_path(input_path: Path, output_dir: Path | None = None) -> Path:
    """Generate .split.json output path for an input file."""
    stem = input_path.stem
    if input_path.suffix == ".md" and input_path.stem.endswith(".parse"):
        stem = input_path.stem.removesuffix(".parse")
    parent = output_dir or input_path.parent
    return parent / f"{stem}.split.json"


def mirror_output_path(
    input_file: Path, input_dir: Path, output_dir: Path, suffix: str
) -> Path:
    """Mirror directory structure for batch output.

    Input:  ./inbox/client_a/invoice.pdf
    Output: ./results/client_a/invoice.extract.json
    """
    relative = input_file.relative_to(input_dir)
    stem = relative.stem
    out = output_dir / relative.parent / f"{stem}{suffix}"
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def save_markdown(content: str, output_path: Path) -> Path:
    """Save markdown parse result to file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return output_path


def save_json(data: Any, output_path: Path) -> Path:
    """Save JSON result to file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        output_path.write_text(data, encoding="utf-8")
    else:
        output_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return output_path


def find_existing_parse(input_path: Path) -> Path | None:
    """Check if a .parse.md file exists alongside the input file."""
    candidate = parse_output_path(input_path)
    if candidate.exists():
        return candidate
    return None


def should_reuse_parse(existing_parse: Path, quiet: bool = False) -> bool:
    """Prompt user about reusing existing parse, or auto-reuse in quiet/pipe mode."""
    if quiet or not sys.stdin.isatty():
        return True

    response = input(
        f"Found existing parse: {existing_parse.name} -- reuse it? [Y/n] "
    ).strip().lower()
    return response in ("", "y", "yes")


def load_schema(schema_input: str) -> dict:
    """Load a JSON schema from file path, stdin ('-'), or inline JSON string.

    Raises ValueError with a clear message on parse failure.
    """
    if schema_input == "-":
        raw = sys.stdin.read()
    elif not schema_input.lstrip().startswith("{") and not schema_input.lstrip().startswith("["):
        path = Path(schema_input)
        if not path.exists():
            raise ValueError(f"Schema file not found: {schema_input}")
        raw = path.read_text(encoding="utf-8")
    else:
        raw = schema_input

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Invalid JSON schema at position {e.pos}: {e.msg}\n"
            f"  Line {e.lineno}, column {e.colno}"
        ) from None


def load_classes(classes_input: str) -> list[dict]:
    """Load split classes from file path or inline JSON."""
    data = load_schema(classes_input)
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return data
    raise ValueError("Classes must be a JSON array of objects")


def response_to_dict(response: Any) -> dict:
    """Convert an SDK response to a plain dict, handling various response types."""
    # For async jobs, prefer fetched S3 data if available
    fetched = getattr(response, "_fetched_data", None)
    if fetched and isinstance(fetched, dict):
        return fetched
    if hasattr(response, "to_dict"):
        return response.to_dict()
    if hasattr(response, "model_dump"):
        return response.model_dump()
    if isinstance(response, dict):
        return response
    return {"data": str(response)}
