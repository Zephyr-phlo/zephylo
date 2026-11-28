"""Verify native master relationships, shared perimeter geometry, and controlled themes."""

import json
from pathlib import Path

from pptx import Presentation
import pytest

from zephylo.contracts.blueprint import DeckBlueprint, PresentationIntent, SlideBlueprint
from zephylo.library.arcdeck_themes import ASSETS, CATALOG, ArcDeckAppearance, ornaments, resolve_appearance, validated_genes
from zephylo.renderers.deck_html import render_deck
from zephylo.renderers.pptx_exporter import export_deck_pptx
from zephylo.spatial.engine import SpatialEngine


@pytest.mark.parametrize("master", range(1, 9))
def test_arcdeck_matrix_html_and_native_master(tmp_path, master):
    style = tuple(CATALOG["styles"])[(master - 1) % 4]
    backend = tuple(CATALOG["pptx_themes"])[(master - 1) % 4]
    decor = (master - 1) % 6
    appearance = ArcDeckAppearance(arcdeck_theme=style, arcdeck_pptx_theme=backend,
                                   arcdeck_design=decor, arcdeck_pptx_template=master)
    cover = SlideBlueprint(slide_number=1, archetype="title", template_id="T19_TitleSection",
                           title="Geometry from sparse observations", takeaway="A shared transformer predicts scene geometry.",
                           source_ids=["p1"], speaker_notes="Welcome to the talk.")
    body = SlideBlueprint(slide_number=2, archetype="results", template_id="T4_ImageTop",
                          title="A single pass improves pose prediction", takeaway="The evaluation holds the input size fixed.",
                          bullets=["**Baseline:** Both models use the same ten views."],
                          table_data={"headers": ["Method", "Score"], "rows": [["Baseline", "78"], ["Variant", "93"]]},
                          source_ids=["p2"], speaker_notes="Scores are computed for the same evaluation.")
    deck = DeckBlueprint(title=cover.title, intent=PresentationIntent(appearance=appearance), slides=[cover, body])
    target = tmp_path / "slide"
    render_deck(deck, target)
    raw = json.loads((target / "deck_blueprint.json").read_text())
    assert raw["intent"]["appearance"]["arcdeck_pptx_template"] == master
    assert (ASSETS / CATALOG["masters"][str(master)]["preview"]).is_file()
    for slide in deck.slides:
        path = target / f"slide_{slide.slide_number:02d}.html"
        html = path.read_text()
        assert f'data-master="{master}"' in html and f'data-decoration="{decor}"' in html
        assert SpatialEngine().check(path, "slide").blockers == 0
    pptx = export_deck_pptx(deck, target / "test.pptx", assets_root=tmp_path)
    native = Presentation(pptx)
    assert [s.slide_layout.name for s in native.slides] == ["Title Slide", "T4_ImageTop"]
    assert all(not list(s.placeholders) for s in native.slides)
    assert any(shape.has_table for shape in native.slides[1].shapes)
    for slide in native.slides:
        assert slide.has_notes_slide
        edge = [shape for shape in slide.shapes if shape.name == "ArcDeck perimeter ornament"]
        assert edge
        for shape in edge:
            x, y, w, h = [n / 9525 for n in (shape.left, shape.top, shape.width, shape.height)]
            assert (x + w <= 52 or x >= 1230 or y + h <= 24 or y >= 698)
    assert all(str(asset["file"]).endswith(".pptx") for asset in CATALOG["masters"].values())


def test_rotation_and_source_choices():
    a = ArcDeckAppearance()
    assert [resolve_appearance(a, n, False)["palette"] for n in range(2, 8)] == [
        "blue", "teal", "purple", "amber", "rose", "blue",
    ]
    assert validated_genes({"arcdeck_design": True, "arcdeck_pptx_template": 9, "arcdeck_theme": "warm"}) == {
        "arcdeck_theme": "warm",
    }
    assert len({x["accent"] for x in CATALOG["masters"].values()}) == 8
    for style in range(6):
        for o in ornaments(style, resolve_appearance(a, 2, False), False):
            assert o.x + o.width <= 52 or o.x >= 1224 or o.y + o.height <= 24 or o.y >= 698


