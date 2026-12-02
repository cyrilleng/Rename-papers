#!/usr/bin/env python3
"""
Print detailed metadata candidates and header lines for all papers in a folder.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rename_papers import (
    extract_candidate_dois,
    extract_title_and_author_heuristically,
    read_document_header,
    resolve_paper_metadata,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect detailed metadata candidates for papers in a folder.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument("--offline", action="store_true", help="Disable API lookups.")
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    json_path = directory / "extracted_metadata.json"
    if json_path.is_file():
        metadata = json.loads(json_path.read_text(encoding="utf-8"))
        for filename, info in sorted(metadata.items()):
            print(f"File: {filename}")
            print(f"  Candidate title: {info.get('candidate_title')}")
            print(f"  DOIs found:      {info.get('dois_found')}")
            print(f"  Guessed:         {info.get('guess_author')}-{info.get('detected_year')} ({info.get('source')})")
            print(f"  First lines:     {info.get('first_5_lines', [])[:5]}")
            print("-" * 60)
        return 0

    files = sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in {".md", ".pdf"} and not p.name.startswith(".")
    )
    for filepath in files:
        lines, content, pdf_meta = read_document_header(filepath)
        cand_title, _ = extract_title_and_author_heuristically(lines, pdf_meta)
        dois = extract_candidate_dois(filepath.name, content, pdf_meta)
        author, year, source = resolve_paper_metadata(filepath, offline=args.offline)
        print(f"File: {filepath.name}")
        print(f"  Candidate title: {cand_title}")
        print(f"  DOIs found:      {dois}")
        print(f"  Guessed:         {author}-{year} ({source})")
        print(f"  First lines:     {lines[:5]}")
        print("-" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
