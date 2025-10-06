from __future__ import annotations

import csv
import gzip
import io
import os
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Optional, List

try:
    from tqdm import tqdm
except Exception:
    tqdm = None

try:
    import chardet
except Exception:
    chardet = None

SEMICOLON = ";"
DATE_PATTERNS = ["%d.%m.%Y", "%d.%m.%y"]
YEAR_ONLY_RE = re.compile(r"^\s*(\d{4})\s*$")
REQUIRED_FIELDS = ["D_REG", "MAKE_YEAR"]


@dataclass
class FileStats:
    file: str
    total_rows: int = 0
    matched: int = 0
    skipped: int = 0
    errors: int = 0


@dataclass
class Summary:
    processed_files: int
    total_rows: int
    total_matched: int
    total_skipped: int
    total_errors: int
    per_file: list


def detect_encoding(path: str, preferred: Optional[str] = None) -> str:
    """1) preferred → 2) chardet → 3) utf-8-sig → utf-8 → cp1251."""
    if preferred:
        return preferred

    if chardet is not None:
        try:
            with open(path, "rb") as fb:
                raw = fb.read(65536)
                guess = chardet.detect(raw)
                enc = (guess.get("encoding") or "").lower()
                if enc:
                    return "utf-8-sig" if "utf-8" in enc else enc
        except Exception:
            pass

    for enc in ("utf-8-sig", "utf-8"):
        try:
            with open(path, "r", encoding=enc) as f:
                f.read(8192)
            return enc
        except UnicodeDecodeError:
            pass
    return "cp1251"


def open_text_handles(path: str, encoding: str):
    is_gz = path.lower().endswith(".gz")
    if is_gz:
        raw = gzip.open(path, "rb")
        text = io.TextIOWrapper(raw, encoding=encoding, newline="")
        return text, raw, True
    else:
        raw = open(path, "rb", buffering=1024 * 256)
        text = io.TextIOWrapper(raw, encoding=encoding, newline="")
        return text, raw, False


def parse_year_from_d_reg(val: str) -> Optional[int]:
    if not val:
        return None
    val = val.strip().strip('"').strip("'")

    m = YEAR_ONLY_RE.match(val)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None

    for pat in DATE_PATTERNS:
        try:
            dt = datetime.strptime(val, pat)
            return dt.year
        except ValueError:
            continue

    m4 = re.search(r"(\d{4})", val)
    if m4:
        try:
            return int(m4.group(1))
        except ValueError:
            return None
    return None


def parse_make_year(val: str) -> Optional[int]:
    if val is None:
        return None
    s = str(val).strip().strip('"').strip("'")
    if not s:
        return None
    try:
        y = int(s)
        if 1900 <= y <= datetime.now().year + 1:
            return y
        return None
    except ValueError:
        return None


