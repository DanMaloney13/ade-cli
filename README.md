# ADE CLI

Production CLI for [LandingAI Agentic Document Extraction](https://landing.ai). Parse documents to markdown, extract structured data with JSON schemas, and split multi-document packets. Optimized for both humans and AI agents.

## Installation

```bash
pip install ade-cli
```

Or install from source:

```bash
git clone https://github.com/your-org/ade-cli.git
cd ade-cli
pip install -e .
```

## Quick Start

```bash
# 1. Set your API key
ade config set-key land_sk_xxxxxxxxxxxx

# 2. Parse a document to markdown
ade process invoice.pdf

# 3. Extract structured data with a schema
ade process invoice.pdf --schema ./ade_cli/schemas/invoice.json --json
```

Get your API key at: https://va.landing.ai/settings/api-key

## Commands

### `ade process` — One-Shot Processing

The "just solve this document" command. Parses and optionally extracts in one call.

```bash
# Parse to markdown
ade process invoice.pdf

# Parse + extract with schema
ade process invoice.pdf --schema ./schemas/invoice.json

# Batch process a folder
ade process ./inbox/

# JSON output for piping
ade process report.pdf --json | jq '.markdown'

# Extract with inline schema
ade process invoice.pdf -s '{"type":"object","properties":{"total":{"type":"number","description":"Invoice total"}}}' --json
```

| Option | Description |
|--------|-------------|
| `--schema, -s` | JSON schema file, inline JSON, or `-` for stdin |
| `--model` | Parse model (default: `dpt-2-latest`) |
| `--output, -o` | Output directory |
| `--async` | Use async jobs API for large docs |
| `--json` | Print to stdout as JSON, save nothing |
| `--metadata` | Show metadata (credits, duration) |
| `--quiet, -q` | Suppress all output except result |
| `--verbose, -v` | Show full API metadata |
| `--region` | API region: `us` or `eu` |

### `ade parse` — Parse to Markdown

```bash
ade parse invoice.pdf
ade parse ./contracts/ --output ./parsed/
ade parse https://example.com/report.pdf
ade parse large_doc.pdf --async
```

Output: `<filename>.parse.md`

### `ade extract` — Schema-Based Extraction

```bash
ade extract invoice.pdf --schema ./schemas/invoice.json
ade extract invoice.parse.md --schema ./schemas/invoice.json   # reuses existing parse
ade extract ./invoices/ --schema ./schemas/invoice.json --output ./results/

# Heredoc schema (AI-agent friendly)
ade extract invoice.pdf --schema "$(cat << 'EOF'
{
  "type": "object",
  "properties": {
    "vendor_name": {"type": "string", "description": "Vendor name"},
    "total": {"type": "number", "description": "Invoice total"}
  }
}
EOF
)"

# Pipe schema via stdin
cat schema.json | ade extract invoice.pdf --schema -
```

Output: `<filename>.extract.json`

### `ade split` — Document Classification

```bash
ade split packet.pdf --classes '[{"name":"Invoice"},{"name":"Receipt"}]'
ade split packet.pdf --classes ./classes/loan_docs.json
```

Output: `<filename>.split.json`

### `ade jobs` — Async Job Management

```bash
ade jobs list
ade jobs list --status completed
ade jobs get job_abc123
ade jobs wait job_abc123 --output ./results/
```

### `ade config` — Configuration

```bash
ade config set-key land_sk_xxxxxxxxxxxx
ade config set-region eu
ade config show
```

## Authentication

API key is read from (in order):

1. `VISION_AGENT_API_KEY` environment variable
2. `~/.config/ade/config.json` config file

```bash
# Option A: env var
export VISION_AGENT_API_KEY=land_sk_xxxxxxxxxxxx

# Option B: config file
ade config set-key land_sk_xxxxxxxxxxxx
```

## Bundled Schemas

Ready-to-use schemas in `ade_cli/schemas/`:

- `invoice.json` — Vendor, line items, totals, payment terms
- `receipt.json` — Store, items, totals, payment method
- `pay_stub.json` — Employee, earnings, deductions, net pay
- `contract.json` — Parties, dates, value, obligations, termination

```bash
ade process document.pdf --schema ade_cli/schemas/invoice.json
```

## Output Conventions

| Input | Parse Output | Extract Output | Split Output |
|-------|-------------|----------------|--------------|
| `doc.pdf` | `doc.parse.md` | `doc.extract.json` | `doc.split.json` |

Batch mode mirrors directory structure:

```
Input:  ./inbox/client_a/invoice.pdf
Output: ./results/client_a/invoice.extract.json
```

## Parse Caching

If a `.parse.md` file exists alongside the source document, `extract` and `split` commands detect it and prompt before re-parsing. In `--quiet` mode or pipelines, existing parses are reused automatically.

## AI Agent Usage

Every command has complete `--help` documentation. Use `--json` for clean, parseable output:

```bash
# Agent workflow: parse, then extract
ade process doc.pdf --json | jq '.markdown' > doc.md
ade extract doc.pdf -s '{"type":"object","properties":{"total":{"type":"number"}}}' --json | jq '.total'
```

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Error (API failure, missing input, invalid args) |
| 2 | Partial success (some files in batch failed) |

## Supported Formats

PDF, PNG, JPG, JPEG, DOC, DOCX, PPT, PPTX, XLS, XLSX, TIF, TIFF, BMP, WEBP, HEIC
