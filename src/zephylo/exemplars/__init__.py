"""Read-only bridge to curated top-venue Poster / PPTX / Web / Video exemplar corpora."""

from zephylo.exemplars.hub import (
    PAPER2X_DATA,
    PosterStyleSpec,
    hub_overview,
    list_modality_exemplars,
    match_poster_exemplar,
    resolve_exemplar_media,
)

__all__ = [
    "PAPER2X_DATA",
    "PosterStyleSpec",
    "hub_overview",
    "list_modality_exemplars",
    "match_poster_exemplar",
    "resolve_exemplar_media",
]
