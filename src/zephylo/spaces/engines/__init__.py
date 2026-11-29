"""Registry for the four autonomous single-medium Space Engines."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import BaseSpaceEngine
from .poster import PosterSpaceEngine
from .slide import SlideSpaceEngine
from .video import VideoSpaceEngine
from .web import WebSpaceEngine

SPACE_ENGINES: dict[str, type[BaseSpaceEngine]] = {
    "slide": SlideSpaceEngine,
    "poster": PosterSpaceEngine,
    "web": WebSpaceEngine,
    "video": VideoSpaceEngine,
}


def get_space_engine(space: str, root: Path | None = None) -> BaseSpaceEngine:
    key = space.strip().lower()
    if key not in SPACE_ENGINES:
        raise ValueError(f"Unsupported space engine: {space}")
    return SPACE_ENGINES[key](root=root)


def all_space_architectures(root: Path | None = None) -> dict[str, dict[str, Any]]:
    return {k: get_space_engine(k, root=root).architecture_manifest() for k in SPACE_ENGINES}


__all__ = [
    "BaseSpaceEngine",
    "PosterSpaceEngine",
    "SPACE_ENGINES",
    "SlideSpaceEngine",
    "VideoSpaceEngine",
    "WebSpaceEngine",
    "all_space_architectures",
    "get_space_engine",
]
