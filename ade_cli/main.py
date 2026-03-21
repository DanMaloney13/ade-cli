"""ADE CLI - Production CLI for LandingAI Agentic Document Extraction.

Process documents with one command. Optimized for humans and AI agents.
Every command has complete --help documentation. Use --json for scriptable output.

Quick start:
    ade config set-key <your_key>
    ade process invoice.pdf
    ade process invoice.pdf --schema ./schemas/invoice.json --json
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Annotated, Optional

import typer

from ade_cli import __version__
from ade_cli.client import (
    ADEError,
    collect_files,
    create_parse_job,
    extract_data,
    get_client,
    get_parse_job,
    is_url,
    list_parse_jobs,
    parse_document,
    poll_job,
    split_document,
)
from ade_cli.config import (
    REGIONS,
    get_api_key,
    mask_key,
    set_api_key,
    set_region,
    show_config,
)
from ade_cli.display import (
    console,
    create_batch_progress,
    create_poll_progress,
    format_duration,
    print_batch_summary,
    print_config_table,
    print_error,
    print_failure,
    print_info,
    print_jobs_table,
    print_json_stdout,
    print_metadata,
    print_success,
    print_warning,
)
from ade_cli.output import (
    extract_output_path,
    find_existing_parse,
    load_classes,
    load_schema,
    mirror_output_path,
    parse_output_path,
    response_to_dict,
    save_json,
    save_markdown,
    should_reuse_parse,
    split_output_path,
)

# ── App setup ────────────────────────────────────────────────────────────────

app = typer.Typer(
    name="ade",
    help=(
        "ADE CLI - LandingAI Agentic Document Extraction.\n\n"
        "Process documents with one command. Parse to markdown, extract structured data,\n"
        "or split multi-document packets. Supports files, directories, and URLs.\n\n"
        "Quick start:\n\n"
        "  ade config set-key <your_api_key>\n\n"
        "  ade process invoice.pdf\n\n"
        "  ade process invoice.pdf --schema ./schemas/invoice.json --json\n\n"
        "Use --json on any command for scriptable, pipeable output.\n"
        "Use --help on any command for complete documentation."
    ),
    no_args_is_help=True,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)

# ── Shared option types ─────────────────────────────────────────────────────

RegionOption = Annotated[
    Optional[str],
    typer.Option(
        "--region",
        help="API region: 'us' (default) or 'eu'.",
        show_default=False,
    ),
]

ModelOption = Annotated[
    str,
    typer.Option(
        "--model",
        help="Parse model version.",
    ),
]

OutputOption = Annotated[
    Optional[Path],
    typer.Option(
        "--output", "-o",
        help="Output directory. Defaults to same directory as input file.",
        show_default=False,
    ),
]

JsonFlag = Annotated[
    bool,
    typer.Option(
        "--json",
        help="Print result as JSON to stdout. No files saved.",
    ),
]

AsyncFlag = Annotated[
    bool,
    typer.Option(
        "--async/--no-async",
        help="Use async jobs API (for large docs >50 pages or >100MB).",
    ),
]

QuietFlag = Annotated[
    bool,
    typer.Option(
        "--quiet", "-q",
        help="Suppress all output except final result or errors.",
    ),
]

VerboseFlag = Annotated[
    bool,
    typer.Option(
        "--verbose", "-v",
        help="Show full API response metadata.",
    ),
]

MetadataFlag = Annotated[
    bool,
    typer.Option(
        "--metadata",
        help="Include metadata (credits, job ID, duration) in output.",
    ),
]


# ── Helpers ──────────────────────────────────────────────────────────────────


def _fetch_output_url(url: str) -> dict:
    """Download parsed result from an async job's output_url (S3)."""
    import httpx
    resp = httpx.get(url, follow_redirects=True, timeout=60.0)
    resp.raise_for_status()
    return resp.json()


def _get_markdown(response) -> str:
    """Extract markdown string from a parse response."""
    md = getattr(response, "markdown", None)
    if md is None and hasattr(response, "data"):
        data = getattr(response, "data", None)
        if data is not None:
            md = getattr(data, "markdown", None)
            if md is None and isinstance(data, dict):
                md = data.get("markdown")
    # If still no markdown, try fetching from output_url (async jobs)
    if not md:
        output_url = getattr(response, "output_url", None)
        if output_url:
            try:
                result = _fetch_output_url(output_url)
                md = result.get("markdown", "")
                # Stash fetched data back for metadata/chunks access
                response._fetched_data = result
            except Exception:
                pass
    return md or ""


