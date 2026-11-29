"""Independent Top-Venue Evolution Framework for the Poster Space (A0 Academic Poster).

Benchmarks our 3-layer Poster pipeline against ``paper2x/data/poster_corpus``:
- L1/L2 Observer: 30-second walk-by comprehension, 4-5 autonomous blocks, hero exhibit
  selection, and tight experimental condition + key-row pairing.
- L3 Aesthetic Critic: A0 multi-column grid balance, hero figure dominance, color restraint,
  and high-contrast readability from 2 meters away.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..base import BaseSpaceEvolutionFramework, RubricDimension


class PosterEvolutionFramework(BaseSpaceEvolutionFramework):
    space = "poster"
    display_name = "Poster 空间 · 顶会海报对标进化框架"
    top_venue_benchmark_name = "顶会 Poster 语料库 (poster_corpus · 40 套母版)"

    def observer_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="thirty_sec_hook",
                label_zh="30 秒驻足抓重点能力",
                layer="layer2_planner",
                description="路人扫一眼总论点和主视觉区能否立刻明白“解决了什么痛点 + 核心方法 + 最强结果”。",
            ),
            RubricDimension(
                key="hero_exhibit_choice",
                label_zh="主视觉原图与主表选材",
                layer="layer2_planner",
                description="最大版面是否分配给了最具信息量的方法架构图或主对比结果，而非次要示意图。",
            ),
            RubricDimension(
                key="block_conciseness",
                label_zh="分块信息密度与裁表克制度",
                layer="layer2_planner",
                description="每个板块是否控制在 2-3 条短句，实验条件紧邻主结论，不出现长段落文字墙。",
            ),
            RubricDimension(
                key="boundary_integrity",
                label_zh="关键前提与局限保真",
                layer="layer1_logic",
                description="海报中的高亮数字是否附带同控条件，不夸大适用范围。",
            ),
        ]

    def aesthetic_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="grid_harmony",
                label_zh="栏栅比例与视觉重心",
                layer="layer3_layout",
                description="三栏/四栏结构是否均衡稳定，中栏主视觉是否天然吸引视线。",
            ),
            RubricDimension(
                key="color_restraint",
                label_zh="顶会配色克制度与对比度",
                layer="layer3_layout",
                description="主色、辅色与留白比例是否符合顶会学术审美，文字对比度达标。",
            ),
            RubricDimension(
                key="figure_clarity",
                label_zh="高清原图留白与裁切洁净度",
                layer="layer3_layout",
                description="原图是否白边干净、比例无拉伸变形，图注清晰不拥挤。",
            ),
            RubricDimension(
                key="zero_overflow",
                label_zh="零溢出与底部对齐",
                layer="layer3_layout",
                description="各栏底部高度是否协调，无截断、重叠或大面积失衡空白。",
            ),
        ]

    def collect_run_artifacts(self, run_dir: Path) -> dict[str, Any]:
        logic = self.load_json_safe(run_dir / "logic_graph.json")
        plan = self.load_json_safe(run_dir / "content_plan.json")
        poster_plan = plan.get("poster_plan") or {}
        poster_ins = (
            self.load_json_safe(run_dir / "poster" / "poster_inspect.json")
            or self.load_json_safe(run_dir / "poster_inspect.json")
        )

        preview = ""
        for cand in [
            run_dir / "poster" / "poster_4k.png",
            run_dir / "poster" / "poster.png",
            run_dir / "poster.png",
            run_dir / "deliverables" / "poster.png",
        ]:
            if cand.is_file():
                preview = str(cand)
                break

        blocks = poster_plan.get("evidence_blocks") or poster_plan.get("blocks") or []
        return {
            "space": self.space,
            "preview_path": preview,
            "structured_summary": {
                "hero_kpis": poster_plan.get("hero_kpis") or logic.get("hero_kpis") or [],
                "poster_thesis": poster_plan.get("headline_thesis") or poster_plan.get("headline_takeaway") or "",
                "hero_visual": poster_plan.get("hero_visual") or {},
                "blocks": blocks,
                "takeaways": poster_plan.get("takeaways") or [],
                "scope_boundaries": poster_plan.get("scope_boundaries") or [],
            },
            "render_meta": {
                "block_count": len(blocks),
                "spatial_blockers": poster_ins.get("spatial_blockers", 0),
                "style_id": poster_ins.get("exemplar_id") or poster_ins.get("style_id", ""),
            },
        }
