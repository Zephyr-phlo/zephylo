"""Lossless parsing of explicit source-grounded JSON; no invented extraction."""

from pathlib import Path
from zephylo.contracts.narrative import UnifiedNarrativeIR


def parse_json(text: str) -> UnifiedNarrativeIR:
    """Parse explicit JSON into the strict narrative contract."""
    return UnifiedNarrativeIR.model_validate_json(text)


def load_narrative(path: str | Path) -> UnifiedNarrativeIR:
    """Read and validate a UTF-8 narrative JSON file."""
    return parse_json(Path(path).read_text(encoding="utf-8"))