def _get_chunks(response) -> list:
    """Extract chunks from a parse response."""
    chunks = getattr(response, "chunks", None)
    if chunks is None and hasattr(response, "data") and response.data is not None:
        chunks = getattr(response.data, "chunks", None)
    if chunks is None:
        fetched = getattr(response, "_fetched_data", None)
        if fetched and isinstance(fetched, dict):
            chunks = fetched.get("chunks")
    return chunks or []


def _get_metadata_dict(response) -> dict:
    """Extract metadata from a parse response."""
    meta = getattr(response, "metadata", None)
    if meta is None and hasattr(response, "data") and response.data is not None:
        meta = getattr(response.data, "metadata", None)
    if meta is None:
        fetched = getattr(response, "_fetched_data", None)
        if fetched and isinstance(fetched, dict):
            meta = fetched.get("metadata")
    if meta is None:
        return {}
    if hasattr(meta, "to_dict"):
        return meta.to_dict()
    if hasattr(meta, "model_dump"):
        return meta.model_dump()
    if isinstance(meta, dict):
        return meta
    return {}


def _build_details(response, duration: float) -> str:
    """Build details string for success output."""
    meta = _get_metadata_dict(response)
    chunks = _get_chunks(response)
    parts = []
    page_count = meta.get("page_count")
    if page_count:
        parts.append(f"{page_count} pages")
    if chunks:
        parts.append(f"{len(chunks)} chunks")
    parts.append(format_duration(duration))
    return ", ".join(parts)


def _process_single_parse(
    client,
    input_path: Path | None,
    input_url: str | None,
    model: str,
    output_dir: Path | None,
    use_async: bool,
    as_json: bool,
    quiet: bool,
    verbose: bool,
    metadata_flag: bool,
) -> tuple[str, dict | None]:
    """Parse a single document. Returns (markdown, metadata_dict | None)."""
    start = time.time()
    input_name = str(input_path.name) if input_path else input_url or "document"

    if use_async and input_path:
        if not quiet:
            print_info(f"Creating async job for {input_name}...")
        job = create_parse_job(client, input_path=input_path, model=model)
        job_id = getattr(job, "job_id", None) or getattr(job, "id", None)

        with create_poll_progress() as progress:
            task = progress.add_task(f"Parsing {input_name}...", total=100)

            def _cb(status, prog):
                if prog is not None:
                    progress.update(task, completed=prog)

            response = poll_job(client, job_id, callback=_cb if not quiet else None)
    else:
        response = parse_document(client, input_path=input_path, input_url=input_url, model=model)

    duration = time.time() - start
    markdown = _get_markdown(response)

    if as_json:
        result = response_to_dict(response)
        if not metadata_flag and not verbose:
            result.pop("metadata", None)
        print_json_stdout(result)
        return markdown, _get_metadata_dict(response)

    if input_path:
        out_path = parse_output_path(input_path, output_dir)
        save_markdown(markdown, out_path)
        if not quiet:
            print_success(input_name, out_path.name, _build_details(response, duration))
    else:
        out_path = parse_output_path(Path("document.pdf"), output_dir or Path.cwd())
        save_markdown(markdown, out_path)
        if not quiet:
            print_success(input_name, out_path.name, _build_details(response, duration))

    if verbose or metadata_flag:
        print_metadata(_get_metadata_dict(response))

    return markdown, _get_metadata_dict(response)


