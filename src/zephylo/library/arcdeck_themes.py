"""Shared ArcDeck asset catalog and bounded appearance resolution."""

from dataclasses import dataclass
from pathlib import Path
import json

from zephylo.contracts.blueprint import ArcDeckAppearance, normalize_arcdeck_fields

ASSETS = Path(__file__).with_name("arcdeck_assets")
CATALOG = json.loads((ASSETS / "catalog.json").read_text(encoding="utf-8"))
GENES = {
    "arcdeck_theme": tuple(CATALOG["styles"]),
    "arcdeck_pptx_theme": tuple(CATALOG["pptx_themes"]),
    "arcdeck_design": tuple(design["value"] for design in CATALOG["decorations"]),
    "arcdeck_pptx_template": tuple(map(int, CATALOG["masters"])),
    "arcdeck_palette": ("rotate", *CATALOG["palettes"]),
}


def validated_genes(values):
    """Return only exact, registered ArcDeck choices."""
    values = normalize_arcdeck_fields(values)
    return {
        key: values[key] for key, choices in GENES.items()
        if key in values and type(values[key]) is type(choices[0]) and values[key] in choices
    }


def discipline_genes(discipline):
    """Seed searches with reproducible discipline-specific combinations."""
    choices = {
        "cv_3d": ("ocean", "blue_pro", 1, 4),
        "llm_systems": ("dark", "charcoal_teal", 3, 2),
        "ai4science_bio": ("warm", "crimson", 4, 5),
    }
    style, theme, decor, master = choices.get(discipline, ("ocean", "blue_pro", 1, 1))
    return {
        "arcdeck_theme": style,
        "arcdeck_pptx_theme": theme,
        "arcdeck_design": decor,
        "arcdeck_pptx_template": master,
        "arcdeck_palette": "rotate",
    }


def resolve_appearance(appearance, slide_number, cover):
    """Resolve shared HTML and PowerPoint color tokens."""
    style = CATALOG["styles"][appearance.arcdeck_theme]
    colors = style["colors"]
    skin = CATALOG["pptx_themes"][appearance.arcdeck_pptx_theme]["colors"]
    names = tuple(CATALOG["palettes"])
    rotation = appearance.arcdeck_palette
    index = max(0, slide_number - 2)
    name = names[index % len(names)] if rotation == "rotate" else rotation
    panel = CATALOG["palettes"][name]
    dark = appearance.arcdeck_theme == "dark"
    return {
        "canvas": colors["navy"] if cover else colors["bg"],
        "cover_end": colors["deep"],
        "ink": colors["wh"] if cover else colors["tx"],
        "muted": "DCE7F1" if cover else colors["txM"],
        "accent": colors["accLt"] if cover or dark else colors["pri"] if appearance.arcdeck_theme == "ocean" else {
            "minimal": "B9293B", "warm": "9E402B",
        }.get(appearance.arcdeck_theme, colors["acc"]),
        "card": colors["card"],
        "table_highlight": (skin["accentMist"] if not dark else "39394D"),
        "rule": colors["div"],
        "primitive_ink": panel["dark"],
        "primitive_card": panel["bg"],
        "primitive_edge": panel["primary"],
        "head_font": style["head_font"],
        "body_font": style["body_font"],
        "rail": skin["accent"],
        "rail_secondary": CATALOG["masters"][str(appearance.arcdeck_pptx_template)]["accent"],
        "palette": name,
    }


@dataclass(frozen=True)
class Ornament:
    """Shared geometry in the perimeter of a 1280×720 canvas."""

    shape: str
    x: int
    y: int
    width: int
    height: int
    color: str
    second: str = ""
    opacity: int = 100
    outline: bool = False


def ornaments(style, colors, cover):
    """Constrain every ornament to a margin disjoint from the content rectangle."""
    a, b = colors["rail"], colors["rail_secondary"]
    styles = (
        (Ornament("ellipse", 10, 9, 29, 29, a, opacity=55, outline=True),
         Ornament("ellipse", 17, 666, 25, 25, b, opacity=38),
         Ornament("ellipse", 1245, 19, 23, 23, a, opacity=50)),
        (Ornament("rect", 17, 147 if cover else 105, 13, 176, a),
         Ornament("rect", 17, 335 if cover else 293, 13, 176, b),
         Ornament("rect", 0, 0, 1280, 6, a, b)),
        (Ornament("rect", 0, 0, 1280, 12, "DF765D", "F3B54D"),
         Ornament("rect", 0, 707, 1280, 13, "E8AB85", a, 65)),
        (Ornament("rect", 0, 0, 1280, 10, "47DFC0", "8869EA"),
         Ornament("ellipse", 1242, 18, 31, 31, "57E8DD", opacity=68, outline=True),
         Ornament("rect", 16, 87, 5, 386, "57E8DD", "8869EA", 65)),
        (Ornament("rect", 24, 14, 32, 3, "168275"),
         Ornament("rect", 24, 15, 3, 35, "168275"),
         Ornament("rect", 1253, 670, 3, 34, "168275"),
         Ornament("rect", 1224, 701, 32, 3, "168275")),
        (Ornament("rect", 0, 0, 1280, 10, a, b, 46),
         Ornament("ellipse", 8, 54, 34, 34, a, opacity=29),
         Ornament("ellipse", 1242, 648, 33, 33, b, opacity=32),
         Ornament("rect", 0, 708, 1280, 12, b, a, 25)),
    )
    return (*styles[style], Ornament("rect", 1148, 712, 80, 4, b))
