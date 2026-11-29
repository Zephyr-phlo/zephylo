"""Independent Top-Venue Evolution Framework for the Web Space (Project Page).

Benchmarks our 3-layer Web pipeline against ``paper2x/data/web_corpus``:
- L1/L2 Observer: above-the-fold TL;DR clarity, progressive disclosure (overview first,
  expand full tables/method on demand), and clean section navigation.
- L3 Aesthetic Critic: editorial typography, interactive affordances, visual pacing,
  and responsive readability.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..base import BaseSpaceEvolutionFramework, RubricDimension


class WebEvolutionFramework(BaseSpaceEvolutionFramework):
    space = "web"
    display_name = "Web 空间 · 论文项目主页对标进化框架"
    top_venue_benchmark_name = "顶会项目主页语料库 (web_corpus · 16 站)"

    def observer_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="above_fold_tldr",
                label_zh="首屏 TL;DR 与核心指标抓手",
                layer="layer2_planner",
                description="打开网页第一屏是否立刻给出一句话贡献、代表图与关键数字，无需向下狂翻。",
            ),
            RubricDimension(
                key="progressive_disclosure",
                label_zh="渐进式展开（概览 vs 深读折叠）",
                layer="layer2_planner",
                description="是否区分了“默认先看的核心结论”与“按需点开的完整大表/消融细节”。",
            ),
            RubricDimension(
                key="evidence_traceability",
                label_zh="章节导航与图表证据锚定",
                layer="layer1_logic",
                description="每个章节的主张是否都能直接对应到清晰的论文原图或结构化表格。",
            ),
        ]

    def aesthetic_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="editorial_rhythm",
                label_zh="学术主页呼吸感与留白节奏",
                layer="layer3_layout",
                description="行宽、段落间距与图文穿插是否像 CVPR/NeurIPS 明星项目页一样舒适易读。",
            ),
            RubricDimension(
                key="interactive_clarity",
                label_zh="目录跳转与折叠交互清晰度",
                layer="layer3_layout",
                description="展开区、标签切换、表格横向滚动是否直观顺手，无视觉杂乱。",
            ),
            RubricDimension(
                key="visual_consistency",
                label_zh="配色统一与图表高清呈现",
                layer="layer3_layout",
                description="按钮、标签、图表边框与字体是否风格统一，无割裂感。",
            ),
        ]

    def collect_run_artifacts(self, run_dir: Path) -> dict[str, Any]:
        logic = self.load_json_safe(run_dir / "logic_graph.json")
        plan = self.load_json_safe(run_dir / "content_plan.json")
        web_plan = plan.get("web_plan") or {}

        preview = ""
        for cand in [
            run_dir / "web" / "preview.png",
            run_dir / "web_preview.png",
        ]:
            if cand.is_file():
                preview = str(cand)
                break

        return {
            "space": self.space,
            "preview_path": preview,
            "structured_summary": {
                "hero_kpis": logic.get("hero_kpis") or [],
                "tldr": web_plan.get("tldr") or "",
                "sections": web_plan.get("sections") or [],
            },
            "render_meta": {
                "section_count": len(web_plan.get("sections") or []),
                "html_exists": (run_dir / "web" / "index.html").is_file() or (run_dir / "index.html").is_file(),
            },
        }
