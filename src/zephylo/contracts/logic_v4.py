"""Zephylo 3-Layer Multimodal Architecture Contracts:
Layer 1: `PaperLogicGraph` — medium-agnostic scientific claims, grounded exhibits, conditions, boundaries & edges.
Layer 2: `ContentPlanBundle` (`SlidePlan`, `PosterPlan`, `WebPlan`) — medium-specific rhetorical selection & table slicing (zero CSS/pixels).
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from zephylo.contracts.outline_v3 import HeroKPI, OutlineSlide, OutlineV3, Role, word_count


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# ===========================================================================
# Layer 1: PaperLogicGraph (Medium-Agnostic Scientific Ground Truth)
# ===========================================================================
ClaimCategory = Literal["problem", "mechanism", "benchmark", "ablation", "boundary"]
EdgeRelation = Literal["motivates", "explains", "proves", "qualifies"]


class LogicClaim(_Strict):
    claim_id: str = Field(min_length=2, max_length=24, description="Short stable ID, e.g. 'C1'")
    category: ClaimCategory = "mechanism"
    statement: str = Field(min_length=5, max_length=360)
    conditions: str = Field(default="", max_length=220, description="Controlled setup, dataset, or assumptions")
    supporting_exhibits: list[str] = Field(default_factory=list, max_length=4)
    source_locator: str = Field(default="", max_length=60, description="Section or page, e.g. 'Sec. 4 / p. 6'")


class LogicExhibit(_Strict):
    exhibit_id: str = Field(min_length=2, max_length=32)
    kind: Literal["figure", "table"]
    page: int = Field(default=1, ge=1)
    caption: str = Field(default="", max_length=320)
    experimental_setup: str = Field(default="", max_length=220)
    key_comparison: str = Field(default="", max_length=260)
    row_keys: list[str] = Field(default_factory=list, max_length=20)
    col_headers: list[str] = Field(default_factory=list, max_length=16)


class LogicEdge(_Strict):
    source: str = Field(min_length=2, max_length=64)
    target: str = Field(min_length=2, max_length=64)
    relation: EdgeRelation = "proves"
    rationale: str = Field(default="", max_length=220)


class PaperLogicGraph(_Strict):
    version: Literal["logic_graph_v1"] = "logic_graph_v1"
    paper_id: str
    title: str
    one_line_breakthrough: str = Field(min_length=5, max_length=320)
    hero_kpis: list[HeroKPI] = Field(default_factory=list, max_length=4)
    claims: list[LogicClaim] = Field(min_length=3, max_length=18)
    exhibits: list[LogicExhibit] = Field(default_factory=list, max_length=32)
    mandatory_formulas: list[str] = Field(default_factory=list, max_length=10)
    boundaries: list[str] = Field(default_factory=list, max_length=10)
    edges: list[LogicEdge] = Field(default_factory=list, max_length=36)


# ===========================================================================
# Safe Deterministic Table Slicing (LLM selects indices/keys; code slices numbers)
# ===========================================================================
class TableSliceSpec(_Strict):
    """Specifies which rows/columns of a grounded paper table to display without retyping numbers."""

    table_id: str = Field(min_length=2, max_length=32)
    row_selectors: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Exact or substring method names (from row_keys) or 1-based row numbers to keep",
    )
    col_selectors: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Optional column header names to keep (first column is always preserved)",
    )
    condition_note: str = Field(
        default="",
        max_length=200,
        description="Controlled experimental condition shown right next to the sliced table",
    )


def slice_parsed_table(
    headers: list[str],
    rows: list[list[str]],
    spec: TableSliceSpec | None,
    *,
    max_rows: int = 5,
    max_cols: int = 6,
) -> tuple[list[str], list[list[str]]]:
    """Deterministically slice `(headers, rows)` using `TableSliceSpec` without altering a single digit."""
    if not headers or not rows:
        return headers, rows
    if spec is None:
        return headers[:max_cols], [r[:max_cols] for r in rows[:max_rows]]

    # 1. Select columns (always keep col 0 = method/model name)
    keep_cols: list[int] = [0]
    if spec.col_selectors:
        for sel in spec.col_selectors:
            s_low = sel.strip().lower()
            if not s_low:
                continue
            for idx, h in enumerate(headers):
                if idx not in keep_cols and (s_low == h.strip().lower() or s_low in h.strip().lower()):
                    keep_cols.append(idx)
                    break
    if len(keep_cols) <= 1:
        keep_cols = list(range(min(len(headers), max_cols)))
    else:
        keep_cols = keep_cols[:max_cols]

    # 2. Select rows (by 1-based index OR exact/substring match on row[0])
    keep_rows: list[int] = []
    for sel in spec.row_selectors:
        s_clean = str(sel).strip()
        if not s_clean:
            continue
        if s_clean.isdigit():
            r_idx = int(s_clean) - 1
            if 0 <= r_idx < len(rows) and r_idx not in keep_rows:
                keep_rows.append(r_idx)
                continue
        s_low = re.sub(r"\s*\[\d+\]", "", s_clean).strip().lower()
        # Exact match first, then substring match
        hit = next(
            (i for i, r in enumerate(rows) if i not in keep_rows and r and r[0].strip().lower() == s_low),
            None,
        )
        if hit is None:
            hit = next(
                (
                    i
                    for i, r in enumerate(rows)
                    if i not in keep_rows and r and (s_low in r[0].strip().lower() or r[0].strip().lower() in s_low)
                ),
                None,
            )
        if hit is not None:
            keep_rows.append(hit)

    # Fallback if selectors didn't match enough rows: include last rows (usually "Ours") + top baseline
    if len(keep_rows) < min(2, len(rows)):
        fallback_indices = list(dict.fromkeys([0, *range(max(0, len(rows) - (max_rows - 1)), len(rows))]))
        for idx in fallback_indices:
            if idx not in keep_rows and len(keep_rows) < max_rows:
                keep_rows.append(idx)

    keep_rows = keep_rows[:max_rows]
    out_headers = [headers[c] for c in keep_cols]
    out_rows = [[(rows[r][c] if c < len(rows[r]) else "") for c in keep_cols] for r in keep_rows]
    return out_headers, out_rows


# ===========================================================================
# Layer 2A: SlidePlan (Linear Spoken Presentation + Video Source)
# ===========================================================================
class PlannedSlide(_Strict):
    slide_number: int = Field(ge=1)
    role: Role
    title: str = Field(min_length=1, max_length=160)
    core_takeaway: str = Field(min_length=1, max_length=320)
    screen: list[str] = Field(default_factory=list, max_length=4)
    speech: str = Field(default="", max_length=900)
    exhibits: list[str] = Field(default_factory=list, max_length=3)
    table_slice: TableSliceSpec | None = None
    claim_ids: list[str] = Field(default_factory=list, max_length=5)
    transition: str = Field(default="", max_length=200)


class SlidePlan(_Strict):
    medium: Literal["slide"] = "slide"
    audience: str = "expert conference audience"
    duration_minutes: int = 15
    slides: list[PlannedSlide] = Field(min_length=3, max_length=16)

    @model_validator(mode="after")
    def _validate_slides(self) -> "SlidePlan":
        if self.slides[-1].role != "conclusion":
            raise ValueError("SlidePlan final slide must have role='conclusion'")
        seen: dict[str, int] = {}
        for s in self.slides:
            for eid in s.exhibits:
                if eid in seen:
                    raise ValueError(f"Duplicate exhibit {eid} in SlidePlan slides {seen[eid]} and {s.slide_number}")
                seen[eid] = s.slide_number
        return self

    def to_outline_v3(self, logic: PaperLogicGraph, valid_exhibits: list[str]) -> OutlineV3:
        """Project SlidePlan + LogicGraph to OutlineV3 for seamless compatibility with Stage-4 inspect & video."""
        o_slides = [
            OutlineSlide(
                slide_number=s.slide_number,
                role=s.role,
                title=s.title,
                core_takeaway=s.core_takeaway,
                bullets=list(s.screen)[:4] or [s.core_takeaway],
                formulas_or_details=s.table_slice.condition_note if s.table_slice else "",
                exhibits=list(s.exhibits),
                limitations_or_notes="",
                transition=s.transition,
                screen=list(s.screen)[:4] or [s.core_takeaway],
                speech=s.speech,
            )
            for s in self.slides
        ]
        return OutlineV3(
            paper_id=logic.paper_id,
            title=logic.title,
            hero_kpis=list(logic.hero_kpis)[:3],
            mandatory_formulas=list(logic.mandatory_formulas),
            boundaries=list(logic.boundaries),
            slides=o_slides,
            valid_exhibits=valid_exhibits,
        )


# ===========================================================================
# Layer 2B: PosterPlan (Self-Contained 30-Second Corridor Scan)
# ===========================================================================
PosterBlockRole = Literal["motivation", "formulation", "benchmark", "ablation"]


class PosterHeroVisual(_Strict):
    title: str = Field(min_length=3, max_length=120)
    figure_id: str = Field(default="", max_length=32)
    mechanism_points: list[str] = Field(default_factory=list, max_length=3)
    secondary_figure_id: str = Field(default="", max_length=32)
    claim_ids: list[str] = Field(default_factory=list, max_length=4)


class PosterEvidenceBlock(_Strict):
    block_id: str = Field(min_length=2, max_length=24)
    role: PosterBlockRole
    title: str = Field(min_length=3, max_length=120)
    condition_badge: str = Field(default="", max_length=160, description="Dataset / controlled setup shown inline")
    figure_id: str = Field(default="", max_length=32)
    table_slice: TableSliceSpec | None = None
    points: list[str] = Field(default_factory=list, max_length=3)
    scope_note: str = Field(default="", max_length=200)
    claim_ids: list[str] = Field(default_factory=list, max_length=4)


class PosterPlan(_Strict):
    medium: Literal["poster"] = "poster"
    headline_thesis: str = Field(min_length=5, max_length=260)
    hero_kpis: list[HeroKPI] = Field(default_factory=list, max_length=3)
    hero_visual: PosterHeroVisual
    evidence_blocks: list[PosterEvidenceBlock] = Field(min_length=3, max_length=4)
    takeaways: list[str] = Field(default_factory=list, max_length=3)
    scope_boundaries: list[str] = Field(default_factory=list, max_length=3)


# ===========================================================================
# Layer 2C: WebPlan (Progressive Disclosure: 10s TL;DR -> 2m Summary -> Deep Drawer)
# ===========================================================================
class WebSectionPlan(_Strict):
    section_id: str = Field(min_length=2, max_length=24)
    nav_label: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=3, max_length=140)
    summary_lead: str = Field(min_length=5, max_length=320)
    key_points: list[str] = Field(default_factory=list, max_length=4)
    figure_ids: list[str] = Field(default_factory=list, max_length=3)
    highlight_table_slice: TableSliceSpec | None = None
    full_table_ids: list[str] = Field(default_factory=list, max_length=3)
    deep_dive_notes: list[str] = Field(default_factory=list, max_length=5)
    source_pages: list[int] = Field(default_factory=list, max_length=6)
    claim_ids: list[str] = Field(default_factory=list, max_length=5)


class WebPlan(_Strict):
    medium: Literal["web"] = "web"
    tldr: str = Field(min_length=5, max_length=320)
    hero_figure_id: str = Field(default="", max_length=32)
    hero_kpis: list[HeroKPI] = Field(default_factory=list, max_length=4)
    sections: list[WebSectionPlan] = Field(min_length=3, max_length=7)


# ===========================================================================
# Layer 2D: VideoPlan (Paced Audio-Visual Storyboard)
# ===========================================================================
class VideoScene(_Strict):
    scene_number: int = Field(ge=1)
    beat: Literal["opening_hook", "problem_context", "method_walkthrough", "results_showcase", "closing_summary"]
    title: str = Field(min_length=1, max_length=140)
    narration: str = Field(default="", max_length=900)
    duration_seconds: int = Field(default=20, ge=5, le=180)
    visual_exhibit_ids: list[str] = Field(default_factory=list, max_length=3)
    on_screen_caption: str = Field(default="", max_length=160)
    claim_ids: list[str] = Field(default_factory=list, max_length=5)


class VideoPlan(_Strict):
    medium: Literal["video"] = "video"
    target_minutes: int = 5
    opening_hook: str = Field(default="", max_length=240)
    scenes: list[VideoScene] = Field(min_length=3, max_length=16)


# ===========================================================================
# Unified ContentPlanner Output Bundle
# ===========================================================================
class ContentPlanBundle(_Strict):
    version: Literal["content_plan_v1"] = "content_plan_v1"
    paper_id: str
    title: str
    audience: str = "expert conference audience"
    duration_minutes: int = 15
    slide_plan: SlidePlan
    poster_plan: PosterPlan
    web_plan: WebPlan
    video_plan: VideoPlan | None = None

    def summary_stats(self) -> dict[str, Any]:
        return {
            "slides": len(self.slide_plan.slides),
            "poster_blocks": len(self.poster_plan.evidence_blocks) + 1,
            "web_sections": len(self.web_plan.sections),
            "video_scenes": len(self.video_plan.scenes) if self.video_plan else len(self.slide_plan.slides),
            "slide_screen_max_words": max(
                (sum(word_count(x) for x in s.screen) for s in self.slide_plan.slides), default=0
            ),
        }
