"""Registry of the four independent per-space top-venue evolution frameworks."""

from __future__ import annotations

from pathlib import Path

from ..base import BaseSpaceEvolutionFramework
from .poster_lab import PosterEvolutionFramework
from .slide_lab import SlideEvolutionFramework
from .video_lab import VideoEvolutionFramework
from .web_lab import WebEvolutionFramework

SPACE_EVOLUTION_CLASSES: dict[str, type[BaseSpaceEvolutionFramework]] = {
    "slide": SlideEvolutionFramework,
    "poster": PosterEvolutionFramework,
    "web": WebEvolutionFramework,
    "video": VideoEvolutionFramework,
}


def get_space_framework(space: str, root: Path | None = None) -> BaseSpaceEvolutionFramework:
    key = space.strip().lower()
    if key not in SPACE_EVOLUTION_CLASSES:
        raise ValueError(f"Unsupported evolution space: {space}")
    return SPACE_EVOLUTION_CLASSES[key](root=root)


def all_space_summaries(root: Path | None = None) -> dict[str, dict]:
    return {k: get_space_framework(k, root=root).framework_summary() for k in SPACE_EVOLUTION_CLASSES}


__all__ = [
    "PosterEvolutionFramework",
    "SPACE_EVOLUTION_CLASSES",
    "SlideEvolutionFramework",
    "VideoEvolutionFramework",
    "WebEvolutionFramework",
    "all_space_summaries",
    "get_space_framework",
]
