"""Autonomous Web Space Engine (WebPlan -> Progressive Project Page -> web_corpus Evolution)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zephylo.contracts.logic_v4 import PaperLogicGraph, WebPlan
from zephylo.pipeline.v3.planner import _plan_web_branch
from zephylo.pipeline.v3.render import render_web

from .base import BaseSpaceEngine


class WebSpaceEngine(BaseSpaceEngine):
    space = "web"
    title = "Web 空间自治引擎"
    planner_contract = "WebPlan (首屏 TL;DR + 渐进式展开 + 双层精裁/完整大表)"
    renderer_target = "响应式交互式论文主页 HTML（带目录导航与深读折叠抽屉）"

    def plan(
        self,
        logic: PaperLogicGraph,
        *,
        audience: str = "expert conference audience",
        directives: str = "",
        log: list[dict[str, Any]] | None = None,
    ) -> WebPlan:
        merged_dir = "\n".join(x for x in (directives.strip(), self.planner_rules_prompt().strip()) if x)
        return _plan_web_branch(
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
        web_plan = plan_obj if isinstance(plan_obj, WebPlan) else kwargs.pop("web_plan", None)
        res = render_web(outline, paper, out, web_plan=web_plan)
        res["applied_layout_rules"] = len(self.layout_rules())
        return res
