#!/usr/bin/env python3
"""
Dump the first N lines of all research papers (.md and .pdf) in a folder
to `headers_dump.txt` (or a specified output file) for inspection.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rename_papers import read_document_header


def main() -> int:
    parser = argparse.ArgumentParser(description="Dump headers of all .md and .pdf papers in a folder.")
    parser.add_argument("folder", type=Path, help="Path to the folder containing the papers.")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output file path (default: <folder>/headers_dump.txt).",
    )
    parser.add_argument(
        "-l",
        "--lines",
        type=int,
        default=25,
        help="Number of non-empty header lines to dump per file (default: 25).",
    )
    args = parser.parse_args()

    directory = args.folder.expanduser().resolve()
    if not directory.is_dir():
        print(f"Error: Folder not found: {directory}", file=sys.stderr)
        return 1

    out_path = args.output or (directory / "headers_dump.txt")
    files = sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in {".md", ".pdf"} and not p.name.startswith(".")
    )

    with open(out_path, "w", encoding="utf-8") as out:
        for filepath in files:
            lines, _, pdf_meta = read_document_header(filepath)
            out.write(f"=== FILENAME: {filepath.name} ===\n")
            if pdf_meta:
                for k in ("title", "author", "subject", "creationdate"):
                    if k in pdf_meta:
                        out.write(f"[PDF {k}]: {pdf_meta[k]}\n")
            for line in lines[: args.lines]:
                out.write(line + "\n")
            out.write("\n" + "=" * 80 + "\n\n")

    print(f"Dumped headers of {len(files)} files to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
