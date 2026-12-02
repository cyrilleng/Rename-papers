#!/usr/bin/env python3
"""
List files in a folder where author or year extraction is missing or looks suspicious.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rename_papers import INVALID_AUTHOR_WORDS, read_document_header, resolve_paper_metadata


def find_issues(directory: Path, offline: bool = False):
    json_path = directory / "extracted_metadata.json"
    bad_files = []

    if json_path.is_file():
        metadata = json.loads(json_path.read_text(encoding="utf-8"))
        items = [
            (fname, info.get("guess_author"), info.get("detected_year"), info.get("first_5_lines", [])[:8])
            for fname, info in sorted(metadata.items())
        ]
    else:
        files = sorted(
            p
            for p in directory.iterdir()
            if p.is_file() and p.suffix.lower() in {".md", ".pdf"} and not p.name.startswith(".")
        )
        items = []
        for filepath in files:
            lines, _, _ = read_document_header(filepath)
            author, year, _ = resolve_paper_metadata(filepath, offline=offline)
            items.append((filepath.name, author, year, lines[:8]))

    for filename, author, year, lines in items:
        is_bad = (
            not author
            or not year
            or author.lower() in INVALID_AUTHOR_WORDS
            or len(author) < 2
        )
        if is_bad:
            bad_files.append((filename, author, year, lines))

    return bad_files


def main() -> int:
    parser = argparse.ArgumentParser(description="Find papers with missing or suspicious Author-Year guesses.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument("--offline", action="store_true", help="Disable API lookups.")
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    bad_files = find_issues(directory, offline=args.offline)
    print(f"Found {len(bad_files)} files with bad or missing guesses:")
    for f, a, y, lines in bad_files:
        print(f"File: {f}")
        print(f"  Guessed: {a}-{y}")
        print(f"  Lines: {lines[:5]}")
        print("-" * 50)
    return 0


if __name__ == "__main__":
    sys.exit(main())
