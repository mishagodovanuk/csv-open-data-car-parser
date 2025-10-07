from __future__ import annotations

import argparse
import json
import sys
import os
from .csv_counter import run

def main():
    parser = argparse.ArgumentParser(
        prog="vehicle_counter",
        description="Streaming counter for huge CSV files (semicolon-delimited)."
    )
    parser.add_argument("--data-dir", required=True, help="Folder with CSV files (and/or .csv.gz).")
    parser.add_argument("--pattern", default="*.csv*", help='Glob pattern, default: "*.csv*"')
    parser.add_argument("--max-diff", type=int, default=10, help="Max allowed year difference (default: 10).")
    parser.add_argument("--abs-diff", action="store_true", help="Use absolute difference |REG_YEAR - MAKE_YEAR| ≤ max-diff.")
    parser.add_argument("--encoding", default=None, help="Force text encoding (utf-8, cp1251, etc.). If omitted, auto-detect.")
    parser.add_argument("--report", default=None, help="Path to JSON file with summary.")
    parser.add_argument("--quiet", action="store_true", help="Less console output.")

    parser.add_argument("--no-progress", action="store_true", help="Disable progress output.")
    parser.add_argument("--progress-interval", type=int, default=10000,
                        help="Rows between simple progress prints if tqdm is not available (default: 10k).")

    parser.add_argument("--output-dir", default="./output",
                        help="Directory to save matched rows, files named {REG_YEAR}.csv (default: ./output)")
    parser.add_argument("--no-output", action="store_true",
                        help="Disable writing matched rows to output directory.")

    parser.add_argument("--min-total-weight", type=float, default=None,
                        help="If set, only rows with TOTAL_WEIGHT > this value will be counted/exported.")

    args = parser.parse_args()

    output_dir = None if args.no_output else (args.output_dir or "./output")
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    summary = run(
        data_dir=args.data_dir,
        pattern=args.pattern,
        max_diff=args.max_diff,
        use_abs=args.abs_diff,
        encoding_hint=args.encoding,
        quiet=args.quiet,
        progress=(not args.no_progress),
        progress_interval=args.progress_interval,
        output_dir=output_dir,
        min_total_weight=args.min_total_weight,
    )

    if not args.quiet:
        print("\n=== SUMMARY ===")
        print(f"Files processed: {summary.processed_files}")
        print(f"Total rows:      {summary.total_rows}")
        print(f"Matched:         {summary.total_matched}")
        print(f"Skipped:         {summary.total_skipped}")
        print(f"Errors:          {summary.total_errors}")

    if args.report:
        try:
            with open(args.report, "w", encoding="utf-8") as f:
                json.dump(summary.__dict__, f, ensure_ascii=False, indent=2)
            if not args.quiet:
                print(f"Report saved to: {args.report}")
        except Exception as e:
            print(f"Failed to write report: {e}", file=sys.stderr)
            sys.exit(2)

if __name__ == "__main__":
    main()
