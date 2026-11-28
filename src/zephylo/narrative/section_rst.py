"""Section-level RST discourse parser (ArcDeck A4) with offline and LLM modes.

Parses each extracted academic section into a structured Nucleus/Satellite tree
preserving section boundaries, quantitative claims, and failure boundaries.
"""

import json
import re
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from zephylo.pipeline.llm_client import LLMClient


def _deterministic_section_tree(section: "dict[str, Any]") -> "dict[str, Any]":
    """Build a clean deterministic Nucleus/Satellite RST tree for one section."""
    text = " ".join(str(section.get("text", "")).split())
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", text)
        if len(s.split()) >= 7
    ]
    nucleus = sentences[0] if sentences else text[:220]
    satellites: list[dict[str, Any]] = []
    for idx, sent in enumerate(sentences[1:6], start=1):
        lower = sent.casefold()
        if re.search(r"limit|fail|future|however|constrain|trade.?off", lower):
            relation = "limitation"
        elif re.search(r"\d+(?:\.\d+)?\s*(?:%|×|x|ms|gb)|outperform|improv|baseline|speedup", lower):
            relation = "evidence"
        elif re.search(r"unlike|contrast|whereas|compared|prior", lower):
            relation = "contrast"
        else:
            relation = "elaboration"
        satellites.append(
            {
                "id": f"{section['id']}_sat_{idx}",
                "role": "satellite",
                "relation": relation,
                "text": " ".join(sent.split()[:42]),
                "source_ids": list(section.get("source_ids", []))[:2],
            }
        )
    return {
        "section_id": section["id"],
        "section_title": section["title"],
        "section_kind": section.get("kind", "other"),
        "source_ids": list(section.get("source_ids", [])),
        "nucleus": " ".join(nucleus.split()[:45]),
        "satellites": satellites,
    }


def parse_sections_rst(
    sections: "list[dict[str, Any]]",
    *,
    client: "LLMClient | None" = None,
    out_path: "Path | None" = None,
) -> "list[dict[str, Any]]":
    """Parse major academic sections into per-section RST discourse trees."""
    major = [s for s in sections if int(s.get("word_count", 0)) >= 35][:10]
    if not major:
        major = sections[:6]

    baseline = [_deterministic_section_tree(sec) for sec in major]
    result = baseline

    if client is not None and not client.offline and major:
        compact_sections = [
            {
                "section_id": sec["id"],
                "title": sec["title"],
                "kind": sec.get("kind", "other"),
                "source_ids": sec.get("source_ids", [])[:3],
                "excerpt": str(sec.get("text", ""))[:900],
            }
            for sec in major[:8]
        ]
        prompt = (
            "You are ArcDeck's Section Discourse Parser (A4). "
            "For each academic section below, extract ONE crisp nucleus claim (<=35 words) "
            "and 2 to 4 satellites with relation in ['evidence', 'elaboration', 'contrast', 'limitation']. "
            "Preserve exact numbers from the excerpt; never fabricate metrics. "
            'Return JSON: {"trees": [{"section_id": "...", "section_title": "...", '
            '"section_kind": "...", "source_ids": ["page_1"], "nucleus": "...", '
            '"satellites": [{"id": "...", "role": "satellite", "relation": "evidence", '
            '"text": "...", "source_ids": ["page_1"]}]}]}.\n'
            + json.dumps(compact_sections, ensure_ascii=False)
        )
        raw = client.complete_json(
            prompt, lambda: {"trees": baseline}, role="narrative", timeout=75
        )
        trees = raw.get("trees") if isinstance(raw, dict) else None
        if isinstance(trees, list) and len(trees) >= max(2, len(compact_sections) // 2):
            by_id = {sec["id"]: sec for sec in major}
            validated: list[dict[str, Any]] = []
            for item in trees:
                if not isinstance(item, dict):
                    continue
                sid = str(item.get("section_id", ""))
                if sid not in by_id or not str(item.get("nucleus", "")).strip():
                    continue
                sec = by_id[sid]
                sats = []
                for idx, sat in enumerate(item.get("satellites", [])[:4], start=1):
                    if isinstance(sat, dict) and str(sat.get("text", "")).strip():
                        rel = str(sat.get("relation", "elaboration")).lower()
                        if rel not in ("evidence", "elaboration", "contrast", "limitation"):
                            rel = "elaboration"
                        sats.append(
                            {
                                "id": str(sat.get("id") or f"{sid}_sat_{idx}"),
                                "role": "satellite",
                                "relation": rel,
                                "text": str(sat["text"]).strip()[:280],
                                "source_ids": list(sec.get("source_ids", []))[:2],
                            }
                        )
                validated.append(
                    {
                        "section_id": sid,
                        "section_title": sec["title"],
                        "section_kind": sec.get("kind", "other"),
                        "source_ids": list(sec.get("source_ids", [])),
                        "nucleus": str(item["nucleus"]).strip()[:280],
                        "satellites": sats,
                    }
                )
            if validated:
                result = validated

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result
