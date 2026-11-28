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
    good_figures: list[dict[str, Any]] = []
    seen_captions: set[str] = set()
    for fig in figures:
        width = int(fig.get("width", 0))
        height = int(fig.get("height", 0))
        if not fig.get("quality_ok", width >= 140 and height >= 90):
            continue
        aspect = float(fig.get("aspect_ratio", width / max(1, height)))
        if aspect > 7.5 or aspect < 0.18:
            continue
        cap_key = (
            fig.get("page"),
            str(fig.get("clean_caption") or fig.get("caption", "")).strip().casefold()[:80],
        )
        if cap_key[1] != "caption not identified" and cap_key in seen_captions:
            continue
        seen_captions.add(cap_key)
        good_figures.append(fig)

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
    score = 0.0
    if asset.get("section_id") == section.get("id"):
        score += 3.0
    sec_pages = set(section.get("pages", []))
    asset_page = asset.get("page")
    if asset_page in sec_pages:
        score += 1.5
    elif sec_pages and asset_page is not None:
        distance = min(abs(asset_page - p) for p in sec_pages)
        if distance == 1:
            score += 0.6

    sec_tokens = _tokens(section.get("title", "") + " " + section.get("text", "")[:1200])
    asset_text = " ".join(
        [
            str(asset.get("clean_caption") or asset.get("caption", "")),
            " ".join(asset.get("headers", [])),
        ]
    )
    asset_tokens = _tokens(asset_text)
    if sec_tokens and asset_tokens:
        overlap = len(sec_tokens & asset_tokens)
        score += min(4.0, overlap * 0.65)
    if str(asset.get("caption", "")).strip().lower() != "caption not identified":
        score += 0.4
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
    used_figs: set[str] = set()
    used_tables: set[str] = set()
    assignments: list[dict[str, Any]] = []

    for section in sections:
        ranked_figs = sorted(
            (
                (_score_asset(section, fig), fig)
                for fig in good_figs
                if fig["id"] not in used_figs
            ),
            key=lambda item: item[0],
            reverse=True,
        )
        ranked_tables = sorted(
            (
                (_score_asset(section, tbl), tbl)
                for tbl in good_tables
                if tbl["id"] not in used_tables
            ),
            key=lambda item: item[0],
            reverse=True,
        )

        chosen_figs = [fig for score, fig in ranked_figs[:2] if score >= 2.2]
        chosen_tables = [tbl for score, tbl in ranked_tables[:1] if score >= 2.0]
        for fig in chosen_figs:
            used_figs.add(fig["id"])
        for tbl in chosen_tables:
            used_tables.add(tbl["id"])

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
