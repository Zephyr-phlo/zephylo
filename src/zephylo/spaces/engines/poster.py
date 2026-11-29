"""Autonomous Poster Space Engine (PosterPlan -> A0 Top-Venue Poster -> poster_corpus Evolution)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zephylo.contracts.logic_v4 import PaperLogicGraph, PosterPlan
from zephylo.pipeline.v3.planner import _plan_poster_branch
from zephylo.pipeline.v3.render import render_poster

from .base import BaseSpaceEngine


class PosterSpaceEngine(BaseSpaceEngine):
    space = "poster"
    title = "Poster 空间自治引擎"
    planner_contract = "PosterPlan (30s 驻足自治分块 + 主视觉定锚 + 精裁表)"
    renderer_target = "4K A0 顶会海报 HTML/PNG（支持 40 套顶会母版 0-LLM 秒切）"

    def plan(
        self,
        logic: PaperLogicGraph,
        *,
        audience: str = "expert conference audience",
        directives: str = "",
        log: list[dict[str, Any]] | None = None,
    ) -> PosterPlan:
        merged_dir = "\n".join(x for x in (directives.strip(), self.planner_rules_prompt().strip()) if x)
        return _plan_poster_branch(
            logic,
            audience=audience,
            directives=merged_dir,
            log=log if log is not None else [],
        )

    def render(
        self,
        plan_obj: Any,
        paper: dict[str, Any],
        out: Path,
        *,
        outline: Any = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        poster_plan = plan_obj if isinstance(plan_obj, PosterPlan) else kwargs.pop("poster_plan", None)
        res = render_poster(outline, paper, out, poster_plan=poster_plan, **kwargs)
        res["applied_layout_rules"] = len(self.layout_rules())
        return res