def process_file(path: str, max_diff: int, use_abs: bool, encoding_hint: Optional[str],
                 quiet: bool, progress: bool, progress_interval: int,
                 output_dir: Optional[str]) -> FileStats:
    enc = detect_encoding(path, encoding_hint)
    stats = FileStats(file=os.path.basename(path))
    show_progress = progress and not quiet

    file_size = None
    if os.path.isfile(path) and not path.lower().endswith(".gz"):
        try:
            file_size = os.path.getsize(path)
        except Exception:
            file_size = None

    text_f, raw_f, is_gz = open_text_handles(path, enc)

    # tqdm
    pbar = None
    if show_progress and tqdm is not None:
        try:
            pbar = tqdm(
                total=(file_size if (file_size and not is_gz) else None),
                unit=("B" if (file_size and not is_gz) else "line"),
                unit_scale=bool(file_size and not is_gz),
                desc=os.path.basename(path),
                leave=False,
                miniters=1,
                mininterval=0.1,
                dynamic_ncols=True,
            )
        except Exception:
            pbar = None

    writer = None
    out_fp = None
    out_path = None
    out_header_written = False
    file_reg_year: Optional[int] = None  # рік "файлу" беремо з першого валідного D_REG

    try:
        next_mark = 0

        reader = csv.DictReader(text_f, delimiter=SEMICOLON, quotechar='"')
        if reader.fieldnames:
            reader.fieldnames = [h.strip().strip('"').strip("'") for h in reader.fieldnames]

        missing = [c for c in REQUIRED_FIELDS if c not in (reader.fieldnames or [])]
        if missing:
            stats.errors += 1
            if not quiet:
                print(f"[{os.path.basename(path)}] Missing required columns: {missing}", flush=True)
            return stats

        for row in reader:
            stats.total_rows += 1

            reg_year = parse_year_from_d_reg(row.get("D_REG", ""))
            make_year = parse_make_year(row.get("MAKE_YEAR"))

            if file_reg_year is None and reg_year is not None:
                file_reg_year = reg_year

            if reg_year is None or make_year is None:
                stats.skipped += 1
            else:
                diff = reg_year - make_year
                if use_abs:
                    diff = abs(diff)
                if (0 <= diff <= max_diff) if not use_abs else (diff <= max_diff):
                    stats.matched += 1

                    if output_dir:
                        if writer is None:
                            year_for_name = file_reg_year if file_reg_year is not None else reg_year
                            if year_for_name is None:
                                year_for_name = "unknown_year"

                            out_path = os.path.join(output_dir, f"{year_for_name}.csv")

                            need_header = True
                            if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                                need_header = False

                            out_fp = open(out_path, "a", encoding="utf-8", newline="")
                            writer = csv.DictWriter(out_fp, fieldnames=reader.fieldnames, delimiter=SEMICOLON, quotechar='"')
                            if need_header:
                                writer.writeheader()
                                out_header_written = True

                        writer.writerow({k: row.get(k, "") for k in reader.fieldnames})

            if pbar is not None:
                try:
                    if not is_gz and file_size:
                        pos = raw_f.tell()
                        delta = pos - pbar.n
                        if delta > 0:
                            pbar.update(delta)
                    else:
                        pbar.update(1)
                except Exception:
                    pass
            elif show_progress:
                if stats.total_rows >= next_mark:
                    print(f"  {stats.total_rows} rows...", flush=True)
                    next_mark = stats.total_rows + max(1, progress_interval)

    except Exception as e:
        stats.errors += 1
        if not quiet:
            print(f"[ERROR] {os.path.basename(path)}: {e}", flush=True)
    finally:
        try:
            if out_fp:
                out_fp.close()
        except Exception:
            pass
        try:
            text_f.close()
        except Exception:
            pass
        try:
            raw_f.close()
        except Exception:
            pass
        if pbar is not None:
            try:
                pbar.close()
            except Exception:
                pass

    return stats


def summarize(stats_list: List[FileStats]) -> Summary:
    return Summary(
        processed_files=len(stats_list),
        total_rows=sum(s.total_rows for s in stats_list),
        total_matched=sum(s.matched for s in stats_list),
        total_skipped=sum(s.skipped for s in stats_list),
        total_errors=sum(s.errors for s in stats_list),
        per_file=[asdict(s) for s in stats_list],
    )


def run(data_dir: str, pattern: str, max_diff: int, use_abs: bool, encoding_hint: Optional[str],
        quiet: bool, progress: bool, progress_interval: int,
        output_dir: Optional[str]) -> Summary:
    import glob

    paths = sorted(glob.glob(os.path.join(data_dir, pattern)))
    if pattern == "*.csv*":
        paths = [p for p in paths if p.lower().endswith((".csv", ".csv.gz"))]

    if not paths and not quiet:
        print("No files matched. Check --data-dir and --pattern.", flush=True)

    stats_list: List[FileStats] = []
    for p in paths:
        if not quiet:
            print(f"Processing: {os.path.basename(p)}", flush=True)
        stats = process_file(
            p, max_diff=max_diff, use_abs=use_abs,
            encoding_hint=encoding_hint, quiet=quiet,
            progress=progress, progress_interval=progress_interval,
            output_dir=output_dir,
        )
        stats_list.append(stats)
        if not quiet:
            print(f"  -> rows={stats.total_rows} matched={stats.matched} skipped={stats.skipped} errors={stats.errors}", flush=True)

    return summarize(stats_list)
