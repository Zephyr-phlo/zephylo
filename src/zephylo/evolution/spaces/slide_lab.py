"""Independent Top-Venue Evolution Framework for the Slide Space (PPTX / Oral Deck).

Benchmarks our 3-layer Slide pipeline against ``paper2x/data/pptx_corpus``:
- L1/L2 Observer: QUD linear progression, one-claim-per-slide, screen-vs-speech split,
  and focused 2-3 row table slicing.
- L3 Aesthetic Critic: visual dominance of exhibits, whitespace ratio, typography scale,
  and zero overlap/clipping on 16:9 widescreen slides.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..base import BaseSpaceEvolutionFramework, RubricDimension


class SlideEvolutionFramework(BaseSpaceEvolutionFramework):
    space = "slide"
    display_name = "Slide 空间 · 汇报 PPT 对标进化框架"
    top_venue_benchmark_name = "顶会 Oral / Spotlight PPT 语料库 (pptx_corpus)"

    def observer_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="qud_arc",
                label_zh="逐页递进与问答衔接",
                layer="layer2_planner",
                description="上一页是否自然引出下一页的问题，是否避免流水账式堆砌章节。",
            ),
            RubricDimension(
                key="screen_speech_split",
                label_zh="屏口分工（投屏精炼 + 口播连贯）",
                layer="layer2_planner",
                description="投屏正文是否控制在 25-45 词内，细节与转场是否放到口播稿而非塞满画面。",
            ),
            RubricDimension(
                key="table_focus",
                label_zh="实验表精准裁切",
                layer="layer2_planner",
                description="单页只展示 2-4 行核心对照与必要前提条件，避免原封不动搬运大表。",
            ),
            RubricDimension(
                key="claim_grounding",
                label_zh="主张与证据溯源完整度",
                layer="layer1_logic",
                description="核心结论、关键数字和适用边界是否均来自逻辑大网，无遗漏或夸大。",
            ),
        ]

    def aesthetic_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="figure_prominence",
                label_zh="图表视觉主次与面积占比",
                layer="layer3_layout",
                description="核心架构图或实验图是否足够大且清晰，不被文字挤成邮票。",
            ),
            RubricDimension(
                key="whitespace_rhythm",
                label_zh="留白呼吸感与阅读动线",
                layer="layer3_layout",
                description="16:9 版面是否清爽透气，观众 3 秒内能否看清本页唯一重点。",
            ),
            RubricDimension(
                key="typography_hierarchy",
                label_zh="标题/要点字号阶梯与对齐秩序",
                layer="layer3_layout",
                description="页眉、主结论标题、要点与标注是否层级分明、严格对齐。",
            ),
            RubricDimension(
                key="zero_defects",
                label_zh="零重叠与零裁切",
                layer="layer3_layout",
                description="是否存在文字溢出、遮挡图注、空白大洞或低对比度色块。",
            ),
        ]

    def collect_run_artifacts(self, run_dir: Path) -> dict[str, Any]:
        logic = self.load_json_safe(run_dir / "logic_graph.json")
        plan = self.load_json_safe(run_dir / "content_plan.json")
        slide_plan = plan.get("slide_plan") or {}
        inspect = self.load_json_safe(run_dir / "inspect_trace.json")

        preview = ""
        for cand in [
            run_dir / "slides" / "slide_02.png",
            run_dir / "slides" / "slide_01.png",
            run_dir / "preview_slide.png",
        ]:
            if cand.is_file():
                preview = str(cand)
                break
        if not preview and (run_dir / "slides").is_dir():
            pngs = sorted((run_dir / "slides").glob("*.png"))
            if pngs:
                preview = str(pngs[min(1, len(pngs) - 1)])

        return {
            "space": self.space,
            "preview_path": preview,
            "structured_summary": {
                "claim_count": len(logic.get("claims") or []),
                "slides": (slide_plan.get("slides") or [])[:12],
                "target_minutes": slide_plan.get("target_minutes"),
            },
            "render_meta": {
                "slide_count": len(slide_plan.get("slides") or []),
                "spatial_blockers": inspect.get("spatial_blockers", 0),
            },
        }
