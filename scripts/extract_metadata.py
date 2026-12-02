#!/usr/bin/env python3
"""
Extract candidate metadata (author, year, DOIs, title, and header lines)
from all .md and .pdf papers in a folder and save to `extracted_metadata.json`.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rename_papers import (
    extract_candidate_dois,
    extract_title_and_author_heuristically,
    extract_year_from_text,
    read_document_header,
    resolve_paper_metadata,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract metadata from all .md and .pdf papers in a folder.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Disable Crossref/OpenAlex API lookups and use offline heuristics only.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output JSON path (default: <folder>/extracted_metadata.json).",
    )
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    files = sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in {".md", ".pdf"} and not p.name.startswith(".")
    )

    metadata = {}
    for filepath in files:
        lines, content, pdf_meta = read_document_header(filepath)
        cand_title, heur_author = extract_title_and_author_heuristically(lines, pdf_meta)
        heur_year = extract_year_from_text(lines, content, pdf_meta)
        dois = extract_candidate_dois(filepath.name, content, pdf_meta)
        author, year, source = resolve_paper_metadata(filepath, offline=args.offline)

        metadata[filepath.name] = {
            "candidate_title": cand_title,
            "dois_found": dois,
            "heuristic_author": heur_author,
            "heuristic_year": heur_year,
            "guess_author": author,
            "detected_year": year,
            "source": source,
            "first_5_lines": lines[:8],
        }

    out_path = args.output or (directory / "extracted_metadata.json")
    out_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Extracted metadata for {len(files)} files to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