def _process_single_extract(
    client,
    input_path: Path | None,
    input_url: str | None,
    schema: dict,
    model: str,
    output_dir: Path | None,
    use_async: bool,
    as_json: bool,
    quiet: bool,
    verbose: bool,
    metadata_flag: bool,
) -> dict:
    """Parse + extract a single document. Returns extracted data."""
    input_name = str(input_path.name) if input_path else input_url or "document"
    is_parse_file = input_path and input_path.suffix == ".md" and input_path.stem.endswith(".parse")
    start = time.time()

    # Get markdown
    if is_parse_file:
        markdown = input_path.read_text(encoding="utf-8")
    elif input_path:
        existing = find_existing_parse(input_path)
        if existing and should_reuse_parse(existing, quiet):
            if not quiet:
                print_info(f"Reusing existing parse: {existing.name}")
            markdown = existing.read_text(encoding="utf-8")
        else:
            md, _ = _process_single_parse(
                client, input_path, None, model, output_dir,
                use_async, False, quiet, False, False,
            )
            markdown = md
    else:
        md, _ = _process_single_parse(
            client, None, input_url, model, output_dir,
            use_async, False, quiet, False, False,
        )
        markdown = md

    # Extract
    result = extract_data(client, schema, markdown)
    duration = time.time() - start

    extracted = response_to_dict(result)

    if as_json:
        print_json_stdout(extracted)
        return extracted

    if input_path:
        out_path = extract_output_path(input_path, output_dir)
        save_json(extracted, out_path)
        if not quiet:
            print_success(input_name, out_path.name, format_duration(duration))
    else:
        out_path = extract_output_path(Path("document.pdf"), output_dir or Path.cwd())
        save_json(extracted, out_path)
        if not quiet:
            print_success(input_name, out_path.name, format_duration(duration))

    if verbose or metadata_flag:
        meta = _get_metadata_dict(result)
        if meta:
            print_metadata(meta)

    return extracted


# ── Commands ─────────────────────────────────────────────────────────────────


@app.command()
def process(
    input: Annotated[
        str,
        typer.Argument(
            help=(
                "File path, directory, or URL to process. "
                "Supported formats: PDF, PNG, JPG, DOC(X), PPT(X), XLS(X). "
                "If a directory, recursively processes all supported files."
            ),
        ),
    ],
    schema: Annotated[
        Optional[str],
        typer.Option(
            "--schema", "-s",
            help=(
                "JSON schema for extraction. Accepts: file path to .json, "
                "inline JSON string, or '-' for stdin. "
                "If omitted, outputs markdown only (parse result). "
                "Supports heredoc: --schema \"$(cat << 'EOF'\\n{...}\\nEOF)\""
            ),
            show_default=False,
        ),
    ] = None,
    model: ModelOption = "dpt-2-latest",
    output: OutputOption = None,
    use_async: AsyncFlag = False,
    as_json: JsonFlag = False,
    quiet: QuietFlag = False,
    verbose: VerboseFlag = False,
    metadata: MetadataFlag = False,
    region: RegionOption = None,
) -> None:
    """One-shot document processing: parse + optional extraction in a single command.

    This is the "just solve this document for me" command. Give it a file, get a result.
    With --schema, it parses then extracts structured data. Without --schema, it parses to markdown.

    \b
    Output behavior:
      With --schema:    saves <filename>.extract.json
      Without --schema: saves <filename>.parse.md
      With --json:      prints to stdout only, saves nothing

    \b
    Examples:
      ade process invoice.pdf
      ade process invoice.pdf --schema ./schemas/invoice.json
      ade process ./inbox/
      ade process report.pdf --json | jq '.markdown'
      ade process invoice.pdf -s '{"type":"object","properties":{"total":{"type":"number"}}}' --json
    """
    client = get_client(region)

    # URL input
    if is_url(input):
        if schema:
            schema_data = load_schema(schema)
            _process_single_extract(
                client, None, input, schema_data, model, output,
                use_async, as_json, quiet, verbose, metadata,
            )
        else:
            _process_single_parse(
                client, None, input, model, output,
                use_async, as_json, quiet, verbose, metadata,
            )
        return

    input_path = Path(input)

    # Single file
    if input_path.is_file():
        if schema:
            schema_data = load_schema(schema)
            _process_single_extract(
                client, input_path, None, schema_data, model, output,
                use_async, as_json, quiet, verbose, metadata,
            )
        else:
            _process_single_parse(
                client, input_path, None, model, output,
                use_async, as_json, quiet, verbose, metadata,
            )
        return

    # Directory batch
    if input_path.is_dir():
        files = collect_files(input_path)
        if not files:
            print_error(f"No supported files found in {input_path}")
            raise typer.Exit(1)

        schema_data = load_schema(schema) if schema else None
        succeeded, failed_count = 0, 0
        results = []
        start = time.time()

        with create_batch_progress() as progress:
            task = progress.add_task(
                f"Processing {len(files)} files", total=len(files)
            )

            for f in files:
                try:
                    if schema_data:
                        out_dir = output or f.parent
                        if output:
                            out_path = mirror_output_path(
                                f, input_path, output, ".extract.json"
                            )
                            out_dir = out_path.parent
                        r = _process_single_extract(
                            client, f, None, schema_data, model, out_dir,
                            use_async, as_json, True, False, False,
                        )
                        results.append({"file": str(f), "result": r})
                    else:
                        out_dir = output or f.parent
                        if output:
                            out_path = mirror_output_path(
                                f, input_path, output, ".parse.md"
                            )
                            out_dir = out_path.parent
                        _process_single_parse(
                            client, f, None, model, out_dir,
                            use_async, as_json, True, False, False,
                        )
                    succeeded += 1
                    if not quiet and not as_json:
                        suffix = ".extract.json" if schema_data else ".parse.md"
                        if output:
                            out_p = mirror_output_path(f, input_path, output, suffix)
                        else:
                            out_p = (f.parent / f"{f.stem}{suffix}")
                        print_success(f.name, out_p.name)
                except (ADEError, Exception) as e:
                    failed_count += 1
                    if not quiet:
                        print_failure(f.name, str(e))

                progress.update(task, advance=1)

        if not quiet and not as_json:
            print_batch_summary(len(files), succeeded, failed_count, time.time() - start)

        if failed_count > 0:
            raise typer.Exit(2 if succeeded > 0 else 1)
        return

    print_error(f"Input not found: {input}")
    raise typer.Exit(1)


