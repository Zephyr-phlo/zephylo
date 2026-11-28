"""Semantic figure/table filtering, section matching, and visual gap detection.

Implements ArcDeck's A9 (Image/Table Filter + Visual Gap Detector) cleanly so
downstream slide/poster blueprints bind the highest-relevance visual assets to
each section and assign programmatic visual elements whenever no figure matches.
"""

import json
import re
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from zephylo.pipeline.llm_client import LLMClient


STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "using",
    "into",
    "over",
    "show",
    "shows",
    "figure",
    "table",
    "results",
    "model",
    "paper",
    "section",
    "left",
    "right",
}


def _tokens(text: "str") -> "set[str]":
    """Return meaningful lowercase lexical tokens for fast semantic overlap."""
    return {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", text.casefold())
        if tok not in STOPWORDS
    }


def filter_assets(
    figures: "list[dict[str, Any]]", tables: "list[dict[str, Any]]"
) -> "dict[str, list[dict[str, Any]]]":
    """Filter low-quality figure crops and malformed tables before matching."""
    by_caption = {}
    for fig in figures:
        width = int(fig.get("width", 0))
        height = int(fig.get("height", 0))
        if not fig.get("quality_ok", width >= 140 and height >= 90):
            continue
        aspect = float(fig.get("aspect_ratio", width / max(1, height)))
        caption = str(fig.get("clean_caption") or fig.get("caption", "")).strip()
        if not 0.18 <= aspect <= 7.5 or not caption or caption.casefold() == "caption not identified":
            continue
        key = (fig.get("page"), caption.casefold())
        prior = by_caption.get(key)
        if prior is None or width * height > prior["width"] * prior["height"]:
            by_caption[key] = fig
    good_figures = list(by_caption.values())

    good_tables = [
        tbl
        for tbl in tables
        if len(tbl.get("headers", [])) >= 2 and len(tbl.get("rows", [])) >= 1
    ]
    return {"figures": good_figures, "tables": good_tables}


def recommend_visual_element(section: "dict[str, Any]") -> "str":
    """Choose the best ArcDeck programmatic visual element when a section lacks figures."""
    kind = str(section.get("kind", "other")).casefold()
    text = (str(section.get("title", "")) + " " + str(section.get("text", ""))).casefold()
    if kind == "abstract":
        return "banner_quote"
    if kind in ("experiments", "ablation"):
        if re.search(r"\d+(?:\.\d+)?\s*(?:%|×|x|ms|gb)", text):
            return "stats_callout"
        return "comparison"
    if kind == "method":
        if re.search(r"loop|iterat|cycle|feedback|repeat", text):
            return "cycle"
        if re.search(r"equation|theorem|softmax|loss|objective|formula", text):
            return "equation_highlight"
        return "process_flow"
    if kind in ("intro", "related"):
        if re.search(r"prior|baseline|unlike|whereas|versus|trade-off", text):
            return "split_panel"
        return "callout_cards"
    if kind == "limitations":
        return "before_after"
    if kind == "conclusion":
        return "stacked_list"
    if re.search(r"timeline|phase|stage|step", text):
        return "timeline"
    return "callout_cards"


def _score_asset(section: "dict[str, Any]", asset: "dict[str, Any]") -> "float":
    """Compute relevance score combining section affinity, page proximity, and lexical overlap."""
    score = 1.2 if asset.get("section_id") == section.get("id") else 0.0
    pages = section.get("pages", [])
    page = asset.get("page")
    if pages and page is not None:
        distance = min(abs(page - item) for item in pages)
        score += {0: 1.2, 1: 0.65, 2: 0.25}.get(distance, 0)
    caption = str(asset.get("clean_caption") or asset.get("caption", ""))
    body = section.get("text", "")
    title = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", section.get("title", ""))
    asset_tokens = _tokens(caption + " " + " ".join(asset.get("headers", [])))
    title_tokens = _tokens(title) - {"experiments", "abstract", "method", "limitations", "overview"}
    score += 4.0 * len(title_tokens & asset_tokens) / max(1, len(title_tokens))
    score += min(1.8, 2.5 * len(_tokens(body) & asset_tokens) / max(1, len(asset_tokens)))
    reference = re.match(r"(?i)(Figure|Table)\s+(\d+)", caption)
    ref_kind = r"fig(?:ure)?\.?" if reference and reference[1].casefold() == "figure" else "table"
    if reference and re.search(rf"\b{ref_kind}\s+{reference[2]}\b(?!:)", body, re.I):
        score += 3.5
    if "ablation" in caption.casefold():
        score += 3 if section.get("kind") == "ablation" else -3
    if int(section.get("word_count", 100)) < 35 and not reference:
        score -= 1.5
    if re.search(r"qualitative comparison|novel view synthesis|visualizations of .*estimation", caption, re.I):
        score += 1.5 if section.get("kind") == "experiments" else -1.5
    if "dynamic point tracking" in caption.casefold() and not {"tracking", "dynamic"} & title_tokens:
        score -= 1.5
    if asset.get("headers"):
        score += 2.0 if section.get("kind") in ("experiments", "ablation", "limitations") else -3.0
    if re.search(r"architecture|workflow|tiling", caption, re.I) and section.get("kind") == "method":
        score += 1.0
    return round(score, 3)


