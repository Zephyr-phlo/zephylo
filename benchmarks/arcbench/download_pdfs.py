#!/usr/bin/env python3
"""
Download the ArcBench paper and slide PDFs from their original sources.

Already-downloaded, valid PDFs are skipped, so the script is safe to re-run to
resume an interrupted download. Use --force to re-download them anyway.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USER_AGENT = (
    "ArcBench-downloader/1.0 "
    "(+https://huggingface.co/datasets/ArcDeck/ArcBench)"
)
PDF_MAGIC = b"%PDF"
CHUNK = 1 << 16  # 64 KiB

# --------------------------------------------------------------------------- #
# Filename reconstruction
# --------------------------------------------------------------------------- #
def sanitize_title(title: str) -> str:
    """Reproduce the dataset's original 'clean title' rule.

    Drop every character that is not a word character (unicode-aware),
    whitespace, or a hyphen, then turn each remaining space into an underscore.
    Spaces are replaced one-for-one (runs are *not* collapsed) so the result
    matches the dataset's original filenames byte-for-byte.
    """
    cleaned = re.sub(r"[^\w\s-]", "", title, flags=re.UNICODE)
    return cleaned.replace(" ", "_")


def target_filename(kind: str, index: int, row: dict) -> str:
    """Build the canonical filename for a paper/slide row.

    kind is 'paper' or 'slide'.
    """
    core = sanitize_title(row["Paper Title"])
    return f"{kind}{index}_{core}_{row['Conference']}_{row['Year']}.pdf"


# --------------------------------------------------------------------------- #
# Download primitives
# --------------------------------------------------------------------------- #
def looks_like_pdf(path: str) -> bool:
    """True if the file exists, is non-trivial, and starts with the PDF magic."""
    try:
        if os.path.getsize(path) < len(PDF_MAGIC):
            return False
        with open(path, "rb") as fh:
            return fh.read(len(PDF_MAGIC)) == PDF_MAGIC
    except OSError:
        return False


class DownloadError(Exception):
    pass


def download_one(url: str, dest: str, *, timeout: float, retries: int,
                 verify: bool, user_agent: str = USER_AGENT) -> None:
    """Download ``url`` to ``dest`` atomically, with retries.

    Raises DownloadError on permanent failure.
    """
    tmp = dest + ".part"
    last_err: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            req = Request(url, headers={"User-Agent": user_agent,
                                        "Accept": "application/pdf,*/*"})
            with urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
                first = resp.read(len(PDF_MAGIC))
                if verify and first[: len(PDF_MAGIC)] != PDF_MAGIC:
                    # Server returned HTML/JSON/error body with a 200 status.
                    preview = first.decode("latin-1", "replace")
                    raise DownloadError(
                        f"response is not a PDF (starts with {preview!r})"
                    )
                out.write(first)
                while True:
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)

            if os.path.getsize(tmp) == 0:
                raise DownloadError("downloaded 0 bytes")
            if verify and not looks_like_pdf(tmp):
                raise DownloadError("downloaded file is not a valid PDF")

            os.replace(tmp, dest)  # atomic: never leave a half file at dest
            return

        except (HTTPError, URLError, DownloadError, OSError, TimeoutError) as err:
            last_err = err
            # 404 / 410 are permanent: a missing resource won't appear on retry.
            if isinstance(err, HTTPError) and err.code in (404, 410):
                break
            if attempt < retries:
                time.sleep(min(2 ** attempt, 30))  # exponential backoff, capped

    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    raise DownloadError(f"{type(last_err).__name__}: {last_err}")


# --------------------------------------------------------------------------- #
# Job planning + orchestration
# --------------------------------------------------------------------------- #
def load_rows(csv_path: str) -> list[dict]:
    with open(csv_path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    required = {"Paper Title", "Conference", "Year",
                "Paper PDF URL", "Slides URL"}
    missing = required - set(rows[0].keys() if rows else [])
    if missing:
        sys.exit(f"ERROR: {csv_path} is missing columns: {sorted(missing)}")
    return rows


def build_jobs(rows, kinds, indices, out_dir):
    """Yield (index, kind, url, dest_path) for every requested download."""
    spec = {
        "paper": ("paper", "Paper PDF URL", os.path.join(out_dir, "papers")),
        "slide": ("slide", "Slides URL", os.path.join(out_dir, "slides")),
    }
    jobs = []
    for i in indices:
        row = rows[i]
        for kind in kinds:
            prefix, url_col, folder = spec[kind]
            url = (row.get(url_col) or "").strip()
            dest = os.path.join(folder, target_filename(prefix, i, row))
            jobs.append((i, kind, url, dest))
    return jobs


def main(argv=None) -> int:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="Download ArcBench paper and slide PDFs from source URLs.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--csv", default=os.path.join(script_dir, "benchmark.csv"),
                        help="Path to benchmark.csv.")
    parser.add_argument("--out", default=script_dir,
                        help="Output root; papers/ and slides/ are created here.")
    parser.add_argument("--type", choices=["papers", "slides", "both"],
                        default="both", help="Which PDFs to download.")
    parser.add_argument("--indices",
                        help="Comma-separated row indices to fetch, e.g. '0,5,84'. "
                             "Default: all rows.")
    parser.add_argument("--limit", type=int,
                        help="Only the first N rows (after --indices).")
    parser.add_argument("--workers", type=int, default=4,
                        help="Concurrent downloads.")
    parser.add_argument("--timeout", type=float, default=60.0,
                        help="Per-request timeout in seconds.")
    parser.add_argument("--retries", type=int, default=4,
                        help="Attempts per file before giving up.")
    parser.add_argument("--force", action="store_true",
                        help="Re-download even if a valid PDF already exists.")
    parser.add_argument("--no-verify", action="store_true",
                        help="Skip the %%PDF content check (not recommended).")
    parser.add_argument("--no-openreview", action="store_true",
                        help="Skip the final OpenReview phase entirely.")
    parser.add_argument("--openreview-delay", type=float, default=3.0,
                        help="Seconds between requests in the OpenReview phase.")
    args = parser.parse_args(argv)

    if not os.path.exists(args.csv):
        sys.exit(f"ERROR: CSV not found: {args.csv}")
    rows = load_rows(args.csv)

    if args.indices:
        try:
            indices = [int(x) for x in args.indices.split(",") if x.strip() != ""]
        except ValueError:
            sys.exit("ERROR: --indices must be comma-separated integers.")
        bad = [i for i in indices if i < 0 or i >= len(rows)]
        if bad:
            sys.exit(f"ERROR: indices out of range 0..{len(rows) - 1}: {bad}")
    else:
        indices = list(range(len(rows)))
    if args.limit is not None:
        indices = indices[: args.limit]

    kinds = {"papers": ["paper"], "slides": ["slide"],
             "both": ["paper", "slide"]}[args.type]

    # Create output directories up front.
    for kind in kinds:
        os.makedirs(os.path.join(args.out, {"paper": "papers",
                                            "slide": "slides"}[kind]),
                    exist_ok=True)

    verify = not args.no_verify

    try:
        import download_openreview as openreview
    except ImportError:
        openreview = None
        print("WARNING: download_openreview.py not found; OpenReview papers "
              "(if any) will be attempted in the regular phase and may fail.")

    all_jobs = build_jobs(rows, kinds, indices, args.out)
    if openreview is not None and "paper" in kinds:
        regular_jobs = [j for j in all_jobs if not openreview.is_openreview(j[2])]
        openreview_jobs = openreview.select_openreview_jobs(rows, indices, args.out)
    else:
        regular_jobs, openreview_jobs = all_jobs, []

    grand_total = len(regular_jobs) + len(openreview_jobs)
    print(f"ArcBench downloader: {grand_total} file(s) to consider "
          f"({len(indices)} row(s), type={args.type}).")

    done = skipped = failed = 0
    # Combined failure log: (index, type, url, reason).
    failures: list[tuple[int, str, str, str]] = []

    # ---- Phase 1: parallel download of all non-OpenReview files ---------- #
    def worker(job):
        _index, _kind, url, dest = job
        name = os.path.basename(dest)
        if not url:
            return ("fail", job, "no URL in CSV")
        if not args.force and looks_like_pdf(dest):
            return ("skip", job, name)
        try:
            download_one(url, dest, timeout=args.timeout,
                         retries=args.retries, verify=verify)
            return ("ok", job, name)
        except DownloadError as err:
            return ("fail", job, str(err))

    if regular_jobs:
        print(f"\n-- Phase 1: {len(regular_jobs)} file(s) "
              f"via {args.workers} workers --")
        n = 0
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(worker, job) for job in regular_jobs]
            for fut in as_completed(futures):
                status, job, info = fut.result()
                index, kind, url, dest = job
                n += 1
                name = os.path.basename(dest)
                if status == "ok":
                    done += 1
                    print(f"[{n}/{len(regular_jobs)}] OK    {name}")
                elif status == "skip":
                    skipped += 1
                    print(f"[{n}/{len(regular_jobs)}] SKIP  {name} (already present)")
                else:
                    failed += 1
                    failures.append((index, kind, url, info))
                    print(f"[{n}/{len(regular_jobs)}] FAIL  {name}\n"
                          f"          {url}\n          -> {info}")

    # ---- Phase 2: serial download of OpenReview papers ------------------- #
    if openreview_jobs and not args.no_openreview:
        print(f"\n-- Phase 2: {len(openreview_jobs)} OpenReview paper(s), "
              f"serial, {args.openreview_delay}s between requests --")
        or_done, or_skipped, or_failed, or_failures = \
            openreview.download_openreview_jobs(
                openreview_jobs, delay=args.openreview_delay,
                timeout=args.timeout, retries=args.retries,
                verify=verify, force=args.force,
            )
        done += or_done
        skipped += or_skipped
        failed += or_failed
        failures.extend((idx, "paper", url, reason)
                        for idx, url, reason in or_failures)
    elif openreview_jobs:
        print(f"\nSkipping {len(openreview_jobs)} OpenReview paper(s) "
              f"(--no-openreview). Fetch them later with download_openreview.py.")

    # ---- Combined summary ------------------------------------------------ #
    print("\n" + "=" * 60)
    print(f"Downloaded: {done}   Skipped: {skipped}   Failed: {failed}")
    if failures:
        log_path = os.path.join(args.out, "download_failures.csv")
        with open(log_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["index", "type", "url", "reason"])
            w.writerows(failures)
        print(f"Failures written to: {log_path}")
        print("Re-run the script to retry just the failures (valid files are skipped).")
        return 1
    print("All requested PDFs are present. Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
