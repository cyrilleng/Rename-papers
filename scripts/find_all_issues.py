#!/usr/bin/env python3
"""
Generate a detailed report (`bad_mappings_detailed.txt`) of any papers in a folder
with missing or suspicious Author-Year extractions.
"""

import argparse
import sys
from pathlib import Path

from find_bad_mappings import find_issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Write detailed report of unresolved/suspicious paper mappings.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument("--offline", action="store_true", help="Disable API lookups.")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output report path (default: <folder>/bad_mappings_detailed.txt).",
    )
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    bad_files = find_issues(directory, offline=args.offline)
    out_path = args.output or (directory / "bad_mappings_detailed.txt")

    with open(out_path, "w", encoding="utf-8") as out:
        out.write(f"Found {len(bad_files)} files with bad or missing guesses:\n\n")
        for f, a, y, lines in bad_files:
            out.write(f"File: {f}\n")
            out.write(f"  Guessed: {a}-{y}\n")
            out.write("  Lines:\n")
            for l in lines:
                out.write(f"    {l}\n")
            out.write("-" * 80 + "\n\n")

    print(f"Report written to {out_path}. Count: {len(bad_files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
