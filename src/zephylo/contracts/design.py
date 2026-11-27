"""Orthogonal design dimensions and bounded canvas contracts."""

import re
from typing import Literal
from pydantic import Field, model_validator
from zephylo.contracts.narrative import StrictModel, Mode


class Palette(StrictModel):
    """Validated six-digit colors shared by all renderers."""

    paper: str = "#f7f5ef"
    ink: str = "#17252b"
    accent: str = "#176b75"
    muted: str = "#516269"
    rule: str = "#c6ceca"

    @model_validator(mode="after")
    def colors(self) -> "Palette":
        """Validate all palette entries as six-digit hex colors."""
        for value in self.model_dump().values():
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError("palette values must be six-digit hex colors")
        return self

    def css_variables(self) -> str:
        """Serialize the palette as CSS custom properties."""
        return (
            ":root{"
            + ";".join(f"--{key}:{value}" for key, value in self.model_dump().items())
            + ";}"
        )


class DesignFamily(StrictModel):
    """Typography and spacing constraints for the editorial family."""

    name: Literal["Swiss Editorial"] = "Swiss Editorial"
    font_stack: Literal["Arial, Helvetica, sans-serif"] = "Arial, Helvetica, sans-serif"
    spacing_unit: int = Field(default=8, ge=4, le=16)


class LayoutVocab(StrictModel):
    """Supported layout names for each publishing modality."""

    slide: Literal["editorial-grid"] = "editorial-grid"
    poster: Literal["asymmetric-three-column"] = "asymmetric-three-column"
    web: Literal["progressive-disclosure"] = "progressive-disclosure"


class DensityBudget(StrictModel):
    """Word, block, font, and coverage limits for a canvas."""

    max_words: int = Field(gt=0)
    max_blocks: int = Field(gt=0)
    min_font_px: int = Field(ge=12)
    max_coverage: float = Field(default=0.85, gt=0, le=1)


class DesignProgram(StrictModel):
    """Canvas geometry and visual constraints consumed by renderers."""

    mode: Mode
    palette: Palette = Field(default_factory=Palette)
    family: DesignFamily = Field(default_factory=DesignFamily)
    layout: LayoutVocab = Field(default_factory=LayoutVocab)
    density: DensityBudget
    priors: dict = Field(default_factory=dict)
    width: int = Field(gt=0)
    height: int | None = Field(default=None, gt=0)