def match_assets_to_sections(
    sections: "list[dict[str, Any]]",
    figures: "list[dict[str, Any]]",
    tables: "list[dict[str, Any]]",
    *,
    client: "LLMClient | None" = None,
    out_path: "Path | None" = None,
) -> "list[dict[str, Any]]":
    """Bind filtered figures and tables to academic sections and flag visual gaps."""
    filtered = filter_assets(figures, tables)
    good_figs = filtered["figures"]
    good_tables = filtered["tables"]
    eligible = [section for section in sections if section.get("title") != "Abstract & Overview"]
    intro_present = any(section.get("kind") == "intro" for section in eligible)
    assignments: list[dict[str, Any]] = []

    def allocate(assets, capacity):
        pairs = [
            (_score_asset(section, asset) + (
                1.0 if intro_present and section.get("kind") == "intro"
                and re.match(r"(?i)^figure\s+1[.:]", str(asset.get("caption", ""))) else 0.0
            ), section["id"], asset["id"], asset)
            for section in eligible for asset in assets
        ]
        chosen = {}
        used = set()
        for score, section_id, asset_id, asset in sorted(pairs, key=lambda pair: pair[:3], reverse=True):
            if score < 2.0 or asset_id in used:
                continue
            bucket = chosen.setdefault(section_id, [])
            if len(bucket) < capacity:
                bucket.append({**asset, "match_score": score})
                used.add(asset_id)
        return chosen

    figures_by_section = allocate(good_figs, 2)
    tables_by_section = allocate(good_tables, 1)
    for section in sections:
        chosen_figs = figures_by_section.get(section["id"], [])
        if len(chosen_figs) > 1 and chosen_figs[1]["match_score"] < chosen_figs[0]["match_score"] * 0.60:
            chosen_figs = chosen_figs[:1]
        chosen_tables = tables_by_section.get(section["id"], [])
        has_visual = bool(chosen_figs or chosen_tables)
        recommended = None if has_visual else recommend_visual_element(section)
        assignments.append(
            {
                "section_id": section["id"],
                "section_title": section["title"],
                "section_kind": section["kind"],
                "matched_figures": [
                    {
                        "id": fig["id"],
                        "match_score": fig["match_score"],
                        "source_id": f"page_{fig['page']}",
                        "path": fig["path"],
                        "orientation": fig.get("orientation", "square"),
                        "aspect_ratio": fig.get("aspect_ratio", 1.0),
                        "caption": fig.get("clean_caption", fig.get("caption", "")),
                    }
                    for fig in chosen_figs
                ],
                "matched_tables": [
                    {
                        "id": tbl["id"],
                        "match_score": tbl["match_score"],
                        "source_id": f"page_{tbl['page']}",
                        "caption": tbl["caption"],
                        "row_count": tbl["row_count"],
                        "col_count": tbl["col_count"],
                    }
                    for tbl in chosen_tables
                ],
                "visual_gap": not has_visual,
                "recommended_visual_element": recommended,
            }
        )

    # Optional LLM refinement for unmatched sections when online
    if client is not None and not client.offline and assignments:
        gaps = [a for a in assignments if a["visual_gap"]]
        if gaps:
            prompt = (
                "You are ArcDeck's Image/Table Filter & Visual Gap Advisor. "
                "For each text-only academic section below, confirm or refine the best "
                "programmatic visual element from: "
                "[process_flow, cycle, comparison, stats_callout, timeline, hierarchy, "
                "matrix, radial, funnel, stacked_list, split_panel, before_after, "
                "callout_cards, pyramid, equation_highlight, icon_row, progress_bar, banner_quote]. "
                'Return JSON: {"recommendations": {"<section_id>": "<visual_element>"}}.\n'
                + json.dumps(
                    [
                        {
                            "section_id": g["section_id"],
                            "title": g["section_title"],
                            "kind": g["section_kind"],
                            "default": g["recommended_visual_element"],
                        }
                        for g in gaps[:8]
                    ],
                    ensure_ascii=False,
                )
            )
            allowed_elements = {
                "process_flow",
                "cycle",
                "comparison",
                "stats_callout",
                "timeline",
                "hierarchy",
                "matrix",
                "radial",
                "funnel",
                "stacked_list",
                "split_panel",
                "before_after",
                "callout_cards",
                "pyramid",
                "equation_highlight",
                "icon_row",
                "progress_bar",
                "banner_quote",
            }
            raw = client.complete_json(
                prompt, lambda: {"recommendations": {}}, role="design", timeout=45
            )
            recs = raw.get("recommendations", {}) if isinstance(raw, dict) else {}
            if isinstance(recs, dict):
                for item in assignments:
                    if item["visual_gap"]:
                        pick = str(recs.get(item["section_id"], "")).strip()
                        if pick in allowed_elements:
                            item["recommended_visual_element"] = pick

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(assignments, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return assignments
