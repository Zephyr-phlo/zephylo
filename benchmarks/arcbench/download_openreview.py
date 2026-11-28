#!/usr/bin/env python3
"""
Download the ArcBench papers whose source is OpenReview.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from urllib.parse import urlparse

# Reuse the shared download machinery from the main script. (download_pdfs does
# NOT import this module at top level, so there is no circular import.)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from download_pdfs import (  # noqa: E402
    DownloadError,
    download_one,
    load_rows,
    looks_like_pdf,
    target_filename,
)

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def is_openreview(url: str) -> bool:
    """True if the URL is hosted on OpenReview."""
    host = urlparse(url).netloc.lower()
    return host == "openreview.net" or host.endswith(".openreview.net")


def select_openreview_jobs(rows, indices, out_dir):
    """Return [(index, url, dest)] for the OpenReview-hosted papers in ``indices``.

    Only paper URLs are considered (slide decks are never on OpenReview).
    """
    papers_dir = os.path.join(out_dir, "papers")
    jobs = []
    for i in indices:
        row = rows[i]
        url = (row.get("Paper PDF URL") or "").strip()
        if is_openreview(url):
            dest = os.path.join(papers_dir, target_filename("paper", i, row))
            jobs.append((i, url, dest))
    return jobs


def download_openreview_jobs(jobs, *, delay=3.0, timeout=60.0, retries=4,
                             verify=True, force=False):
    """Fetch OpenReview jobs serially with a browser UA and a delay between hits.

    ``jobs`` is a list of (index, url, dest). Returns
    (done, skipped, failed, failures) where failures is [(index, url, reason)].
    Progress is printed as it goes.
    """
    done = skipped = failed = 0
    failures = []
    total = len(jobs)
    if total:
        os.makedirs(os.path.dirname(jobs[0][2]), exist_ok=True)

    for n, (index, url, dest) in enumerate(jobs, start=1):
        name = os.path.basename(dest)
        if not force and looks_like_pdf(dest):
            skipped += 1
            print(f"[{n}/{total}] SKIP  {name} (already present)")
            continue
        try:
            download_one(url, dest, timeout=timeout, retries=retries,
                         verify=verify, user_agent=BROWSER_USER_AGENT)
            done += 1
            print(f"[{n}/{total}] OK    {name}")
        except DownloadError as err:
            failed += 1
            failures.append((index, url, str(err)))
            print(f"[{n}/{total}] FAIL  {name}\n          {url}\n          -> {err}")

        # Be gentle with OpenReview: pause between requests, but not after the
        # last one.
        if n < total:
            time.sleep(delay)

    return done, skipped, failed, failures


def main(argv=None) -> int:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="Download only the OpenReview-hosted ArcBench papers "
                    "(browser User-Agent; one request at a time).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--csv", default=os.path.join(script_dir, "benchmark.csv"),
                        help="Path to benchmark.csv.")
    parser.add_argument("--out", default=script_dir,
                        help="Output root; the papers/ folder is created here.")
    parser.add_argument("--delay", type=float, default=3.0,
                        help="Seconds to wait between requests (be polite).")
    parser.add_argument("--timeout", type=float, default=60.0,
                        help="Per-request timeout in seconds.")
    parser.add_argument("--retries", type=int, default=4,
                        help="Attempts per file before giving up.")
    parser.add_argument("--force", action="store_true",
                        help="Re-download even if a valid PDF already exists.")
    parser.add_argument("--no-verify", action="store_true",
                        help="Skip the %%PDF content check (not recommended).")
    args = parser.parse_args(argv)

    if not os.path.exists(args.csv):
        sys.exit(f"ERROR: CSV not found: {args.csv}")
    rows = load_rows(args.csv)

    jobs = select_openreview_jobs(rows, range(len(rows)), args.out)
    if not jobs:
        print("No OpenReview papers found in the CSV -- nothing to do.")
        return 0

    print(f"OpenReview downloader: {len(jobs)} paper(s) to fetch "
          f"(browser User-Agent, serial, {args.delay}s between requests).")
    done, skipped, failed, failures = download_openreview_jobs(
        jobs, delay=args.delay, timeout=args.timeout, retries=args.retries,
        verify=not args.no_verify, force=args.force,
    )

    print("\n" + "=" * 60)
    print(f"Downloaded: {done}   Skipped: {skipped}   Failed: {failed}")
    if failures:
        log_path = os.path.join(args.out, "download_failures_openreview.csv")
        with open(log_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["index", "url", "reason"])
            w.writerows(failures)
        print(f"Failures written to: {log_path}")
        print("Tip: OpenReview rate-limits hard. Wait a few minutes and re-run "
              "(or raise --delay); already-downloaded files are skipped.")
        return 1
    print("All OpenReview papers are present. Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