@app.command()
def parse(
    input: Annotated[
        str,
        typer.Argument(
            help=(
                "File path, directory, or URL to document(s). "
                "Supported formats: PDF, PNG, JPG, DOC(X), PPT(X), XLS(X)."
            ),
        ),
    ],
    model: ModelOption = "dpt-2-latest",
    split: Annotated[
        Optional[str],
        typer.Option(
            "--split",
            help="Split strategy: 'page' splits output by page.",
            show_default=False,
        ),
    ] = None,
    password: Annotated[
        Optional[str],
        typer.Option(
            "--password",
            help="Password for encrypted PDFs.",
            show_default=False,
        ),
    ] = None,
    output: OutputOption = None,
    use_async: AsyncFlag = False,
    as_json: JsonFlag = False,
    quiet: QuietFlag = False,
    verbose: VerboseFlag = False,
    metadata: MetadataFlag = False,
    region: RegionOption = None,
) -> None:
    """Parse a document to structured markdown.

    Converts documents into clean markdown with optional page splitting.
    Use --async for documents over 50 pages or 100MB.

    \b
    Output: Saves <filename>.parse.md in the output directory.
    With --json: prints raw JSON to stdout, saves nothing.

    \b
    Examples:
      ade parse invoice.pdf
      ade parse ./contracts/ --output ./parsed/
      ade parse https://example.com/report.pdf
      ade parse large_doc.pdf --async
      ade parse encrypted.pdf --password mysecret
    """
    client = get_client(region)

    if is_url(input):
        _process_single_parse(
            client, None, input, model, output,
            use_async, as_json, quiet, verbose, metadata,
        )
        return

    input_path = Path(input)

    if input_path.is_file():
        _process_single_parse(
            client, input_path, None, model, output,
            use_async, as_json, quiet, verbose, metadata,
        )
        return

    if input_path.is_dir():
        files = collect_files(input_path)
        if not files:
            print_error(f"No supported files found in {input_path}")
            raise typer.Exit(1)

        succeeded, failed_count = 0, 0
        start = time.time()

        with create_batch_progress() as progress:
            task = progress.add_task(
                f"Processing {len(files)} files", total=len(files)
            )
            for f in files:
                try:
                    out_dir = output or f.parent
                    if output:
                        out_path = mirror_output_path(f, input_path, output, ".parse.md")
                        out_dir = out_path.parent
                    _process_single_parse(
                        client, f, None, model, out_dir,
                        use_async, as_json, True, False, False,
                    )
                    succeeded += 1
                    if not quiet and not as_json:
                        suffix = ".parse.md"
                        if output:
                            out_p = mirror_output_path(f, input_path, output, suffix)
                        else:
                            out_p = f.parent / f"{f.stem}{suffix}"
                        print_success(f.name, out_p.name)
                except (ADEError, Exception) as e:
                    failed_count += 1
                    if not quiet:
                        print_failure(f.name, str(e))
                progress.update(task, advance=1)

        if not quiet and not as_json:
            print_batch_summary(len(files), succeeded, failed_count, time.time() - start)
        if failed_count > 0:
            raise typer.Exit(2 if succeeded > 0 else 1)
        return

    print_error(f"Input not found: {input}")
    raise typer.Exit(1)


