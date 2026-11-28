"""Zephylo v3 outline contract (Stage 2 output, consumed by every v3 renderer).

Validation failures raise ``pydantic.ValidationError`` — v3 never silently degrades.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["intro", "background", "method", "experiments", "ablation", "limitations", "conclusion"]
ROLES: tuple[str, ...] = ("intro", "background", "method", "experiments", "ablation", "limitations", "conclusion")
SCREEN_MAX_WORDS = 45
SPEECH_MIN_WORDS = 60
SPEECH_MAX_WORDS = 80


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class HeroKPI(_Strict):
    value: str = Field(min_length=1, max_length=40, description="Absolute value with unit, e.g. '28.4 BLEU'")
    label: str = Field(min_length=1, max_length=80)
    context: str = Field(default="", max_length=200)

    @field_validator("value")
    @classmethod
    def _has_digit(cls, v: str) -> str:
        if not re.search(r"\d", v):
            raise ValueError("hero KPI value must contain a number")
        return v


class OutlineSlide(_Strict):
    slide_number: int = Field(ge=1)
    role: Role
    title: str = Field(min_length=1, max_length=160)
    core_takeaway: str = Field(min_length=1, max_length=320)
    bullets: list[str] = Field(default_factory=list, max_length=5)
    formulas_or_details: str = Field(default="", max_length=320)
    exhibits: list[str] = Field(default_factory=list, max_length=3)
    limitations_or_notes: str = Field(default="", max_length=260)
    transition: str = Field(default="", max_length=200)
    # Stage 3: screen (on-slide evidence, <=45 words) vs speech (~20 s narration, 60-80 words).
    screen: list[str] = Field(default_factory=list, max_length=4)
    speech: str = Field(default="", max_length=900)

    @property
    def screen_words(self) -> int:
        return sum(word_count(x) for x in self.screen) + word_count(self.title)


class OutlineV3(_Strict):
    version: Literal["outline_v3"] = "outline_v3"
    paper_id: str
    title: str
    hero_kpis: list[HeroKPI] = Field(default_factory=list, max_length=4)
    mandatory_formulas: list[str] = Field(default_factory=list)
    boundaries: list[str] = Field(default_factory=list)
    slides: list[OutlineSlide] = Field(min_length=3, max_length=16)
    valid_exhibits: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _hard_rules(self) -> "OutlineV3":
        if self.slides[-1].role != "conclusion":
            raise ValueError("last slide must have role='conclusion'")
        seen: dict[str, int] = {}
        valid = set(self.valid_exhibits)
        for s in self.slides:
            for eid in s.exhibits:
                if eid in seen:
                    raise ValueError(f"exhibit {eid} duplicated on slides {seen[eid]} and {s.slide_number}")
                if valid and eid not in valid:
                    raise ValueError(f"slide {s.slide_number} references unknown/appendix exhibit {eid}")
                seen[eid] = s.slide_number
        nums = [s.slide_number for s in self.slides]
        if nums != list(range(1, len(nums) + 1)):
            raise ValueError("slide_number must be 1..N in order")
        return self

    def check_screen_speech(self) -> list[str]:
        """Return Stage-3 budget violations (empty list == pass)."""
        issues = []
        for s in self.slides:
            if not s.screen or not s.speech:
                issues.append(f"slide {s.slide_number}: missing screen/speech")
                continue
            sw = sum(word_count(x) for x in s.screen)
            if sw > SCREEN_MAX_WORDS:
                issues.append(f"slide {s.slide_number}: screen {sw} words > {SCREEN_MAX_WORDS}")
            spw = word_count(s.speech)
            if not SPEECH_MIN_WORDS <= spw <= SPEECH_MAX_WORDS + 10:
                issues.append(f"slide {s.slide_number}: speech {spw} words outside {SPEECH_MIN_WORDS}-{SPEECH_MAX_WORDS}")
        return issues
