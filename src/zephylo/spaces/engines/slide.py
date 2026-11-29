"""Autonomous Slide Space Engine (SlidePlan -> Widescreen Deck -> pptx_corpus Evolution)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zephylo.contracts.logic_v4 import PaperLogicGraph, SlidePlan
from zephylo.pipeline.v3.planner import _plan_slide_branch
from zephylo.pipeline.v3.render import render_slides

from .base import BaseSpaceEngine


class SlideSpaceEngine(BaseSpaceEngine):
    space = "slide"
    title = "Slide 空间自治引擎"
    planner_contract = "SlidePlan (Assertion-Evidence + QUD + TableSliceSpec)"
    renderer_target = "16:9 HTML/PPTX 幻灯片 + 浏览器像素自检"

    def plan(
        self,
        logic: PaperLogicGraph,
        *,
        target_slides: int = 11,
        audience: str = "expert conference audience",
        minutes: int = 15,
        directives: str = "",
        log: list[dict[str, Any]] | None = None,
    ) -> SlidePlan:
        merged_dir = "\n".join(x for x in (directives.strip(), self.planner_rules_prompt().strip()) if x)
        return _plan_slide_branch(
            logic,
            target_slides=target_slides,
            audience=audience,
            minutes=minutes,
            directives=merged_dir,
            log=log if log is not None else [],
        )

    def render(
        self,
        plan_obj: Any,
        paper: dict[str, Any],
        out: Path,
        *,
        logic: PaperLogicGraph | None = None,
        valid_exhibits: list[str] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        outline = (
            plan_obj.to_outline_v3(logic, valid_exhibits or [])
            if isinstance(plan_obj, SlidePlan) and logic is not None
            else plan_obj
        )
        res = render_slides(outline, paper, out, **kwargs)
        res["applied_layout_rules"] = len(self.layout_rules())
        return res
