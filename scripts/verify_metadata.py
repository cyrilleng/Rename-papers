#!/usr/bin/env python3
"""
Verify extracted metadata for a folder of papers and report any missing or suspicious entries.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rename_papers import INVALID_AUTHOR_WORDS, build_rename_plan


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify metadata extraction for papers in a folder.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument("--offline", action="store_true", help="Verify using offline heuristics only.")
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    json_path = directory / "extracted_metadata.json"
    if json_path.is_file():
        metadata = json.loads(json_path.read_text(encoding="utf-8"))
        rows = [
            (fname, info.get("guess_author"), info.get("detected_year"), info.get("source", ""))
            for fname, info in sorted(metadata.items())
        ]
    else:
        plan, unresolved = build_rename_plan(directory, offline=args.offline)
        rows = [(item["old_name"], item["author"], item["year"], item["source"]) for item in plan]
        for u in unresolved:
            rows.append((u, None, None, "Unresolved"))

    print(f"{'Filename':<50} | {'Author Guess':<20} | {'Year':<6} | {'Status'}")
    print("-" * 95)

    failures = 0
    for filename, author, year, source in rows:
        status = f"OK ({source})" if source else "OK"
        if not author or not year:
            status = "MISSING"
            failures += 1
        elif len(author) < 2 or author.lower() in INVALID_AUTHOR_WORDS:
            status = "SUSPICIOUS AUTHOR"
            failures += 1

        print(f"{filename[:50]:<50} | {str(author):<20} | {str(year):<6} | {status}")

    print("-" * 95)
    print(f"Total files: {len(rows)}, issues/failures: {failures}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
