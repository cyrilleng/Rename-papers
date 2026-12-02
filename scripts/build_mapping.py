#!/usr/bin/env python3
"""
Build the final filename-to-Author-Year mapping for a folder of research papers
(.md and .pdf) and save it to `final_mapping.json`.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rename_papers import build_rename_plan


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Author-Year mapping for papers in a folder.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Disable Crossref/OpenAlex API lookups.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output JSON path (default: <folder>/final_mapping.json).",
    )
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    plan, unresolved = build_rename_plan(directory, offline=args.offline)

    mapping = {
        item["old_name"]: {
            "author": item["author"],
            "year": item["year"],
            "new_base": item["new_base"],
            "new_name": item["new_name"],
            "source": item["source"],
        }
        for item in plan
    }

    out_path = args.output or (directory / "final_mapping.json")
    out_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    print(f"Mapped {len(mapping)} files to {out_path} ({len(unresolved)} unresolved).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
