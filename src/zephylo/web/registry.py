"""Discover local runs and explicitly registered external evidence roots."""

from typing import Any
import json
import os
import struct
from pathlib import Path
from urllib.parse import quote

from zephylo.contracts.blueprint import normalize_arcdeck_fields

# === Registered evidence roots ===
ROOT = Path(__file__).resolve().parents[3]
EXTERNAL = ROOT.parent / "refs_2026"


# === Run discovery and file access ===
def read(path: "Path") -> "Any":
    """Read JSON or text evidence, returning None for unreadable files."""
    try:
        text = path.read_text(encoding="utf-8")
        return (
            json.loads(text)
            if path.suffix == ".json" or text.lstrip().startswith(("[", "{"))
            else text
        )
    except (OSError, ValueError, UnicodeError):
        return None


def runs() -> "dict[str, dict[str, Any]]":
    """Discover local runs and explicitly registered external workspaces."""
    result = {}
    for file_path in sorted((ROOT / "runs").glob("*")):
        if file_path.is_dir():
            metadata = read(file_path / "narrative/metadata.json") or {}
            outline_v3 = read(file_path / "outline.json") or {}
            extracted_v3 = read(file_path / "extracted_v3.json") or {}
            status = read(file_path / "status.json") or {}
            raw_fname = status.get("filename") or extracted_v3.get("filename") or ""
            fname_stem = Path(raw_fname).stem if raw_fname else ""
            title = (
                outline_v3.get("title")
                or extracted_v3.get("title")
                or metadata.get("title")
                or fname_stem
                or file_path.name.replace("_", " ")
            )
            result[file_path.name] = {
                "id": file_path.name,
                "title": title,
                "accent": "#0F766E",
                "roots": {"run": file_path},
            }
    if "icml2025_steering_plm" in result:
        result["icml2025_steering_plm"]["title"] = "Steering Protein Language Models"
    return result


def updated_at(run: "dict[str, Any]") -> float:
    """Newest mtime of a run's status file, falling back to its directory."""
    root = run["roots"]["run"]
    status = root / "status.json"
    try:
        return status.stat().st_mtime if status.is_file() else root.stat().st_mtime
    except OSError:
        return 0.0


