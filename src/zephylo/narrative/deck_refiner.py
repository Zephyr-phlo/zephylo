"""Multi-slide Deck Planner + Narrative Critic -> Reviser -> Judge loop (ArcDeck A5-A8).

Builds an 8-12 slide academic narrative arc with per-slide speaker notes, bound
visual assets / programmatic visual elements, and up to 3 bounded refinement rounds.
"""

import json
import re
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from zephylo.pipeline.llm_client import LLMClient


def _role_for_kind(kind: "str", index: "int") -> "str":
    """Map section kind to a presentation narrative archetype."""
    mapping = {
        "abstract": "overview",
        "intro": "problem",
        "related": "background",
        "method": "method",
        "experiments": "results",
        "ablation": "ablation",
        "limitations": "limitations",
        "conclusion": "conclusion",
    }
    return mapping.get(kind, "method" if index <= 3 else "results")


def _draft_outline_from_rst(
    title: "str",
    rst_trees: "list[dict[str, Any]]",
    matched_assets: "list[dict[str, Any]]",
    target_slides: "int" = 10,
) -> "list[dict[str, Any]]":
    """Create a deterministic 8-12 slide narrative arc from per-section RST trees."""
    asset_by_sec = {item["section_id"]: item for item in matched_assets}
    slides: list[dict[str, Any]] = [
        {
            "slide_number": 1,
            "archetype": "title",
            "section_id": "title",
            "title": title[:110],
            "takeaway": (
                rst_trees[0]["nucleus"] if rst_trees else "Evidence-grounded scientific presentation"
            ),
            "bullets": [],
            "source_ids": ["page_1"],
            "matched_figures": [],
            "matched_tables": [],
            "visual_element": None,
            "speaker_notes": (
                f"Welcome everyone. Today I will present {title}. "
                + (rst_trees[0]["nucleus"] if rst_trees else "")
            ),
        }
    ]

    max_content = max(5, min(11, target_slides - 2))
    for idx, tree in enumerate(rst_trees[:max_content], start=1):
        sec_id = tree["section_id"]
        asset = asset_by_sec.get(sec_id, {})
        bullets = [sat["text"] for sat in tree.get("satellites", [])[:4]]
        if not bullets:
            bullets = [tree["nucleus"]]
        figs = list(asset.get("matched_figures", []))
        tbls = list(asset.get("matched_tables", []))
        vis_elem = None if (figs or tbls) else (asset.get("recommended_visual_element") or "callout_cards")
        slides.append(
            {
                "slide_number": len(slides) + 1,
                "archetype": _role_for_kind(tree.get("section_kind", "other"), idx),
                "section_id": sec_id,
                "title": tree["section_title"][:72],
                "takeaway": tree["nucleus"][:180],
                "bullets": bullets[:4],
                "source_ids": list(tree.get("source_ids", ["page_1"]))[:3],
                "matched_figures": figs,
                "matched_tables": tbls,
                "visual_element": vis_elem,
                "speaker_notes": (
                    f"In {tree['section_title']}, the key point is: {tree['nucleus']} "
                    + " ".join(bullets[:2])
                ),
            }
        )

    # Ensure a dedicated Conclusion & Limitations closing slide
    limitations = [
        sat["text"]
        for tree in rst_trees
        for sat in tree.get("satellites", [])
        if sat.get("relation") == "limitation"
    ]
    key_evidence = [
        sat["text"]
        for tree in rst_trees
        for sat in tree.get("satellites", [])
        if sat.get("relation") == "evidence"
    ]
    closing_bullets = (
        key_evidence[:2]
        + (limitations[:2] if limitations else ["Boundary conditions remain bounded by evaluated benchmarks."])
    )
    slides.append(
        {
            "slide_number": len(slides) + 1,
            "archetype": "conclusion",
            "section_id": "conclusion",
            "title": "Key Takeaways & Limitations",
            "takeaway": "Grounded empirical gains paired with explicit scope boundaries.",
            "bullets": closing_bullets[:4],
            "source_ids": list(
                dict.fromkeys(sid for s in slides for sid in s.get("source_ids", []))
            )[:4],
            "matched_figures": [],
            "matched_tables": [],
            "visual_element": "before_after" if limitations else "stacked_list",
            "speaker_notes": (
                "To conclude, our main empirical takeaways and scope boundaries are: "
                + " ".join(closing_bullets[:3])
            ),
        }
    )
    return slides


