"""Independent Top-Venue Evolution Framework for the Video Space (Narrated Paper Talk).

Benchmarks our 3-layer Video pipeline against ``paper2x/data/video_corpus``:
- L1/L2 Observer: opening hook within 15s, paced narration per scene (seconds & word budget),
  and strict alignment between spoken explanation and on-screen visual cue.
- L3 Aesthetic Critic: keyframe visual readability, subtitle/caption non-occlusion,
  and smooth visual pacing across scenes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..base import BaseSpaceEvolutionFramework, RubricDimension


class VideoEvolutionFramework(BaseSpaceEvolutionFramework):
    space = "video"
    display_name = "Video 空间 · 论文解说视频对标进化框架"
    top_venue_benchmark_name = "顶会论文视频语料库 (video_corpus · 12 支)"

    def observer_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="opening_hook",
                label_zh="前 15 秒开场钩子",
                layer="layer2_planner",
                description="开场是否用直觉问题或反差效果抓住观众，而非枯燥念论文标题和作者列表。",
            ),
            RubricDimension(
                key="narration_pacing",
                label_zh="旁白节奏与单镜时长控制",
                layer="layer2_planner",
                description="每页/每镜口播词数与时长是否均匀自然，避免某页过长导致画面停滞。",
            ),
            RubricDimension(
                key="audio_visual_sync",
                label_zh="口播讲解与画面证据同步度",
                layer="layer2_planner",
                description="讲到某项指标或架构模块时，屏幕上是否正好展示对应图表与高亮结论。",
            ),
        ]

    def aesthetic_rubric(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                key="keyframe_legibility",
                label_zh="关键帧清晰度与字幕安全区",
                layer="layer3_layout",
                description="视频画面文字是否在大屏/小窗下都清晰可读，底部字幕区是否不遮挡图表。",
            ),
            RubricDimension(
                key="scene_variety",
                label_zh="镜头版式节奏与视觉变化",
                layer="layer3_layout",
                description="连续镜头之间是否有视觉节奏变化（概念图、架构图、结果对比），避免单调模板。",
            ),
        ]

    def collect_run_artifacts(self, run_dir: Path) -> dict[str, Any]:
        plan = self.load_json_safe(run_dir / "content_plan.json")
        slide_plan = plan.get("slide_plan") or {}
        slides = slide_plan.get("slides") or []

        preview = ""
        if (run_dir / "slides").is_dir():
            pngs = sorted((run_dir / "slides").glob("*.png"))
            if pngs:
                preview = str(pngs[0])

        return {
            "space": self.space,
            "preview_path": preview,
            "structured_summary": {
                "scene_count": len(slides),
                "scenes": [
                    {
                        "page": s.get("slide_number"),
                        "title": s.get("title"),
                        "narration_words": len(str(s.get("spoken_script") or s.get("speaker_notes") or "").split()),
                        "exhibits": s.get("exhibits") or [],
                    }
                    for s in slides[:12]
                ],
            },
            "render_meta": {
                "video_exists": any((run_dir / p).is_file() for p in ("video.mp4", "deliverables/video.mp4")),
            },
        }