def test_fourteen_native_layouts_and_eighteen_native_primitives(tmp_path):
    from PIL import Image
    from zephylo.library import SLIDE_TEMPLATES, VISUAL_PRIMITIVE_TYPES

    appearance = ArcDeckAppearance(arcdeck_theme="warm", arcdeck_pptx_template=8, arcdeck_design=5)
    Image.new("RGB", (450, 250), "#5786A1").save(tmp_path / "figure.png")
    slides = []
    for index, (key, spec) in enumerate(SLIDE_TEMPLATES.items(), 1):
        cover = key == "T19_TitleSection"
        images = ["figure.png"] * spec.max_images
        slides.append(SlideBlueprint(
            slide_number=index, archetype="title" if cover else "method", template_id=key,
            title="Calibration improves input alignment",
            takeaway="The calibration step uses a fixed reference frame." if key != "T9_4Img_2x2Grid" else "",
            bullets=[] if key == "T9_4Img_2x2Grid" else ["**Dataset:** The same views are used across variants."],
            figure_paths=images, figure_captions=["Original source figure."] * len(images),
            source_ids=["page_1"], speaker_notes="Source evidence is visible.",
        ))
    for kind in VISUAL_PRIMITIVE_TYPES:
        slides.append(SlideBlueprint(
            slide_number=len(slides) + 1, archetype="method", template_id="T1_TextOnly",
            title="The algorithm preserves camera registration", takeaway="Output is defined in a shared frame.",
            bullets=["**Registration:** Coordinates use the same origin."],
            visual_element=kind, visual_items=[
                {"label": "Input views", "sublabel": "Calibrated cameras"},
                {"label": "Output maps", "sublabel": "Shared coordinates"},
            ], source_ids=["page_1"], speaker_notes="Explain the mapping.",
        ))
    deck = DeckBlueprint(title="Catalog verification", intent=PresentationIntent(appearance=appearance), slides=slides)
    html = render_deck(deck, tmp_path / "slides")
    native = Presentation(export_deck_pptx(deck, tmp_path / "catalog.pptx", assets_root=tmp_path))
    for slide, power, filename in zip(slides, native.slides, html["slides"], strict=True):
        assert power.slide_layout.name == ("Title Slide" if slide.archetype == "title" else slide.template_id)
        if slide.figure_paths:
            assert sum(shape.shape_type == 13 for shape in power.shapes) == len(slide.figure_paths)
        if slide.visual_element:
            assert "ve-box" in (tmp_path / "slides" / filename).read_text()
            assert any(shape.name == "ArcDeck primitive card" for shape in power.shapes)


def test_studio_preview_uses_requested_preset(tmp_path, monkeypatch):
    import threading
    from urllib.request import urlopen

    from zephylo.web import registry
    from zephylo.web.server import make_server

    run = {"id": "arcdeck-test", "roots": {"run": tmp_path}}
    monkeypatch.setattr(registry, "runs", lambda: {run["id"]: run})
    slide = SlideBlueprint(slide_number=1, archetype="title", template_id="T19_TitleSection",
                           title="A verified conference talk")
    render_deck(DeckBlueprint(title=slide.title, intent=PresentationIntent(), slides=[slide]), tmp_path / "slides")
    server = make_server(port=0)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        with urlopen(base + "/api/arcdeck") as response:
            assert len(json.load(response)["masters"]) == 8
        with urlopen(base + "/arcdeck-assets/template8.png") as response:
            assert response.read(8) == b"\x89PNG\r\n\x1a\n"
        with urlopen(base + "/api/runs/arcdeck-test/arcdeck-preview?arcdeck_pptx_template=8&arcdeck_theme=dark&arcdeck_design=3") as response:
            result = json.load(response)
        assert result["appearance"]["arcdeck_pptx_template"] == 8
        assert 'data-decoration="3"' in result["html"]
        assert "--arc-canvas:#16161A" in result["html"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_rsi_can_select_finite_arcdeck_genes_and_reject_unknown_choices():
    from zephylo.pipeline.brains import reflect_space_evolution

    class Client:
        offline = False
        provider = "test"
        last_status = "online"

        def complete_json(self, *args, **kwargs):
            return {"v2_genes": {
                "arcdeck_theme": "dark", "arcdeck_pptx_theme": "crimson", "arcdeck_design": 5,
                "arcdeck_pptx_template": 8, "arcdeck_palette": "unknown",
            }}

    reflection = reflect_space_evolution(modality="slide", config_rules=("Rule",), traces=[],
                                         spatial_evidence=[], preferences={}, feedback=[], client=Client())
    genes = reflection["v2_genes"]
    assert (genes["arcdeck_theme"], genes["arcdeck_pptx_theme"], genes["arcdeck_design"],
            genes["arcdeck_pptx_template"], genes["arcdeck_palette"]) == ("dark", "crimson", 5, 8, "rotate")


def test_perimeter_probe_rejects_an_ornament_on_the_title(tmp_path):
    from zephylo.renderers.deck_html import render_single_slide

    slide = SlideBlueprint(slide_number=1, archetype="title", template_id="T19_TitleSection",
                           title="A source-grounded reconstruction method")
    html = render_single_slide(slide, 1, appearance=ArcDeckAppearance())
    path = tmp_path / "slide_01.html"
    inject = '<i class="arc-ornament" style="left:50px;top:0;width:800px;height:640px"></i>'
    path.write_text(html.replace('<div class="arc-ornaments" aria-hidden="true">',
                                 '<div class="arc-ornaments" aria-hidden="true">' + inject))
    report = SpatialEngine().check(path, "slide")
    assert any("intersects protected content" in item.message for item in report.violations)

def test_arcdeck_canonical_ids_and_legacy_choices():
    assert tuple(CATALOG["pptx_themes"]) == ("blue_pro", "charcoal_teal", "crimson", "slate_rose")
    assert [(row["id"], row["value"]) for row in CATALOG["decorations"]] == [
        (f"design_{index}", index) for index in range(6)
    ]
    old = {"arcdeck_pptx_theme": 1, "arcdeck_decoration": 5, "arcdeck_master": 8}
    expected = {"arcdeck_pptx_theme": "charcoal_teal", "arcdeck_design": 5, "arcdeck_pptx_template": 8}
    assert validated_genes(old) == expected
    assert ArcDeckAppearance.model_validate(old).model_dump(include=set(expected)) == expected
    assert ArcDeckAppearance(pptx_template=8).arcdeck_pptx_template == 8
