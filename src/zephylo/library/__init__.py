"""Zephylo v2.0 Pattern Library: 14 Slide Templates, 18 Visual Primitives & Dialects."""

from zephylo.library.slide_templates import (
    DIALECTS,
    SLIDE_TEMPLATES,
    build_deck_blueprint,
    evaluate_carp_plus,
    select_template,
)
from zephylo.library.visual_primitives import (
    VISUAL_PRIMITIVE_TYPES,
    render_native_table,
    render_svg_bar_chart,
    render_visual_element,
)

__all__ = [
    "DIALECTS",
    "SLIDE_TEMPLATES",
    "VISUAL_PRIMITIVE_TYPES",
    "build_deck_blueprint",
    "evaluate_carp_plus",
    "render_native_table",
    "render_svg_bar_chart",
    "render_visual_element",
    "select_template",
]