@app.command()
def extract(
    input: Annotated[
        str,
        typer.Argument(
            help=(
                "File path, directory, URL, or pre-parsed .parse.md file. "
                "If a .parse.md file is given, parsing is skipped automatically."
            ),
        ),
    ],
    schema: Annotated[
        str,
        typer.Option(
            "--schema", "-s",
            help=(
                "JSON schema for extraction [required]. Accepts: file path to .json, "
                "inline JSON string, or '-' for stdin. "
                "Supports heredoc: --schema \"$(cat << 'EOF'\\n{...}\\nEOF)\""
            ),
        ),
    ],
    model: ModelOption = "dpt-2-latest",
    extract_model: Annotated[
        str,
        typer.Option(
            "--extract-model",
            help="Extraction model version.",
        ),
    ] = "extract-latest",
    output: OutputOption = None,
    use_async: AsyncFlag = False,
    as_json: JsonFlag = False,
    no_parse: Annotated[
        bool,
        typer.Option(
            "--no-parse",
            help="Skip parse step; treat input as existing markdown.",
        ),
    ] = False,
    quiet: QuietFlag = False,
    verbose: VerboseFlag = False,
    metadata: MetadataFlag = False,
    region: RegionOption = None,
) -> None:
    """Parse a document and extract structured data using a JSON schema.

    Automatically detects and reuses existing .parse.md files to avoid
    duplicate API calls. In quiet mode or pipelines, auto-reuses without prompting.

    \b
    Schema can be provided as:
      - Path to a .json file: --schema ./schemas/invoice.json
      - Inline JSON: --schema '{"type":"object","properties":{...}}'
      - Stdin: cat schema.json | ade extract doc.pdf --schema -
      - Heredoc (AI-agent friendly):
          --schema "$(cat << 'EOF'
          {"type":"object","properties":{"total":{"type":"number"}}}
          EOF
          )"

    \b
    Output: Saves <filename>.extract.json in the output directory.
    With --json: prints extracted JSON to stdout, saves nothing.

    \b
    Examples:
      ade extract invoice.pdf --schema ./schemas/invoice.json
      ade extract invoice.parse.md --schema ./schemas/invoice.json
      ade extract ./invoices/ --schema ./schemas/invoice.json --output ./results/
      ade extract report.pdf -s '{"type":"object","properties":{"total":{"type":"number"}}}' --json
    """
    client = get_client(region)
    schema_data = load_schema(schema)

    if is_url(input):
        _process_single_extract(
            client, None, input, schema_data, model, output,
            use_async, as_json, quiet, verbose, metadata,
        )
        return

    input_path = Path(input)

    if input_path.is_file():
        _process_single_extract(
            client, input_path, None, schema_data, model, output,
            use_async, as_json, quiet, verbose, metadata,
        )
        return

    if input_path.is_dir():
        files = collect_files(input_path)
        if not files:
            print_error(f"No supported files found in {input_path}")
            raise typer.Exit(1)

        succeeded, failed_count = 0, 0
        start = time.time()

        with create_batch_progress() as progress:
            task = progress.add_task(
                f"Extracting {len(files)} files", total=len(files)
            )
            for f in files:
                try:
                    out_dir = output or f.parent
                    if output:
                        out_path = mirror_output_path(
                            f, input_path, output, ".extract.json"
                        )
                        out_dir = out_path.parent
                    _process_single_extract(
                        client, f, None, schema_data, model, out_dir,
                        use_async, as_json, True, False, False,
                    )
                    succeeded += 1
                    if not quiet and not as_json:
                        if output:
                            out_p = mirror_output_path(
                                f, input_path, output, ".extract.json"
                            )
                        else:
                            out_p = f.parent / f"{f.stem}.extract.json"
                        print_success(f.name, out_p.name)
                except (ADEError, Exception) as e:
                    failed_count += 1
                    if not quiet:
                        print_failure(f.name, str(e))
                progress.update(task, advance=1)

        if not quiet and not as_json:
            print_batch_summary(len(files), succeeded, failed_count, time.time() - start)
        if failed_count > 0:
            raise typer.Exit(2 if succeeded > 0 else 1)
        return

    print_error(f"Input not found: {input}")
    raise typer.Exit(1)


