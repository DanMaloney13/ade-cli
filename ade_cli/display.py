"""Rich console helpers for terminal output: progress bars, status, tables."""

from __future__ import annotations

import sys
import time
from typing import Any

from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table

# stderr console so --json piping to stdout is never polluted
console = Console(stderr=True)


def print_success(input_name: str, output_name: str, details: str = "") -> None:
    """Print success line: OK invoice.pdf -> invoice.parse.md (details)."""
    detail_str = f"  ({details})" if details else ""
    console.print(
        f"[green]OK[/green]  {input_name}  ->  {output_name}{detail_str}"
    )


def print_failure(input_name: str, reason: str) -> None:
    """Print failure line: FAIL invoice.pdf -> FAILED: reason."""
    console.print(
        f"[red]FAIL[/red]  {input_name}  ->  FAILED: {reason}"
    )


def print_error(message: str) -> None:
    """Print error message to stderr."""
    console.print(f"[red]Error:[/red] {message}")


def print_warning(message: str) -> None:
    """Print warning to stderr."""
    console.print(f"[yellow]Warning:[/yellow] {message}")


def print_info(message: str) -> None:
    """Print info to stderr."""
    console.print(message)


def print_json_stdout(data: Any) -> None:
    """Print JSON to stdout (not stderr) for piping."""
    import json
    print(json.dumps(data, indent=2, ensure_ascii=False))


def print_metadata(metadata: dict) -> None:
    """Print metadata table to stderr."""
    table = Table(show_header=False, box=None)
    table.add_column("Key", style="dim")
    table.add_column("Value")
    for k, v in metadata.items():
        table.add_row(str(k), str(v))
    console.print(table)


def create_batch_progress() -> Progress:
    """Create a rich progress bar for batch processing."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    )


def create_poll_progress() -> Progress:
    """Create a rich progress bar for async job polling."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        TaskProgressColumn(),
        console=console,
    )


def format_duration(seconds: float) -> str:
    """Format seconds as human-readable duration."""
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes = int(seconds // 60)
    secs = seconds % 60
    return f"{minutes}m{secs:.0f}s"


def print_batch_summary(
    total: int, succeeded: int, failed: int, duration: float
) -> None:
    """Print batch processing summary."""
    console.print()
    if failed == 0:
        console.print(
            f"[green]Done:[/green] {succeeded}/{total} files processed "
            f"in {format_duration(duration)}"
        )
    else:
        console.print(
            f"[yellow]Done:[/yellow] {succeeded}/{total} succeeded, "
            f"[red]{failed} failed[/red] in {format_duration(duration)}"
        )


def print_config_table(config: dict) -> None:
    """Print config as a table."""
    table = Table(show_header=False, box=None)
    table.add_column("Setting", style="bold")
    table.add_column("Value")
    for k, v in config.items():
        table.add_row(k, str(v))
    console.print(table)


def print_jobs_table(jobs: list[dict]) -> None:
    """Print jobs list as a rich table."""
    table = Table()
    table.add_column("Job ID", style="cyan")
    table.add_column("Status")
    table.add_column("Progress")
    table.add_column("Created")

    for job in jobs:
        status = job.get("status", "unknown")
        style = {
            "completed": "green",
            "processing": "yellow",
            "failed": "red",
        }.get(status, "dim")

        progress = job.get("progress")
        progress_str = f"{progress}%" if progress is not None else "-"

        table.add_row(
            job.get("job_id", "?"),
            f"[{style}]{status}[/{style}]",
            progress_str,
            job.get("created_at", "-"),
        )

    console.print(table)
