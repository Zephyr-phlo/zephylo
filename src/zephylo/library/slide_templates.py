"""ArcDeck 14 preset slide templates (T1-T12 + T14 + T19), ReDeck Dialects & CARP+ Critic.

Implements:
- All 14 preset layout templates with explicit capacity and compatibility constraints.
- Template Selection Decision Tree (visual count + figure aspect ratio + anti-repetition).
- Automatic T1 -> T14 consecutive text-slide pairing.
- 3 orthogonal ReDeck-style Design Dialects decoupled from color Palette.
- Weighted CARP+ 7-dimension aesthetic plan evaluator.
"""

from dataclasses import dataclass
import re
from typing import Any

from zephylo.contracts.blueprint import DeckBlueprint, PresentationIntent, SlideBlueprint


@dataclass(frozen=True)
class SlideTemplateSpec:
    """Declarative geometry, asset slots, and compatibility rules for one slide template."""

    template_id: str
    name: str
    category: str
    max_bullets: int
    max_images: int
    max_tables: int
    requires_visual_element: bool
    css_class: str


SLIDE_TEMPLATES: dict[str, SlideTemplateSpec] = {
    spec.template_id: spec
    for spec in (
        SlideTemplateSpec("T1_TextOnly", "Text + Visual Element", "text", 4, 0, 0, True, "tpl-t1"),
        SlideTemplateSpec("T2_ImageRight", "Image Right", "single_img", 4, 1, 0, False, "tpl-t2"),
        SlideTemplateSpec("T3_ImageLeft", "Image Left", "single_img", 4, 1, 0, False, "tpl-t3"),
        SlideTemplateSpec("T4_ImageTop", "Wide Image / Table Top", "single_img", 4, 1, 1, False, "tpl-t4"),
        SlideTemplateSpec("T5_TwoImages2", "Two Images Top", "dual_img", 3, 2, 0, False, "tpl-t5"),
        SlideTemplateSpec("T6_2x2_TopImage", "2x2 Top Images", "grid", 2, 2, 0, False, "tpl-t6"),
        SlideTemplateSpec("T7_2x2_BottomImage", "2x2 Bottom Images", "grid", 2, 2, 0, False, "tpl-t7"),
        SlideTemplateSpec("T8_2x2_AltTextImg", "2x2 Alternating", "grid", 2, 2, 0, False, "tpl-t8"),
        SlideTemplateSpec("T9_4Img_2x2Grid", "4 Images 2x2 Grid", "grid", 0, 4, 0, False, "tpl-t9"),
        SlideTemplateSpec("T10_3Img_BottomTextTop", "3 Images Bottom", "grid", 2, 3, 0, False, "tpl-t10"),
        SlideTemplateSpec("T11_ImageRight2", "Two Images Right", "dual_img", 4, 2, 0, False, "tpl-t11"),
        SlideTemplateSpec("T12_ImageLeft2", "Two Images Left", "dual_img", 4, 2, 0, False, "tpl-t12"),
        SlideTemplateSpec("T14_2Text", "Two-Column Text", "text", 6, 0, 0, False, "tpl-t14"),
        SlideTemplateSpec("T19_TitleSection", "Title / Section Cover", "cover", 0, 0, 0, False, "tpl-t19"),
    )
}

DIALECTS: dict[str, dict[str, str]] = {
    "apple_keynote": {
        "name": "Apple Keynote Minimal",
        "surface": "#FFFFFF",
        "card_bg": "#F8FAFC",
        "border": "#E2E8F0",
        "radius": "12px",
        "header_rule": "1px solid #E2E8F0",
    },
    "swiss_editorial": {
        "name": "Swiss Editorial Grid",
        "surface": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "border": "#CBD5E1",
        "radius": "4px",
        "header_rule": "3px solid var(--accent)",
    },
    "bio_science_grid": {
        "name": "Bio-Science Clean Grid",
        "surface": "#FFFFFF",
        "card_bg": "#F0FDFA",
        "border": "#CCFBF1",
        "radius": "10px",
        "header_rule": "2px solid var(--accent)",
    },
}