@app.command()
def split(
    input: Annotated[
        str,
        typer.Argument(
            help="File path, URL, or .parse.md file to split/classify.",
        ),
    ],
    classes: Annotated[
        str,
        typer.Option(
            "--classes", "-c",
            help=(
                "JSON classification rules [required]. Accepts file path or inline JSON. "
                'Format: [{"name":"Invoice","description":"..."},{"name":"Receipt"}]'
            ),
        ),
    ],
    model: ModelOption = "dpt-2-latest",
    split_model: Annotated[
        str,
        typer.Option(
            "--split-model",
            help="Split/classification model version.",
        ),
    ] = "split-latest",
    output: OutputOption = None,
    no_parse: Annotated[
        bool,
        typer.Option(
            "--no-parse",
            help="Skip parse step; treat input as existing markdown.",
        ),
    ] = False,
    as_json: JsonFlag = False,
    quiet: QuietFlag = False,
    verbose: VerboseFlag = False,
    region: RegionOption = None,
) -> None:
    """Parse a document and classify/split it into sub-document types.

    Useful for multi-document packets (e.g., loan applications with invoices,
    bank statements, and contracts mixed together).

    \b
    Classes format (JSON array):
      [
        {"name": "Invoice", "description": "Billing document", "identifier": "Invoice Number"},
        {"name": "Bank Statement", "description": "Account activity summary"}
      ]

    \b
    Output: Saves <filename>.split.json in the output directory.
    With --json: prints split result to stdout, saves nothing.

    \b
    Examples:
      ade split packet.pdf --classes '[{"name":"Invoice"},{"name":"Receipt"}]'
      ade split packet.pdf --classes ./classes/loan_docs.json
      ade split packet.parse.md --classes ./classes/loan_docs.json
    """
    client = get_client(region)
    classes_data = load_classes(classes)

    input_name = input
    is_parse_file = False
    input_path = None
    input_url = None

    if is_url(input):
        input_url = input
    else:
        input_path = Path(input)
        is_parse_file = (
            input_path.suffix == ".md" and input_path.stem.endswith(".parse")
        )

    start = time.time()

    # Get markdown
    if is_parse_file:
        markdown = input_path.read_text(encoding="utf-8")
    elif no_parse and input_path:
        markdown = input_path.read_text(encoding="utf-8")
    else:
        if input_path:
            existing = find_existing_parse(input_path)
            if existing and should_reuse_parse(existing, quiet):
                if not quiet:
                    print_info(f"Reusing existing parse: {existing.name}")
                markdown = existing.read_text(encoding="utf-8")
            else:
                response = parse_document(
                    client,
                    input_path=input_path,
                    input_url=input_url,
                    model=model,
                )
                markdown = _get_markdown(response)
        else:
            response = parse_document(
                client, input_url=input_url, model=model,
            )
            markdown = _get_markdown(response)

    # Split
    result = split_document(client, classes_data, markdown, model=split_model)
    duration = time.time() - start
    result_dict = response_to_dict(result)

    if as_json:
        print_json_stdout(result_dict)
        return

    if input_path:
        out_path = split_output_path(input_path, output)
    else:
        out_path = split_output_path(Path("document.pdf"), output or Path.cwd())

    save_json(result_dict, out_path)
    if not quiet:
        print_success(
            input_path.name if input_path else input,
            out_path.name,
            format_duration(duration),
        )

    if verbose:
        meta = _get_metadata_dict(result)
        if meta:
            print_metadata(meta)


# ── Jobs subcommand ──────────────────────────────────────────────────────────

jobs_app = typer.Typer(
    name="jobs",
    help="Manage async parse jobs. Use for documents >50 pages or >100MB.",
    no_args_is_help=True,
)
app.add_typer(jobs_app, name="jobs")


@jobs_app.command("list")
def jobs_list(
    status: Annotated[
        Optional[str],
        typer.Option(
            help="Filter by status: processing, completed, failed.",
            show_default=False,
        ),
    ] = None,
    as_json: JsonFlag = False,
    region: RegionOption = None,
) -> None:
    """List all async parse jobs with status, progress, and creation date.

    \b
    Examples:
      ade jobs list
      ade jobs list --status completed
      ade jobs list --json
    """
    client = get_client(region)
    result = list_parse_jobs(client, status=status)

    if hasattr(result, "to_dict"):
        data = result.to_dict()
    elif hasattr(result, "model_dump"):
        data = result.model_dump()
    else:
        data = result

    if as_json:
        print_json_stdout(data)
        return

    jobs = data if isinstance(data, list) else data.get("jobs", data.get("data", []))
    if not jobs:
        print_info("No jobs found.")
        return

    if isinstance(jobs[0], dict):
        print_jobs_table(jobs)
    else:
        print_json_stdout(data)


