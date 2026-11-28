"""Fresh, isolated paper benchmark runs and report generation."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from statistics import median
import subprocess
from time import monotonic

from PIL import Image, ImageDraw

from zephylo.rsi.gepa_evolver import save
from zephylo.web.registry import read


def contact_sheet(paths, destination):
    """Put the actual Chromium screenshots in page order on one contact sheet."""
    if not paths:
        return None
    width, height = 480, 290
    sheet = Image.new("RGB", (width * 3, height * ((len(paths) + 2) // 3)), "#18212d")
    draw = ImageDraw.Draw(sheet)
    for index, path in enumerate(paths):
        x, y = index % 3 * width, index // 3 * height
        with Image.open(path) as image:
            image.thumbnail((width - 12, height - 20))
            sheet.paste(image, (x + 6, y + 17))
        draw.text((x + 6, y + 2), path.stem, fill="white")
    sheet.save(destination)
    return str(destination)


def select_papers(root, split, names=None, limit=None):
    splits = ("train", "val") if split == "all" else (split,)
    papers = [(group, path) for group in splits for path in sorted((root / group).glob("*.pdf"))]
    if names:
        wanted = {name.strip() for name in names.split(",") if name.strip()}
        papers = [(group, path) for group, path in papers if {path.stem, path.name} & wanted]
        missing = wanted - {name for _, path in papers for name in (path.stem, path.name)}
        if missing:
            raise ValueError(f"Unknown benchmark papers: {', '.join(sorted(missing))}")
    if limit is not None and limit <= 0:
        raise ValueError("--limit must be positive")
    if not papers:
        raise ValueError("No benchmark PDFs selected")
    return papers[:limit]


def _evaluate_one(task):
    from zephylo.pipeline.runner import run_paper_pipeline

    split, pdf, destination, offline = task
    started = monotonic()
    row = {"paper": pdf.stem, "split": split, "pdf": str(pdf),
           "sha256": sha256(pdf.read_bytes()).hexdigest(), "run": str(destination)}
    try:
        run_paper_pipeline(pdf, destination, offline=offline, rsi_store_dir=destination / "isolated_rsi")
        row["pipeline_status"] = (read(destination / "status.json") or {}).get("status")
        if row["pipeline_status"] != "complete":
            row["failure_reason"] = f"Pipeline returned {row['pipeline_status']}"
    except Exception as exc:
        row["failure_reason"] = f"{type(exc).__name__}: {exc}"
    if (destination / "checkpoint_provenance.json").exists():
        row["failure_reason"] = "Checkpoint provenance present in fresh evaluation"
    summary = read(destination / "run_summary.json") or {}
    outline = read(destination / "narrative/deck_outline.json") or {}
    rounds = outline.get("refinement_rounds") or []
    if rounds:
        judge = rounds[-1].get("judge") or {}
        row["narrative"] = {"passed": outline.get("passed"), "rounds": len(rounds), "score": judge.get("score"),
                            "must_fix": judge.get("must_fix", [])}
        if row.get("failure_reason") and not outline.get("passed"):
            issues = [item["issue"] for item in judge.get("must_fix", []) if item.get("severity") == "high"]
            if issues:
                row["failure_reason"] += " | A8: " + " / ".join(issues)
    row.update(elapsed_seconds=round(monotonic() - started, 3), calls=summary.get("calls", 0),
               fallbacks=summary.get("fallbacks", 0), fallback_reasons=summary.get("fallback_reasons", {}))
    try:
        row["contact_sheet"] = contact_sheet(sorted((destination / "slides/png").glob("slide_*.png")),
                                             destination / "contact.png")
    except Exception as exc:
        row.setdefault("failure_reason", f"Contact sheet: {type(exc).__name__}: {exc}")
    row["score"] = None
    try:
        from zephylo.evaluation.probes import measure_deck

        quality = measure_deck(destination)
        save(destination / "rendered_quality.json", quality)
        row.update(score=quality["overall"], dimensions=quality["dimensions"],
                   blockers=quality["blockers"],
                   leading_issues=[f"{kind} ×{count}" for kind, count in Counter(
                       issue["kind"] for issue in quality["issues"]).most_common(4)])
        if quality["blockers"]:
            row["failure_reason"] = "; ".join(filter(None, (
                row.get("failure_reason"), f"{quality['blockers']} rendered blockers")))
    except Exception as exc:
        row.setdefault("failure_reason", f"Scoring: {type(exc).__name__}: {exc}")
    row["failed"] = bool(row.get("failure_reason"))
    return row


def write_report(out, report):
    rows = report["papers"]
    scored = sorted((row for row in rows if row["score"] is not None), key=lambda row: row["score"])
    report["summary"] = {
        "processed": len(rows), "failed": sum(row["failed"] for row in rows),
        "failure_rate": sum(row["failed"] for row in rows) / len(rows) if rows else None,
        "score_median": median([row["score"] for row in scored]) if scored else None,
        "worst_three": [{"paper": row["paper"], "score": row["score"],
                         "issues": row.get("leading_issues", [])} for row in scored[:3]],
        **{key: {"median": median([row[key] for row in rows]), "max": max(row[key] for row in rows)}
           for key in ("elapsed_seconds", "calls") if rows},
    }
    save(out / "report.json", report)
    summary = report["summary"]
    lines = ["# Zephylo benchmark", "", f"Split **{report['split']}**, processed **{len(rows)}/{report['selected']}**. "
             f"Fresh run, cache disabled, mode **{report['mode']}**.", "",
             "| Paper | Split | Score | Seconds | Calls | Fallbacks | Result | Contact sheet |",
             "|---|---|---:|---:|---:|---:|---|---|"]
    for row in rows:
        contact = f"[PNG]({Path(row['contact_sheet']).relative_to(out)})" if row.get("contact_sheet") else "—"
        failure = str(row.get("failure_reason", "complete")).replace("|", "/").replace("\n", " ")
        lines.append(f"| {row['paper']} | {row['split']} | {row['score']} | {row['elapsed_seconds']} | "
                     f"{row['calls']} | {row['fallbacks']} | {failure} | {contact} |")
    lines += ["", f"Failure rate: {summary['failure_rate']:.1%}" if rows else "No completed jobs", "",
              f"Score median: {summary['score_median']}", "", "## Worst scores", ""]
    for row in summary["worst_three"]:
        lines.append(f"- {row['paper']}: {row['score']}. " + ", ".join(row["issues"]))
    for key in ("elapsed_seconds", "calls"):
        lines.append(f"- {key}: {summary.get(key, {})}")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate(root, out, split, names=None, limit=None, jobs=1, offline=False):
    papers = select_papers(root, split, names, limit)
    if jobs <= 0:
        raise ValueError("--jobs must be positive")
    out = out.resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Evaluation output must be empty")
    out.mkdir(parents=True, exist_ok=True)
    tasks = [(group, pdf, out / group / pdf.stem, offline) for group, pdf in papers]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
    report = {"split": split, "selected": len(tasks), "cache": "disabled",
              "mode": "offline" if offline else "configured online", "papers": [],
              "dataset": dict(Counter(group for group, _ in papers)),
              "source_revision": revision.stdout.strip() if revision.returncode == 0 else None,
              "workers": jobs}
    write_report(out, report)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        from concurrent.futures import as_completed

        futures = {pool.submit(_evaluate_one, task): task for task in tasks}
        for future in as_completed(futures):
            group, pdf, directory, _ = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                row = {"paper": pdf.stem, "split": group, "run": str(directory), "score": None,
                       "elapsed_seconds": 0, "calls": 0, "fallbacks": 0, "failed": True,
                       "failure_reason": f"Worker: {type(exc).__name__}: {exc}"}
            report["papers"].append(row)
            report["papers"].sort(key=lambda item: (item["split"], item["paper"]))
            write_report(out, report)
            print(f"{len(report['papers'])}/{len(tasks)} {row['paper']}: {row['score']}", flush=True)
    return report