def select_template(
    slide: "dict[str, Any]",
    prev_template: "str | None" = None,
    preferred_templates: "list[str] | None" = None,
    avoid_consecutive_same: "bool" = True,
) -> "str":
    """Apply ArcDeck's Template Selection Decision Tree with RSI v2.0 rotation control."""
    if slide.get("archetype") == "title":
        return "T19_TitleSection"

    figs = slide.get("matched_figures") or []
    tables = slide.get("matched_tables") or []
    fig_count = len(figs)

    if fig_count == 0 and not tables:
        return "T1_TextOnly"
    if tables and fig_count == 0:
        return "T4_ImageTop"
    if fig_count == 1:
        aspect = float(figs[0].get("aspect_ratio", 1.2))
        if aspect >= 1.6:
            if avoid_consecutive_same and prev_template == "T4_ImageTop":
                return "T2_ImageRight"
            return "T4_ImageTop"
        if prev_template == "T2_ImageRight":
            return "T3_ImageLeft"
        if prev_template == "T3_ImageLeft":
            return "T2_ImageRight"
        if preferred_templates and "T3_ImageLeft" in preferred_templates:
            return "T3_ImageLeft"
        return "T2_ImageRight"
    if fig_count == 2:
        if prev_template in ("T5_TwoImages2", "T6_2x2_TopImage"):
            return "T11_ImageRight2"
        if prev_template == "T11_ImageRight2":
            return "T12_ImageLeft2"
        if slide.get("archetype") in ("ablation", "results", "limitations"):
            return "T6_2x2_TopImage"
        return "T5_TwoImages2"
    if fig_count == 3:
        return "T10_3Img_BottomTextTop"
    return "T9_4Img_2x2Grid"


def _build_visual_items(slide: "dict[str, Any]") -> "list[dict[str, Any]]":
    """Extract 3-5 structured visual element items grounded in slide bullets & metrics."""
    bullets = slide.get("bullets") or [slide.get("takeaway", "")]
    items: list[dict[str, Any]] = []
    num_pat = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|×|x|ms|GB|TB/s|GFLOPs)?\b")
    for idx, bullet in enumerate(bullets[:4], start=1):
        cleaned = " ".join(str(bullet).split())
        words = cleaned.split()
        label = " ".join(words[:3]).rstrip(".,;:") or f"Point {idx}"
        metric_match = num_pat.search(cleaned)
        sublabel = (
            metric_match.group(0).strip()
            if slide.get("visual_element") == "stats_callout" and metric_match
            else " ".join(words[:10])
        )
        tone = (
            "negative"
            if re.search(r"limit|prior|baseline|slow|quadratic|cost", cleaned, re.I)
            else "positive"
            if re.search(r"improv|speedup|exact|outperform|ours|reduc", cleaned, re.I)
            else "neutral"
        )
        items.append({"label": label, "sublabel": sublabel, "tone": tone})
    return items