@jobs_app.command("get")
def jobs_get(
    job_id: Annotated[
        str,
        typer.Argument(help="The job ID to look up."),
    ],
    output: OutputOption = None,
    as_json: JsonFlag = False,
    region: RegionOption = None,
) -> None:
    """Get status and results of a specific async parse job.

    \b
    Examples:
      ade jobs get job_abc123
      ade jobs get job_abc123 --json
      ade jobs get job_abc123 --output ./results/
    """
    client = get_client(region)
    result = get_parse_job(client, job_id)
    data = response_to_dict(result)

    if as_json:
        print_json_stdout(data)
        return

    status = data.get("status", "unknown")
    print_info(f"Job {job_id}: [bold]{status}[/bold]")

    progress = data.get("progress")
    if progress is not None:
        print_info(f"Progress: {progress}%")

    if status == "completed" and output:
        md = data.get("markdown", data.get("data", {}).get("markdown", ""))
        if md:
            out_path = output / f"{job_id}.parse.md"
            save_markdown(md, out_path)
            print_success(job_id, out_path.name)


@jobs_app.command("wait")
def jobs_wait(
    job_id: Annotated[
        str,
        typer.Argument(help="The job ID to wait for."),
    ],
    output: OutputOption = None,
    as_json: JsonFlag = False,
    region: RegionOption = None,
) -> None:
    """Poll an async parse job until complete, then save or print results.

    \b
    Examples:
      ade jobs wait job_abc123 --output ./results/
      ade jobs wait job_abc123 --json
    """
    client = get_client(region)

    with create_poll_progress() as progress:
        task = progress.add_task(f"Waiting for {job_id}...", total=100)

        def _cb(status, prog):
            if prog is not None:
                progress.update(task, completed=prog)
            progress.update(task, description=f"Job {job_id}: {status}")

        result = poll_job(client, job_id, callback=_cb)

    data = response_to_dict(result)

    if as_json:
        print_json_stdout(data)
        return

    print_info(f"[green]Job {job_id} completed.[/green]")

    if output:
        md = data.get("markdown", data.get("data", {}).get("markdown", ""))
        if md:
            out_path = output / f"{job_id}.parse.md"
            save_markdown(md, out_path)
            print_success(job_id, out_path.name)


# ── Config subcommand ────────────────────────────────────────────────────────

config_app = typer.Typer(
    name="config",
    help="Manage ADE CLI configuration: API key, region, and settings.",
    no_args_is_help=True,
)
app.add_typer(config_app, name="config")


@config_app.command("set-key")
def config_set_key(
    api_key: Annotated[
        str,
        typer.Argument(help="Your LandingAI API key (VISION_AGENT_API_KEY)."),
    ],
) -> None:
    """Save your API key to ~/.config/ade/config.json.

    Get your key at: https://va.landing.ai/settings/api-key

    \b
    Examples:
      ade config set-key land_sk_xxxxxxxxxxxx
    """
    set_api_key(api_key)
    print_info(f"[green]API key saved[/green] ({mask_key(api_key)})")


@config_app.command("set-region")
def config_set_region(
    region: Annotated[
        str,
        typer.Argument(help="Region: 'us' or 'eu'."),
    ],
) -> None:
    """Set the default API region.

    \b
    Regions:
      us  -  US endpoint (default): api.va.landing.ai
      eu  -  EU endpoint: api.va.eu-west-1.landing.ai

    \b
    Examples:
      ade config set-region eu
      ade config set-region us
    """
    if region not in REGIONS:
        print_error(f"Invalid region '{region}'. Must be: {', '.join(REGIONS.keys())}")
        raise typer.Exit(1)
    set_region(region)
    print_info(f"[green]Region set to[/green] {region}")


@config_app.command("show")
def config_show() -> None:
    """Display current configuration with masked API key.

    \b
    Examples:
      ade config show
    """
    config = show_config()
    print_config_table(config)


# ── Version callback ─────────────────────────────────────────────────────────


def _version_callback(value: bool) -> None:
    if value:
        print(f"ade-cli {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        Optional[bool],
        typer.Option(
            "--version", "-V",
            help="Show version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = None,
) -> None:
    """ADE CLI - LandingAI Agentic Document Extraction."""
    pass


if __name__ == "__main__":
    app()
