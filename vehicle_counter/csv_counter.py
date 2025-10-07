from __future__ import annotations

import csv
import gzip
import io
import os
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Optional, List, Dict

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

MANDATORY = ["MAKE_YEAR"]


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



def _norm_header(name: str) -> str:
    s = (name or "").strip().strip('"').strip("'")
    s = re.sub(r"[\s\-]+", "_", s)
    return s.upper()


def build_header_map(fieldnames: List[str]) -> Dict[str, str]:
    m: Dict[str, str] = {}
    for h in fieldnames or []:
        m[_norm_header(h)] = h
    return m


def resolve_columns(fieldnames: List[str], mandatory: List[str], optional: List[str]) -> Dict[str, Optional[str]]:
    mapping = build_header_map(fieldnames)
    resolved: Dict[str, Optional[str]] = {}

    def _find(canon: str) -> Optional[str]:
        real = mapping.get(canon)
        if not real:
            alt = canon.replace("_", "")
            real = mapping.get(alt)
        return real

    for canon in mandatory:
        real = _find(canon)
        if not real:
            raise ValueError(f"Missing required column: {canon} (headers: {fieldnames})")
        resolved[canon] = real

    for canon in optional:
        resolved[canon] = _find(canon)

    return resolved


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


def parse_total_weight(val: str) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().strip('"').strip("'")
    if not s:
        return None
    s = s.replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        m = re.search(r"(\d+(?:\.\d+)?)", s)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                return None
        return None


def read_existing_output_header(path: str) -> Optional[List[str]]:
    try:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            with open(path, "r", encoding="utf-8", newline="") as f:
                r = csv.reader(f, delimiter=SEMICOLON, quotechar='"')
                return next(r, None)
    except Exception:
        return None
    return None


# ---------- core ----------

def process_file(path: str, max_diff: int, use_abs: bool, encoding_hint: Optional[str],
                 quiet: bool, progress: bool, progress_interval: int,
                 output_dir: Optional[str], min_total_weight: Optional[float]) -> FileStats:
    enc = detect_encoding(path, encoding_hint)
    stats = FileStats(file=os.path.basename(path))
    show_progress = progress and not quiet
    current_year = datetime.now().year

    file_size = None
    if os.path.isfile(path) and not path.lower().endswith(".gz"):
        try:
            file_size = os.path.getsize(path)
        except Exception:
            file_size = None

    text_f, raw_f, is_gz = open_text_handles(path, enc)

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
    file_reg_year: Optional[int] = None

    try:
        next_mark = 0

        reader = csv.DictReader(text_f, delimiter=SEMICOLON, quotechar='"')
        if reader.fieldnames:
            reader.fieldnames = [h.strip().strip('"').strip("'") for h in reader.fieldnames]

        optional = ["D_REG"]
        if min_total_weight is not None:
            optional.append("TOTAL_WEIGHT")

        try:
            cols = resolve_columns(reader.fieldnames or [], MANDATORY, optional)
            col_MAKE_YEAR = cols["MAKE_YEAR"]
            col_D_REG = cols.get("D_REG")
            col_TOTAL_WEIGHT = cols.get("TOTAL_WEIGHT")
        except ValueError as e:
            stats.errors += 1
            if not quiet:
                print(f"[{os.path.basename(path)}] {e}", flush=True)
            return stats

        norm2orig_this_file = build_header_map(reader.fieldnames)

        for row in reader:
            stats.total_rows += 1

            make_year = parse_make_year(row.get(col_MAKE_YEAR))
            if make_year is None:
                stats.skipped += 1
            else:
                diff = current_year - make_year
                if use_abs:
                    diff = abs(diff)
                cond_year = (0 <= diff <= max_diff) if not use_abs else (diff <= max_diff)

                cond_weight = True
                if min_total_weight is not None:
                    w = parse_total_weight(row.get(col_TOTAL_WEIGHT, "")) if col_TOTAL_WEIGHT else None
                    cond_weight = (w is not None and w > float(min_total_weight))

                is_match = cond_year and cond_weight
                if is_match:
                    stats.matched += 1

                if file_reg_year is None and col_D_REG:
                    d_reg_year_real = parse_year_from_d_reg(row.get(col_D_REG, ""))
                    if d_reg_year_real is not None:
                        file_reg_year = d_reg_year_real
                        if output_dir and writer is None:
                            out_path = os.path.join(output_dir, f"{file_reg_year}.csv")
                            existing_header = read_existing_output_header(out_path)
                            header_to_use = existing_header or reader.fieldnames
                            out_fp = open(out_path, "a", encoding="utf-8", newline="")
                            writer = csv.DictWriter(out_fp, fieldnames=header_to_use,
                                                    delimiter=SEMICOLON, quotechar='"')
                            if not existing_header:
                                writer.writeheader()
                            if not quiet:
                                print(f"[WRITE] {out_path}", flush=True)

                if output_dir and writer is not None and is_match:
                    out_row = {}
                    for h in writer.fieldnames:
                        if h in row:
                            out_row[h] = row.get(h, "")
                        else:
                            alt = norm2orig_this_file.get(_norm_header(h))
                            out_row[h] = row.get(alt, "") if alt else ""
                    writer.writerow(out_row)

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
            if output_dir and (writer is None) and (stats.total_rows > 0):
                out_path = os.path.join(output_dir, "unknown_year.csv")
                if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
                    with open(out_path, "a", encoding="utf-8", newline="") as tmp_fp:
                        headers = reader.fieldnames or ["D_REG", "MAKE_YEAR"]
                        tmp_writer = csv.DictWriter(tmp_fp, fieldnames=headers,
                                                    delimiter=SEMICOLON, quotechar='"')
                        tmp_writer.writeheader()
                if not quiet:
                    print(f"[WRITE] {out_path}", flush=True)
        except Exception:
            pass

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
        output_dir: Optional[str], min_total_weight: Optional[float]) -> Summary:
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
            output_dir=output_dir, min_total_weight=min_total_weight,
        )
        stats_list.append(stats)
        if not quiet:
            print(f"  -> rows={stats.total_rows} matched={stats.matched} skipped={stats.skipped} errors={stats.errors}", flush=True)

    return summarize(stats_list)