def build_deck_blueprint(
    deck_outline: "dict[str, Any]",
    *,
    tables_by_id: "dict[str, dict[str, Any]] | None" = None,
    intent: "PresentationIntent | None" = None,
    rsi_priors: "dict[str, Any] | None" = None,
) -> "DeckBlueprint":
    """Convert a refined deck outline into a compatibility-checked 14-template DeckBlueprint."""
    active_intent = intent or PresentationIntent()
    tables_map = tables_by_id or {}
    genes = (rsi_priors or {}).get("v2_genes", {}) if isinstance(rsi_priors, dict) else {}
    preferred = genes.get("preferred_templates") or (rsi_priors or {}).get("preferred_templates", [])
    avoid_dup = bool(genes.get("avoid_consecutive_same", True))
    ve_overrides = genes.get("visual_element_overrides") or {}
    if isinstance(genes.get("dialect"), str) and genes["dialect"] in DIALECTS:
        active_intent = active_intent.model_copy(update={"dialect": genes["dialect"]})
    raw_slides = list(deck_outline.get("slides", []))

    blueprints: list[SlideBlueprint] = []
    prev_tpl: str | None = None
    idx = 0
    while idx < len(raw_slides):
        slide = raw_slides[idx]
        tpl = select_template(
            slide,
            prev_template=prev_tpl,
            preferred_templates=preferred,
            avoid_consecutive_same=avoid_dup,
        )

        # ArcDeck T1 -> T14 auto-pairing (skip if prior slide was already T14 to preserve variety)
        prior_before_last = blueprints[-2].template_id if len(blueprints) >= 2 else None
        if (
            tpl == "T1_TextOnly"
            and prev_tpl == "T1_TextOnly"
            and blueprints
            and blueprints[-1].template_id == "T1_TextOnly"
            and blueprints[-1].archetype != "title"
            and slide.get("archetype") != "conclusion"
            and not (avoid_dup and prior_before_last == "T14_2Text")
        ):
            prior = blueprints.pop()
            merged_bullets = (prior.bullets[:3] + [str(b) for b in slide.get("bullets", [])[:3]])[:6]
            merged_sources = list(dict.fromkeys(prior.source_ids + list(slide.get("source_ids", []))))
            merged = SlideBlueprint(
                slide_number=len(blueprints) + 1,
                archetype=prior.archetype,
                template_id="T14_2Text",
                title=f"{prior.title} & {slide['title']}"[:92],
                takeaway=prior.takeaway or str(slide.get("takeaway", "")),
                bullets=merged_bullets,
                source_ids=merged_sources,
                visual_element=prior.visual_element or slide.get("visual_element") or "comparison",
                visual_items=prior.visual_items or _build_visual_items(slide),
                speaker_notes=(prior.speaker_notes + " " + str(slide.get("speaker_notes", ""))).strip(),
            )
            blueprints.append(merged)
            prev_tpl = "T14_2Text"
            idx += 1
            continue

        spec = SLIDE_TEMPLATES[tpl]
        figs = slide.get("matched_figures") or []
        tbl_refs = slide.get("matched_tables") or []
        table_payload = tables_map.get(tbl_refs[0]["id"]) if tbl_refs else None
        archetype = str(slide.get("archetype", "method"))
        vis_elem = ve_overrides.get(archetype) if (spec.requires_visual_element and archetype in ve_overrides) else slide.get("visual_element")
        if spec.requires_visual_element and not vis_elem:
            vis_elem = "callout_cards"

        bp = SlideBlueprint(
            slide_number=len(blueprints) + 1,
            archetype=str(slide.get("archetype", "method")),
            template_id=tpl,
            title=str(slide.get("title", "Untitled"))[:110],
            takeaway=str(slide.get("takeaway", ""))[:200],
            bullets=[str(b) for b in slide.get("bullets", [])[: max(1, spec.max_bullets)]],
            source_ids=list(slide.get("source_ids", [])),
            figure_paths=[str(f["path"]) for f in figs[: spec.max_images]],
            figure_captions=[str(f.get("caption", "")) for f in figs[: spec.max_images]],
            table_data=table_payload if spec.max_tables else None,
            visual_element=vis_elem,
            visual_items=_build_visual_items(slide) if vis_elem else [],
            speaker_notes=str(slide.get("speaker_notes", "")),
        )
        blueprints.append(bp)
        prev_tpl = tpl
        idx += 1

    # Re-index slide numbers cleanly
    numbered = [
        bp.model_copy(update={"slide_number": i}) for i, bp in enumerate(blueprints, start=1)
    ]
    deck = DeckBlueprint(
        title=str(deck_outline.get("title", "Presentation")),
        intent=active_intent,
        slides=numbered,
    )
    carp = evaluate_carp_plus(deck)
    return deck.model_copy(update={"carp_score": carp})


def evaluate_carp_plus(deck: "DeckBlueprint") -> "dict[str, Any]":
    """Evaluate a DeckBlueprint against ArcDeck's 7 weighted CARP+ design principles."""
    slides = deck.slides
    content_slides = [s for s in slides if s.template_id != "T19_TitleSection"]
    total = max(1, len(content_slides))

    unique_templates = len({s.template_id for s in slides})
    consecutive_same = sum(
        1
        for a, b in zip(slides, slides[1:])
        if a.template_id == b.template_id and a.template_id != "T19_TitleSection"
    )
    has_visual_ratio = sum(
        bool(s.figure_paths or s.table_data or s.visual_element) for s in content_slides
    ) / total
    density_ok_ratio = sum(
        len(s.bullets) <= SLIDE_TEMPLATES[s.template_id].max_bullets
        for s in content_slides
    ) / total

    scores = {
        "contrast": round(min(1.0, 0.7 + 0.3 * has_visual_ratio), 3),
        "alignment": round(density_ok_ratio, 3),
        "repetition": 1.0,
        "proximity": round(density_ok_ratio, 3),
        "content_visual_alignment": round(has_visual_ratio, 3),
        "variety": round(
            max(0.0, min(1.0, (unique_templates / min(4, max(1, len(slides)))) - 0.15 * consecutive_same)),
            3,
        ),
        "information_design": round(has_visual_ratio, 3),
    }
    weights = {
        "contrast": 0.15,
        "alignment": 0.10,
        "repetition": 0.10,
        "proximity": 0.15,
        "content_visual_alignment": 0.25,
        "variety": 0.15,
        "information_design": 0.10,
    }
    weighted = round(sum(scores[k] * weights[k] for k in weights), 4)
    return {
        "overall": weighted,
        "unique_templates": unique_templates,
        "consecutive_duplicates": consecutive_same,
        "principles": scores,
    }
