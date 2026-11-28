import pymupdf
from pptx import Presentation

from zephylo.contracts.blueprint import DeckBlueprint, PresentationIntent, SlideBlueprint
from zephylo.library.result_exhibits import comparison_chart
from zephylo.narrative.commitment_coverage import bind_requirements, place_requirements
from zephylo.narrative.pdf_extractor import _join_confirmed_title_wraps
from zephylo.narrative.pdf_figures import figure_regions
from zephylo.renderers.deck_html import render_single_slide
from zephylo.renderers.pptx_exporter import export_deck_pptx
from zephylo.spatial.engine import SpatialEngine


def test_original_result_table_has_aligned_html_and_native_chart(tmp_path):
    table = {"headers": ["Model", "Success rate"], "rows": [["Ours", "30%"], ["Zero baseline", "0%"]],
             "caption": "Table 1. Results on the held-out set."}
    chart = comparison_chart(table)
    assert chart["own"] == [True, False]
    assert chart["values"] == [30, 0]
    assert comparison_chart({**table, "rows": [["Baseline A", "30%"], ["Baseline B", "20%"]]}) is None
    assert comparison_chart({**table, "rows": [["Ours", "-30%"], ["Baseline", "20%"]]}) is None
    slide = SlideBlueprint(slide_number=1, archetype="results", template_id="T4_ImageTop",
                           title="Ours records 30% against the baseline", table_data=table, speaker_notes="Explain.")
    html = render_single_slide(slide, 1)
    assert "data-metric-emphasis>30%</span>" in html
    assert 'class="author-bar"' in html and 'class="baseline-bar"' in html
    page = tmp_path / "result.html"
    page.write_text(html)
    report = SpatialEngine().check(page, "slide")
    assert [value for key, value in report.measurements.items() if key.endswith(":visible_graphics")] == [1]
    output = export_deck_pptx(DeckBlueprint(title="Results", intent=PresentationIntent(), slides=[slide]),
                              tmp_path / "result.pptx", assets_root=tmp_path)
    native = Presentation(output).slides[0]
    assert next(shape.chart for shape in native.shapes if shape.has_chart).value_axis.minimum_scale == 0
    assert "Zero baseline | 0%" in native.notes_slide.notes_text_frame.text


def test_vector_region_uses_caption_and_excludes_previous_body(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((100, 96), "The prior paragraph ends with body text outside the chart.")
        page.insert_text((100, 111), "This preceding discussion should stay outside the extracted crop.")
        page.draw_rect(pymupdf.Rect(100, 135, 310, 229), color=(0, 0, 0))
        page.draw_line((110, 175), (299, 159))
        page.insert_text((100, 252), "Fig. 1: Accuracy by model.")
        page.insert_text((100, 292), "Figure 1 shows accuracy without opening a second exhibit.")
        blocks = [row for row in page.get_text("blocks") if row[6] == 0]
        plots = list(figure_regions(page, blocks, []))
    assert len(plots) == 1
    assert plots[0][2] == 1
    assert 113 <= plots[0][0].y0 < 135 and 229 < plots[0][0].y1 < 252


def test_bind_and_place_real_edu_without_discarding_unsupported_requirement():
    proof = "Calibration reduces pose error on the six camera benchmark."
    talk = {"must_include": [{"text": proof, "source_ids": ["page_2"]},
                             {"text": "Calibration is 90% faster.", "source_ids": ["page_2"]}]}
    bind_requirements({"talk_contract": talk}, [{"section_id": "results", "paragraphs": {"results_0": proof},
                                                "source_ids": ["page_2"]}], [], [])
    assert talk["must_include"][0]["evidence"]["id"] == "results_0"
    assert len(talk["speaker_notes_only"]) == 1
    slide = {"slide_id": "results", "paragraph_ids": ["results_0"], "source_ids": ["page_2"],
             "title": "Measuring calibration", "takeaway": "Evaluate an independent camera set.",
             "bullets": [], "matched_tables": [], "matched_figures": []}
    assert place_requirements([{}, slide], talk, {}, {})[0]["status"] == "placed"
    assert slide["bullets"] == ["**Evidence:** " + proof]



def test_title_wraps_require_a_confirmed_spelling():
    assert _join_confirmed_title_wraps("LARGE LAN-\n GUAGE MODELS", "A language model") == "LARGE LANGUAGE MODELS"
    source = "We use low-rank updates."
    assert _join_confirmed_title_wraps("LOW-\nRANK UPDATES", source) == "LOW-\nRANK UPDATES"
