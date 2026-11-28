"""Explicit Intent -> DeckBlueprint contracts (ReDeck-inspired typed planning)."""

from typing import Any, Literal
from pydantic import Field
from zephylo.contracts.narrative import StrictModel


class PresentationIntent(StrictModel):
    """Audience, timing, dialect, and visual density intent for a presentation."""

    audience: Literal["conference", "lab_seminar", "executive"] = "conference"
    target_slides: int = Field(default=10, ge=4, le=20)
    dialect: Literal["swiss_editorial", "apple_keynote", "bio_science_grid"] = "apple_keynote"
    palette_name: str = "indigo"
    include_speaker_notes: bool = True
    export_pptx: bool = True


class SlideBlueprint(StrictModel):
    """Typed per-slide blueprint binding template, visual primitive, assets, and sources."""

    slide_number: int = Field(ge=1)
    archetype: str = Field(min_length=1)
    template_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    takeaway: str = ""
    bullets: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    figure_paths: list[str] = Field(default_factory=list)
    figure_captions: list[str] = Field(default_factory=list)
    table_data: dict[str, Any] | None = None
    visual_element: str | None = None
    visual_items: list[dict[str, Any]] = Field(default_factory=list)
    speaker_notes: str = ""


class DeckBlueprint(StrictModel):
    """Complete multi-slide deck blueprint validated against the Pattern Library."""

    title: str = Field(min_length=1)
    intent: PresentationIntent = Field(default_factory=PresentationIntent)
    slides: list[SlideBlueprint] = Field(min_length=1)
    carp_score: dict[str, Any] = Field(default_factory=dict)
