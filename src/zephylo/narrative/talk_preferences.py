"""Defaults and measurable speaker-note targets for a research talk."""

from zephylo.narrative.slide_quality import words

DEFAULT_AUDIENCE = "expert peers / advisors"
DEFAULT_DURATION = 15
DEFAULT_SLIDE_COUNT = 11
SPOKEN_WORDS_PER_MINUTE = 140
TALK_DEFAULTS = {
    "target_audience": DEFAULT_AUDIENCE,
    "duration_minutes": DEFAULT_DURATION,
    "slide_target_count": DEFAULT_SLIDE_COUNT,
}


def talk_preferences(values):
    """Validate user overrides shared by the runner and Studio."""
    settings = TALK_DEFAULTS | {key: values[key] for key in TALK_DEFAULTS if key in values}
    audience = settings["target_audience"]
    if not isinstance(audience, str) or not audience.strip() or len(audience) > 180:
        raise ValueError("Audience must be between 1 and 180 characters")
    settings["target_audience"] = audience.strip()
    for field, minimum, maximum in (("duration_minutes", 1, 120), ("slide_target_count", 6, 24)):
        value = settings[field]
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{field} must be an integer between {minimum} and {maximum}")
    return settings


def notes_range(contract):
    count, minutes = contract["target_slides"], contract["duration_minutes"]
    words_per_slide = minutes * SPOKEN_WORDS_PER_MINUTE / count
    return round(words_per_slide * .95), round(words_per_slide * 1.05)


def notes_instruction(contract):
    low, high = notes_range(contract)
    minutes = contract["duration_minutes"]
    return (
        f"Write {low}–{high} spoken words per slide and about "
        f"{minutes * SPOKEN_WORDS_PER_MINUTE} words across the full talk. "
        "Use natural transitions and source-backed interpretations suitable for this audience. "
    )


def talk_delivery(slides, duration):
    counts = [len(words(slide.get("speaker_notes", ""))) for slide in slides]
    estimated = sum(counts) / SPOKEN_WORDS_PER_MINUTE
    return {
        "slides": len(slides), "page_range_pass": 10 <= len(slides) <= 12,
        "words": sum(counts), "words_by_slide": counts, "words_per_minute": SPOKEN_WORDS_PER_MINUTE,
        "target_minutes": duration, "estimated_minutes": round(estimated, 2),
        "duration_pass": duration * .85 <= estimated <= duration * 1.15,
    }
