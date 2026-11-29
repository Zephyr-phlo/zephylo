"""Top-venue benchmark corpus indexer for per-space evolution frameworks.

Read-only index over ``paper2x/data/{pptx,poster,web,video}_corpus`` plus
local sample papers and Zephylo runs, so each medium space can benchmark our
3-layer outputs against curated top-venue ground-truth references.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zephylo.exemplars.hub import PAPER2X_DATA

CORPUS_DIR_MAP: dict[str, str] = {
    "slide": "pptx_corpus",
    "poster": "poster_corpus",
    "web": "web_corpus",
    "video": "video_corpus",
}


class CorpusBenchmarkIndex:
    """Read-only view of top-venue reference exemplars per medium space."""

    def __init__(self, p2x_root: Path | None = None, repo_root: Path | None = None) -> None:
        self.p2x_root = Path(p2x_root) if p2x_root else PAPER2X_DATA
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]

    def list_exemplars(self, space: str, limit: int = 20) -> list[dict[str, Any]]:
        """Return structured metadata + preview paths for top-venue exemplars in ``space``."""
        folder = CORPUS_DIR_MAP.get(space)
        if not folder or not self.p2x_root:
            return []
        base = self.p2x_root / folder
        if not base.is_dir():
            return []
        manifest_path = base / "manifest.json"
        items: list[dict[str, Any]] = []
        if manifest_path.is_file():
            try:
                raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                rows = raw if isinstance(raw, list) else raw.get("items", raw.get("entries", raw.get("records", [])))
                if isinstance(rows, list):
                    for idx, row in enumerate(rows[:limit]):
                        if isinstance(row, dict):
                            items.append(
                                {
                                    "id": str(row.get("id") or row.get("slug") or f"{space}_{idx+1}"),
                                    "title": str(row.get("title") or row.get("name") or row.get("id") or ""),
                                    "venue": str(row.get("venue") or row.get("conference") or ""),
                                    "preview_path": self._resolve_preview(base, row),
                                    "raw": row,
                                }
                            )
            except (OSError, ValueError):
                pass
        if not items:
            # Fallback: scan image previews directly from corpus subdirectories
            for sub in ("full_posters", "decks", "pages", "thumbs", "frames"):
                sdir = base / sub
                if sdir.is_dir():
                    for p in sorted(sdir.rglob("*.png"))[:limit]:
                        items.append(
                            {
                                "id": p.stem,
                                "title": p.stem.replace("-", " ").replace("_", " "),
                                "venue": p.stem.split("-")[0].upper() if "-" in p.stem else "",
                                "preview_path": str(p),
                                "raw": {},
                            }
                        )
                    if items:
                        break
        return items

    def _resolve_preview(self, base: Path, row: dict[str, Any]) -> str:
        for key in ("preview", "image", "png", "thumb", "thumbnail", "path", "file"):
            val = row.get(key)
            if isinstance(val, str) and val.strip():
                cand = base / val
                if cand.is_file():
                    return str(cand)
        return ""

    def list_local_runs(self) -> list[dict[str, Any]]:
        """List completed Zephylo runs available for benchmark comparison."""
        runs_dir = self.repo_root / "runs"
        if not runs_dir.is_dir():
            return []
        found: list[dict[str, Any]] = []
        for d in sorted(runs_dir.iterdir()):
            if not d.is_dir():
                continue
            has_logic = (d / "logic_graph.json").is_file()
            has_plan = (d / "content_plan.json").is_file()
            if has_logic or has_plan:
                found.append(
                    {
                        "run_id": d.name,
                        "path": str(d),
                        "has_logic_graph": has_logic,
                        "has_content_plan": has_plan,
                    }
                )
        return found

    def summary(self, space: str) -> dict[str, Any]:
        exemplars = self.list_exemplars(space, limit=50)
        return {
            "space": space,
            "corpus_dir": str(self.p2x_root / CORPUS_DIR_MAP[space]) if self.p2x_root and space in CORPUS_DIR_MAP else "",
            "exemplar_count": len(exemplars),
            "sample_ids": [e["id"] for e in exemplars[:5]],
            "local_runs_ready": len(self.list_local_runs()),
        }
