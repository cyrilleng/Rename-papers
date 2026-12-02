# rename-papers

A standalone CLI tool for Linux to rename research papers (`.pdf` and `.md`) in a folder to clean `Author-Year.ext` format (e.g., `Maiorano-2022.pdf`, `Smith-2021a.md`).

## Features

- **Supports PDF and Markdown papers**: Renames `.pdf` and `.md` files in a target directory.
- **Multi-stage metadata extraction pipeline**:
  1. DOI detection (from file content, PDF metadata, or filename) with Crossref & OpenAlex API lookup.
  2. Structured filename heuristics (e.g., `Author et al. 2022`, `Journal - 2020 - Author - Title`, `author2009`).
  3. Document header parsing (citation blocks, Markdown headings, author lines, copyright/publication dates).
  4. Title search fallback via Crossref & OpenAlex when no DOI is found.
- **Automatic collision resolution**: Appends `a`, `b`, `c`, ... when multiple papers share the same `Author-Year`.
- **Markdown companion image folders**: Renames matching `<stem>_images` folders and updates image links inside `.md` files automatically.
- **Safe preview mode**: Supports `--dry-run`, `--offline`, manual `--overrides`, and `--save-mapping`.

## Requirements

- Python 3.9+
- `python3-venv` (on Debian/Ubuntu: `sudo apt install python3-venv`)
- Optional PDF text extraction fallbacks: `poppler-utils` (`pdftotext`) or `pymupdf`

## Installation (Linux)

### Option 1: Clone and run `install.sh` (Recommended)

```bash
git clone https://github.com/cyrillenguetoum/Rename-papers.git
cd Rename-papers
./install.sh
```

This creates an isolated virtual environment in `~/.local/share/rename-papers/venv` and links the command to `~/.local/bin/rename-papers`. You can move or delete the cloned directory afterward and `rename-papers` will continue to work.

For local development (changes to the repository take effect immediately):

```bash
./install.sh --editable
```

If `~/.local/bin` is not in your `PATH`, add this to your `~/.bashrc` or `~/.zshrc`:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

### Option 2: Install directly with `uv` or `pipx`

```bash
# Using uv
uv tool install git+https://github.com/cyrillenguetoum/Rename-papers.git

# Or using pipx
pipx install git+https://github.com/cyrillenguetoum/Rename-papers.git
```

## Usage

```bash
# Preview proposed renames in the current directory (no files modified)
rename-papers --dry-run

# Rename all .pdf and .md papers in a folder
rename-papers /path/to/papers

# Run strictly offline without Crossref/OpenAlex API lookups
rename-papers /path/to/papers --offline

# Save the resolved mapping to a JSON file
rename-papers /path/to/papers --dry-run --save-mapping mapping.json

# Supply manual overrides for tricky files
rename-papers /path/to/papers --overrides overrides.json
```

### Overrides JSON format

```json
{
  "unusual-paper.pdf": { "author": "Smith", "year": "2021" },
  "another-paper.md": ["Doe", "2023"]
}
```

### Optional: Crossref polite pool

Set `CROSSREF_MAILTO` in your environment to identify your requests to Crossref's polite API pool:

```bash
export CROSSREF_MAILTO="you@example.com"
```

## Uninstalling

```bash
./uninstall.sh
```

## Helper Scripts

Diagnostic and inspection utilities are available in [`scripts/`](scripts/):

- `scripts/build_mapping.py` — Build and save a filename-to-`Author-Year` mapping JSON.
- `scripts/dump_headers.py` — Dump header lines of all papers in a folder for inspection.
- `scripts/extract_metadata.py` — Extract candidate metadata to `extracted_metadata.json`.
- `scripts/find_bad_mappings.py` / `scripts/find_all_issues.py` — Detect missing or suspicious extractions.
- `scripts/verify_details.py` / `scripts/verify_metadata.py` — Inspect and verify extracted metadata.

## License

[MIT](LICENSE)