def recover_orphaned() -> "list[str]":
    """Mark runs left queued/running by a previous server process as failed.

    Pipeline workers are in-process daemon threads, so a queued/running status
    on server start can only be a leftover from a process that is gone; without
    this the Studio UI polls that run forever.
    """
    recovered: list[str] = []
    for rid, run in runs().items():
        status_path = run["roots"]["run"] / "status.json"
        status = read(status_path)
        if isinstance(status, dict) and status.get("status") in ("queued", "running"):
            try:
                original = status_path.stat()
            except OSError:
                original = None
            status_path.write_text(
                json.dumps(
                    {**status, "stage": "failed", "status": "failed",
                     "error": "interrupted: server restarted before this run finished"},
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            if original is not None:
                # Preserve the original mtime so the sidebar keeps its newest-first
                # ordering (a healed stale run must not jump to the top).
                os.utime(status_path, (original.st_atime, original.st_mtime))
            recovered.append(rid)
    return recovered


def url(run: "dict[str, Any]", alias: "str", path: "Path") -> "str":
    """Build an escaped file URL within a registered run root."""
    return (
        "/files/"
        + quote(run["id"])
        + "/"
        + alias
        + "/"
        + quote(path.relative_to(run["roots"][alias]).as_posix())
    )


def inventory(run: "dict[str, Any]") -> "list[tuple[str, Path]]":
    """List visible files beneath the registered evidence roots."""
    return [
        (alias, file_path)
        for alias, root in run["roots"].items()
        for file_path in sorted(root.rglob("*"))
        if file_path.is_file()
        and not any(
            part.startswith(".") or part == "__pycache__"
            for part in file_path.relative_to(root).parts
        )
    ]


def public(run: "dict[str, Any]") -> "dict[str, Any]":
    """Summarize a run without exposing filesystem roots."""
    files = inventory(run)
    modes = [
        any(file_path.suffix == ext and token in str(file_path) for alias, file_path in files)
        for token, ext in [
            ("slide", ".html"),
            ("poster", ".png"),
            ("web", ".html"),
            ("video", ".mp4"),
        ]
    ]
    status = read(run["roots"]["run"] / "status.json")
    return {key: value for key, value in run.items() if key != "roots"} | {
        "complete": all(modes) and (not status or status.get("status") == "complete"),
        "status": status,
        "modalities": sum(modes),
    }


# === Legacy discourse normalization ===
def normalized_rst(run: "dict[str, Any]", raw: "dict[str, Any] | None") -> "dict[str, Any]":
    """Normalize native or legacy discourse trees for Studio display."""
    if raw and isinstance(raw.get("root"), dict):
        return raw["root"]
    sections = []
    root = run["roots"].get("source")
    if root:
        for key, meta in (raw or {}).items():
            spec = read(root / "rst" / key / "section_tree.json") or {}
            paragraphs = read(root / "rst" / key / "paragraphs.json") or {}

            def expand(
                ref: "str", role: "str" = "nucleus", seen: "frozenset[str]" = frozenset()
            ) -> "dict[str, Any]":
                """Expand a legacy discourse reference while detecting cycles."""
                if ref in seen:
                    return {"id": ref, "text": "Cycle in source tree"}
                group = spec.get("groups", {}).get(ref)
                if not group:
                    return {"id": ref, "title": ref, "role": role, "text": paragraphs.get(ref, "")}
                children = []
                for field in ("nucleus", "satellite", "left", "right"):
                    if field in group:
                        children.append(
                            expand(
                                group[field],
                                "satellite" if field == "satellite" else "nucleus",
                                seen | {ref},
                            )
                        )
                return {
                    "id": ref,
                    "role": role,
                    "relation": group.get("relation"),
                    "children": children,
                }

            sections.append(
                {
                    "id": key,
                    "title": meta.get("title", key),
                    "role": "nucleus",
                    "relation": "joint",
                    "children": [expand(spec["root"])] if spec.get("root") else [],
                }
            )
    return {"title": "Paper", "role": "nucleus", "children": sections}


# === Studio evidence projection ===
def nodes(run: "dict[str, Any]") -> "dict[str, Any]":
    """Collect source, design, spatial, repair, and deliverable records."""
    status = read(run["roots"]["run"] / "status.json")
    files = inventory(run)
    records = []
    for alias, file_path in files:
        if file_path.suffix in (".json", ".md", ".log"):
            records.append(
                {
                    "path": f'{alias}/{file_path.relative_to(run["roots"][alias])}',
                    "url": url(run, alias, file_path),
                    "content": read(file_path),
                }
            )

    def first(names: "list[str]") -> "dict[str, Any] | None":
        """Find the first evidence record matching a requested suffix."""
        return next(
            (
                record
                for filename in names
                for record in records
                if record["path"].endswith(filename)
            ),
            None,
        )

    figures = []
    metadata = read(run["roots"]["run"] / "narrative/metadata.json") or {}
    figure_meta = {
        Path(figure["path"]).name: figure
        for figure in metadata.get("figures", [])
        if isinstance(figure, dict) and "path" in figure
    }
    for root_alias, file_path in files:
        if file_path.suffix == ".png" and (
            "figures" in file_path.parts or "images" in file_path.parts
        ):
            try:
                with file_path.open("rb") as image_stream:
                    header = image_stream.read(24)
                width, height = struct.unpack(">II", header[16:24])
                figures.append(
                    {
                        "caption": figure_meta.get(file_path.name, {}).get(
                            "caption", "Caption not recorded"
                        ),
                        "name": file_path.name,
                        "url": url(run, root_alias, file_path),
                        "width": width,
                        "height": height,
                        "ratio": round(width / height, 3),
                    }
                )
            except (OSError, struct.error, ZeroDivisionError):
                pass
    slides = [
        url(run, alias, file_path)
        for alias, file_path in files
        if alias == "run"
        and file_path.parent.name in ("slides", "slide_code")
        and file_path.name.startswith("slide_")
        and file_path.suffix == ".html"
    ]

    def asset(names: "list[str]") -> "str | None":
        """Find a deliverable URL matching a requested filename."""
        return next(
            (
                url(run, alias, file_path)
                for filename in names
                for alias, file_path in files
                if str(file_path).endswith(filename)
            ),
            None,
        )

    paper = first(["paper_full.md", "markdown.md"])
    blueprint = first(["/slides/deck_blueprint.json"])
    if blueprint and isinstance(blueprint["content"], dict):
        content = blueprint["content"]
        intent = content.get("intent")
        appearance = intent.get("appearance") if isinstance(intent, dict) else None
        if isinstance(appearance, dict):
            blueprint = {**blueprint, "content": {
                **content,
                "intent": {**intent, "appearance": normalize_arcdeck_fields(appearance)},
            }}
    return {
        "status": status,
        "run": public(run),
        "source": {
            "metadata": metadata,
            "paper": paper,
            "figures": figures,
            "words": len(str((paper or {}).get("content", "")).split()),
            "pages": sum(
                file_path.name.startswith("page_") and file_path.suffix == ".txt"
                for alias, file_path in files
            )
            or None,
            "tables": [
                record
                for record in records
                if "table" in record["path"] or "quantitative_anchor" in record["path"]
            ],
        },
        "commitment_contract": first(["/narrative/commitments.json"]),
        "section_rst": first(["/narrative/section_rst.json"]),
        "deck_outline": first(["/narrative/deck_outline.json"]),
        "deck_blueprint": blueprint,
        "issues_report": first(["/spatial/issues_report.json"]),
        "unified_repairs": first(["/spatial/repair_trace.json"]),
        "commitments": first(["commitments.md"]),
        "rst": first(["rst_tree.json", "rst/results.json"]),
        "rst_normalized": normalized_rst(
            run, (first(["rst_tree.json", "rst/results.json"]) or {}).get("content")
        ),
        "design": [
            record
            for record in records
            if any(
                token in record["path"]
                for token in ("theme.json", "design", "plan.json", "blueprint")
            )
        ],
        "spatial": [
            record
            for record in records
            if any(
                token in record["path"]
                for token in ("final.json", "spatial_metrics", "spatial_final", "episode_trace")
            )
        ],
        "repairs": [
            record
            for record in records
            if any(
                token in record["path"]
                for token in ("repair_trace", "poster_repairs", "refinement_log")
            )
        ],
        "files": [
            {
                "path": f'{alias}/{file_path.relative_to(run["roots"][alias])}',
                "url": url(run, alias, file_path),
                "bytes": file_path.stat().st_size,
            }
            for alias, file_path in files
        ],
        "records": records,
        "brain_calls": first(["brain_calls.json"]),
        "extracted_v3": first(["run/extracted_v3.json", "extracted_v3.json"]),
        "logic_graph": first(["run/logic_graph.json", "logic_graph.json"]),
        "content_plan": first(["run/content_plan.json", "content_plan.json"]),
        "outline_v3": first(["run/outline.json"]),
        "outline_trace": first(["run/outline_trace.json", "outline_trace.json"]),
        "v3_timeline": first(["v3_timeline.json"]),
        "inspect_trace": first(["inspect_trace.json"]),
        "poster_inspect": first(["poster/poster_inspect.json", "poster_inspect.json"]),
        "poster_exemplar": first(["run/poster/exemplar_match.json", "poster/exemplar_match.json"]),
        "screen_speech_stats": first(["screen_speech_stats.json"]),
        "is_v3": bool(
            first(["extracted_v3.json", "logic_graph.json", "content_plan.json", "run/outline.json", "v3_timeline.json"])
            or (status and status.get("pipeline") == "v3")
        ),
        "deliverables": {
            "slides": slides,
            "pptx": asset(["presentation.pptx"]),
            "poster": asset(["poster_4k.png", "poster_redeck.png"]),
            "web": asset(["web/index.html", "web_vggt/index.html"]),
            "video": asset(["presentation.mp4"]),
            "subtitles": asset(["presentation.srt"]),
        },
    }


def rsi() -> "dict[str, Any]":
    """Return the current evidence-backed evolution dashboard."""
    from zephylo.rsi.gepa_evolver import ZephyloRSI

    return ZephyloRSI(ROOT / "data/rsi").dashboard()
