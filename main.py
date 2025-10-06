#!/usr/bin/env python3
"""
Count rows with MAKE_YEAR > threshold across large semicolon-delimited CSV files.

Usage examples:
  python count_make_year_gt_2010.py /data/registrations/*.csv
  python count_make_year_gt_2010.py /data/2023.csv /data/2024.csv --year 2010
"""

import argparse
import glob
import os
import sys
from typing import Iterable, Tuple

import pandas as pd


def iter_files(paths: Iterable[str]) -> Iterable[str]:
    """Expand globs and yield existing files in sorted order."""
    seen = set()
    for p in paths:
        expanded = glob.glob(p)
        if not expanded and os.path.isfile(p):
            expanded = [p]
        for f in sorted(expanded):
            if os.path.isfile(f) and f not in seen:
                seen.add(f)
                yield f


def count_file(path: str, year_threshold: int, chunksize: int = 250_000) -> Tuple[str, int, int]:
    """
    Stream-read a single CSV and count rows where MAKE_YEAR > year_threshold.
    Returns (path, total_rows_read, rows_gt_threshold).
    """
    total_rows = 0
    matched = 0

    # Engine=python for proper quote/separator handling with semicolons
    # We only read the column we need to minimize memory/IO
    usecols = ["MAKE_YEAR"]

    try:
        for chunk in pd.read_csv(
            path,
            sep=";",
            quotechar='"',
            engine="python",
            chunksize=chunksize,
            usecols=usecols,
            dtype={"MAKE_YEAR": "object"},  # read as text first, then coerce
            encoding="utf-8",
            on_bad_lines="skip",
        ):
            # Coerce to numeric safely; non-numeric -> NaN
            years = pd.to_numeric(chunk["MAKE_YEAR"], errors="coerce")
            total_rows += len(chunk)
            matched += int((years > year_threshold).sum())
    except UnicodeDecodeError:
        # Some files might be cp1251; retry with fallback encoding
        for chunk in pd.read_csv(
            path,
            sep=";",
            quotechar='"',
            engine="python",
            chunksize=chunksize,
            usecols=usecols,
            dtype={"MAKE_YEAR": "object"},
            encoding="cp1251",
            on_bad_lines="skip",
        ):
            years = pd.to_numeric(chunk["MAKE_YEAR"], errors="coerce")
            total_rows += len(chunk)
            matched += int((years > year_threshold).sum())

    return path, total_rows, matched


def main():
    ap = argparse.ArgumentParser(description="Count rows with MAKE_YEAR > threshold in large CSVs.")
    ap.add_argument("paths", nargs="+", help="File paths or globs (e.g., /data/*.csv)")
    ap.add_argument("--year", type=int, default=2010, help="Threshold year (default: 2010)")
    ap.add_argument("--chunksize", type=int, default=250_000, help="Rows per chunk (default: 250k)")
    args = ap.parse_args()

    files = list(iter_files(args.paths))
    if not files:
        print("No input files found.", file=sys.stderr)
        sys.exit(1)

    grand_total = 0
    grand_match = 0

    print(f"Counting rows with MAKE_YEAR > {args.year}\n")
    print(f"{'File':<50} {'Rows':>12} {'> Year':>12}")
    print("-" * 78)

    for f in files:
        path, total, matched = count_file(f, args.year, chunksize=args.chunksize)
        grand_total += total
        grand_match += matched
        print(f"{os.path.basename(path):<50} {total:12,d} {matched:12,d}")

    print("-" * 78)
    print(f"{'TOTAL':<50} {grand_total:12,d} {grand_match:12,d}")


if __name__ == "__main__":
    # Slight speed boost when printing many lines in some environments
    try:
        import os as _os
        _os.environ.setdefault("PYTHONUTF8", "1")
    except Exception:
        pass
    main()
