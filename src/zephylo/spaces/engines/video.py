"""Autonomous Video Space Engine (VideoPlan Storyboard -> Narrated Talk Video -> video_corpus Evolution)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zephylo.contracts.logic_v4 import PaperLogicGraph, SlidePlan, VideoPlan, VideoScene
from zephylo.pipeline.v3.render import render_video

from .base import BaseSpaceEngine

_BEAT_MAP = {
    "intro": "opening_hook",
    "background": "problem_context",
    "method": "method_walkthrough",
    "experiments": "results_showcase",
    "ablation": "results_showcase",
    "limitations": "closing_summary",
    "conclusion": "closing_summary",
}


class VideoSpaceEngine(BaseSpaceEngine):
    space = "video"
    title = "Video 空间自治引擎"
    planner_contract = "VideoPlan (开场钩子 + 分镜时长节奏 + 音画证据同步)"
    renderer_target = "1080p 旁白演示视频 MP4（语音合成 + 关键帧字幕同步）"

    def plan(
        self,
        logic: PaperLogicGraph,
        *,
        slide_plan: SlidePlan | None = None,
        target_minutes: int = 5,
        **kwargs: Any,
    ) -> VideoPlan:
        """Build a dedicated VideoPlan storyboard from PaperLogicGraph (or align with SlidePlan)."""
        scenes: list[VideoScene] = []
        if slide_plan is not None:
            for s in slide_plan.slides:
                words = len((s.speech or s.core_takeaway).split())
                dur = max(10, min(90, round(words / 2.3)))
                scenes.append(
                    VideoScene(
                        scene_number=s.slide_number,
                        beat=_BEAT_MAP.get(s.role, "method_walkthrough"),
                        title=s.title,
                        narration=s.speech or s.core_takeaway,
                        duration_seconds=dur,
                        visual_exhibit_ids=list(s.exhibits[:3]),
                        on_screen_caption=s.core_takeaway[:150],
                        claim_ids=list(s.claim_ids[:5]),
                    )
                )
        else:
            cat_to_beat = {
                "problem": "opening_hook",
                "mechanism": "method_walkthrough",
                "benchmark": "results_showcase",
                "ablation": "results_showcase",
                "boundary": "closing_summary",
            }
            for idx, c in enumerate(logic.claims[:10], 1):
                scenes.append(
                    VideoScene(
                        scene_number=idx,
                        beat=cat_to_beat.get(c.category, "method_walkthrough"),
                        title=c.statement[:120],
                        narration=f"{c.statement} {c.conditions}".strip()[:880],
                        duration_seconds=25,
                        visual_exhibit_ids=list(c.supporting_exhibits[:3]),
                        on_screen_caption=c.statement[:150],
                        claim_ids=[c.claim_id],
                    )
                )
        hook = scenes[0].on_screen_caption if scenes else logic.one_line_breakthrough[:220]
        return VideoPlan(target_minutes=target_minutes, opening_hook=hook, scenes=scenes)

    def render(
        self,
        plan_obj: Any,
        paper: dict[str, Any],
        out: Path,
        *,
        deterministic_tts: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        res = render_video(out, deterministic_tts=deterministic_tts)
        res["applied_layout_rules"] = len(self.layout_rules())
        return res