def _deterministic_critic(slides: "list[dict[str, Any]]") -> "dict[str, Any]":
    """Audit slide outline for ArcDeck narrative quality gates."""
    issues: list[dict[str, Any]] = []
    for slide in slides:
        num = slide["slide_number"]
        if slide["archetype"] != "title":
            if not (slide.get("matched_figures") or slide.get("matched_tables") or slide.get("visual_element")):
                issues.append(
                    {
                        "slide": num,
                        "kind": "text_only_slide",
                        "message": "Slide lacks both paper asset and programmatic visual element",
                    }
                )
            if len(slide.get("bullets", [])) > 4:
                issues.append(
                    {
                        "slide": num,
                        "kind": "bullet_overload",
                        "message": "Exceeds 4-bullet readability ceiling",
                    }
                )
            if not str(slide.get("speaker_notes", "")).strip():
                issues.append(
                    {
                        "slide": num,
                        "kind": "missing_notes",
                        "message": "Missing speaker notes",
                    }
                )
    return {"passed": len(issues) == 0, "issues": issues}


def _apply_deterministic_fixes(slides: "list[dict[str, Any]]") -> "list[dict[str, Any]]":
    """Repair deterministic narrative defects before judge sign-off."""
    fixed: list[dict[str, Any]] = []
    for idx, slide in enumerate(slides, start=1):
        updated = dict(slide)
        updated["slide_number"] = idx
        if updated["archetype"] != "title":
            updated["bullets"] = [
                " ".join(str(b).split()[:28]) for b in updated.get("bullets", [])[:4]
            ]
            if not (updated.get("matched_figures") or updated.get("matched_tables") or updated.get("visual_element")):
                updated["visual_element"] = "callout_cards"
            if not str(updated.get("speaker_notes", "")).strip():
                updated["speaker_notes"] = f"{updated['title']}: {updated['takeaway']}"
        fixed.append(updated)
    return fixed


def plan_and_refine_deck(
    *,
    title: "str",
    rst_trees: "list[dict[str, Any]]",
    matched_assets: "list[dict[str, Any]]",
    target_slides: "int" = 10,
    max_rounds: "int" = 3,
    client: "LLMClient | None" = None,
    out_path: "Path | None" = None,
) -> "dict[str, Any]":
    """Run Planner -> Critic -> Reviser -> Judge loop to produce a polished multi-slide outline."""
    slides = _draft_outline_from_rst(title, rst_trees, matched_assets, target_slides=target_slides)
    history: list[dict[str, Any]] = []

    for round_idx in range(1, max(1, max_rounds) + 1):
        critique = _deterministic_critic(slides)
        llm_critique_text = ""
        if client is not None and not client.offline and round_idx == 1:
            prompt = (
                "You are ArcDeck's Narrative Critic & Reviser (A6-A8). "
                "Polish the slide titles into crisp conclusion-oriented headlines (<=10 words each), "
                "tighten each bullet to <=22 words, and write natural spoken speaker_notes (25-45 words) "
                "for every slide while preserving all numbers and source_ids verbatim. "
                'Return JSON: {"critique": "<1 sentence>", "slides": [{"slide_number": 1, '
                '"title": "...", "takeaway": "...", "bullets": ["..."], "speaker_notes": "..."}]}.\n'
                + json.dumps(
                    [
                        {
                            "slide_number": s["slide_number"],
                            "archetype": s["archetype"],
                            "title": s["title"],
                            "takeaway": s["takeaway"],
                            "bullets": s["bullets"],
                            "source_ids": s["source_ids"],
                        }
                        for s in slides
                    ],
                    ensure_ascii=False,
                )
            )
            raw = client.complete_json(prompt, lambda: {}, role="narrative", timeout=75)
            if isinstance(raw, dict) and isinstance(raw.get("slides"), list):
                llm_critique_text = str(raw.get("critique", "")).strip()
                by_num = {
                    int(item["slide_number"]): item
                    for item in raw["slides"]
                    if isinstance(item, dict) and str(item.get("slide_number", "")).isdigit()
                }
                for slide in slides:
                    patch = by_num.get(slide["slide_number"])
                    if not patch:
                        continue
                    if str(patch.get("title", "")).strip():
                        slide["title"] = str(patch["title"]).strip()[:110]
                    if str(patch.get("takeaway", "")).strip():
                        slide["takeaway"] = str(patch["takeaway"]).strip()[:200]
                    if isinstance(patch.get("bullets"), list) and patch["bullets"]:
                        slide["bullets"] = [
                            str(b).strip()[:180] for b in patch["bullets"][:4] if str(b).strip()
                        ]
                    if str(patch.get("speaker_notes", "")).strip():
                        slide["speaker_notes"] = str(patch["speaker_notes"]).strip()[:420]

        slides = _apply_deterministic_fixes(slides)
        judge = _deterministic_critic(slides)
        history.append(
            {
                "round": round_idx,
                "initial_issues": len(critique["issues"]),
                "remaining_issues": len(judge["issues"]),
                "llm_critique": llm_critique_text,
                "passed": judge["passed"],
            }
        )
        if judge["passed"]:
            break

    result = {
        "title": title,
        "slide_count": len(slides),
        "refinement_rounds": history,
        "passed": history[-1]["passed"] if history else True,
        "slides": slides,
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result
