"""Explicit Intent -> DeckBlueprint contracts (ReDeck-inspired typed planning)."""

from typing import Any, Literal
from pydantic import Field, model_validator
from zephylo.contracts.narrative import StrictModel


PPTX_THEME_IDS = ("blue_pro", "charcoal_teal", "crimson", "slate_rose")
ARCDECK_ALIASES = {
    "arcdeck_decoration": "arcdeck_design",
    "arcdeck_master": "arcdeck_pptx_template",
    "pptx_template": "arcdeck_pptx_template",
}


def normalize_arcdeck_fields(values):
    """Read earlier stored choices and publish canonical field names."""
    result = dict(values)
    for old, new in ARCDECK_ALIASES.items():
        if old in result:
            result.setdefault(new, result.pop(old))
    theme = result.get("arcdeck_pptx_theme")
    if type(theme) is int and -1 <= theme < len(PPTX_THEME_IDS):
        result["arcdeck_pptx_theme"] = PPTX_THEME_IDS[theme] if theme >= 0 else "auto"
    return result


class ArcDeckAppearance(StrictModel):
    """Finite visual choices persisted with a deck blueprint."""

    arcdeck_theme: Literal["ocean", "minimal", "dark", "warm"] = "ocean"
    arcdeck_pptx_theme: Literal["blue_pro", "charcoal_teal", "crimson", "slate_rose"] = "blue_pro"
    arcdeck_design: int = Field(default=1, ge=0, le=5)
    arcdeck_pptx_template: int = Field(default=1, ge=1, le=8)
    arcdeck_palette: Literal["rotate", "blue", "teal", "purple", "amber", "rose"] = "rotate"

    @model_validator(mode="before")
    @classmethod
    def migrate_fields(cls, values):
        return normalize_arcdeck_fields(values) if isinstance(values, dict) else values


class PresentationIntent(StrictModel):
    """Audience, timing, dialect, and visual density intent for a presentation."""

    appearance: ArcDeckAppearance | None = None
    audience: Literal["conference", "lab_seminar", "executive"] = "conference"
    target_slides: int = Field(default=10, ge=4, le=24)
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
