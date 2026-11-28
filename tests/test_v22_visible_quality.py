"""Regression checks for the visible slide copy and composition gates."""

from zephylo.contracts.blueprint import DeckBlueprint, SlideBlueprint
from zephylo.library.slide_templates import evaluate_carp_plus
from zephylo.library.visual_primitives import render_native_table, render_visual_element
from zephylo.narrative.slide_quality import clean_pdf_text, visible_issues
from zephylo.renderers.deck_html import render_single_slide


def test_layout_scores_penalize_all_reported_copy_defects():
    slide = SlideBlueprint(
        slide_number=1, archetype="results", template_id="T1_TextOnly",
        title="4.1. Camera Pose Estimation", takeaway="VGGT outperforms competing meth7 ods",
        bullets=["A copied paper line [45]…"],
        visual_element="banner_quote",
        visual_items=[{"label": "Claim", "sublabel": "VGGT outperforms competing meth7 ods"}],
        source_ids=["page_7"],
    )
    score = evaluate_carp_plus(DeckBlueprint(title="Review", slides=[slide]))
    assert score["overall"] < .8
    assert {"section_heading", "page_word_splice", "citation_fragment", "truncation", "repeated_visual_copy"} <= {
        item["kind"] for item in score["visible_copy_issues"]
    }


def test_pdf_splices_and_figure_word_boundaries():
    assert clean_pdf_text("competing meth7 ods and Structure-fromMotion") == (
        "competing methods and structure-from-motion"
    )
    assert "CO3Dv2" == clean_pdf_text("CO3Dv2")


def test_cards_do_not_replay_takeaway_and_bullets_have_real_bold_runs():
    slide = SlideBlueprint(
        slide_number=2, archetype="overview", template_id="T1_TextOnly",
        title="One network predicts multiple geometry outputs",
        takeaway="The network predicts geometry from RGB views.",
        bullets=["**Camera pose:** A shared backbone supports task-specific predictions."],
        visual_element="stats_callout", visual_items=[{"label": "AUC@30 in Re10K", "sublabel": "93.5"}],
    )
    assert not visible_issues(slide.title, slide.takeaway, slide.bullets, slide.visual_items, require_anchors=True)
    rendered = render_single_slide(slide, 10)
    assert "<strong>Camera pose:</strong>" in rendered
    assert rendered.count(slide.takeaway) == 1
    assert slide.takeaway not in render_visual_element("banner_quote", [], slide.takeaway)
    assert ">93.5<" in rendered


def test_native_table_uses_complete_caption_sentence():
    html = render_native_table({
        "caption": "Table 1. Pose accuracy across held-out scenes. None of the methods used ground truth.",
        "headers": ["Method", "AUC"], "rows": [["VGGT", "93.5"]],
    })
    assert "Table 1. Pose accuracy across held-out scenes." in html
    assert "None of the" not in html
