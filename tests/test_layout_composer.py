from types import SimpleNamespace

import pytest
from playwright.sync_api import sync_playwright
from pptx import Presentation

from zephylo.library.layout_composer import (
    assign_exhibits, bind_slide_exhibits, bound_exhibit_payload, compile_dispositions, maximum_weight_assignment, measure_layout,
    refine_rendered_layout, solve_geometry, valid_node_label,
)
from zephylo.library.slide_templates import build_deck_blueprint
from zephylo.renderers.deck_html import render_deck
from zephylo.renderers.pptx_exporter import export_deck_pptx


def slide(title="Image patches preserve their locality", **fields):
    return {"title": title, "takeaway": "The design retains local information.",
            "archetype": "method", "bullets": ["**Inputs:** Expose distinct regions to the encoder."], **fields}


def local_tree(relation):
    paragraphs = {
        "m_0": "Patch Flatten computes a sequence of low dimensional vectors.",
        "m_1": "Linear Projection produces dense patch embeddings for the encoder.",
        "m_2": "Transformer Encoder uses global attention across input embeddings.",
    }
    return {"paragraphs": paragraphs, "root": "g2", "groups": {
        "g1": {"type": "multinuc", "relation": "joint", "left": "m_0", "right": "m_1"},
        "g2": {"type": "multinuc", "relation": relation, "left": "g1", "right": "m_2"},
    }}


def test_hungarian_finds_global_optimum_and_abstains():
    assert set(maximum_weight_assignment([[.9, .8], [.77, 0], [0, 0]])) == {(0, 1), (1, 0)}
    assert maximum_weight_assignment([[0, 0]]) == []


def test_unique_assets_and_unrelated_table_is_not_eligible():
    a = slide("GPT-2 language modeling throughput", archetype="results",
              takeaway="GPT-2 validation perplexity with autoregressive language modeling", source_ids=["page_5"])
    b = slide("Long document classification improves F1", archetype="results",
              takeaway="Long document classification evaluation micro F1", source_ids=["page_5"])
    table = {"id": "table_a", "caption": "Table 5: Long document classification evaluation",
             "headers": ["Dataset", "F1"], "rows": [["IMDB", "33.0"]], "page": 5}
    assignments = assign_exhibits([a, b, b], [], [table, dict(table, id="table_duplicates")], {})
    assert len(assignments) == 1
    assert set(assignments).issubset({1, 2})
    assert next(iter(assignments.values()))[0][1]["id"] == "table_a"


def test_table_requires_a_source_caption_and_primary_claim_relevance():
    main = slide("Longer context improves GPT-2 perplexity", archetype="results",
                 takeaway="GPT-2 achieves lower perplexity at longer context lengths")
    main["bullets"] += ["Long document classification evaluation improves micro F1 on ECtHR."]
    table = {"id": "table_5", "caption": "Table 5: Long document classification evaluation",
             "headers": ["Dataset", "Macro F1"], "rows": [["ECtHR", "0.5"]], "page": 5}
    assert assign_exhibits([main], [], [table], {}) == {}
    valid = slide("ECtHR improves for long document classification", archetype="results",
                  takeaway="Long document classification evaluation measures macro F1")
    assert assign_exhibits([valid], [], [table], {})[0][0][1] == table
    fragment = dict(table, caption="Table on page 5")
    assert assign_exhibits([valid], [], [fragment], {}) == {}


def test_two_image_slots_never_reuse_a_logical_figure():
    method = slide("Patch flatten, linear projection and encoder attention",
                   takeaway="Patch flatten and linear projection precede encoder attention",
                   source_ids=["page_2"])
    assets = [
        {"id": "img1a", "caption": "Figure 1: Patch flatten and linear projection architecture", "page": 2},
        {"id": "img1b", "caption": "Fig. 1: Patch flatten and linear projection architecture", "page": 2},
        {"id": "img2", "caption": "Figure 2: Encoder attention and linear projection architecture", "page": 2},
    ]
    records = assign_exhibits([method], assets, [], {})
    assert {row[1]["id"] for row in records[0]} == {"img1a", "img2"}
    assert len(records[0]) == 2


def test_local_sequence_compiles_into_distinct_adjacent_grammars():
    tree = local_tree("sequence")
    body = slide(paragraph_ids=list(tree["paragraphs"]))
    result = compile_dispositions([body, body], [tree], {})
    assert [result[i][0] for i in result] == ["process_flow", "timeline"]
    assert [node["label"] for node in result[0][1]] == ["Patch Flatten", "Linear Projection", "Transformer Encoder"]
    assert result[0][2] == "sequence"


def test_local_contrast_rejects_generic_nodes_and_uses_supported_polarity():
    tree = local_tree("contrast")
    drafts = [
        {"label": "Evidence 1", "sublabel": "a sequence of low dimensional vectors", "paragraph_id": "m_0"},
        {"label": "Patch Flatten", "sublabel": "sequence of low dimensional vectors", "paragraph_id": "m_0",
         "tone": "negative"},
        {"label": "Linear Projection", "sublabel": "dense patch embeddings for the encoder", "paragraph_id": "m_1",
         "tone": "positive"},
        {"label": "Transformer Encoder", "sublabel": "global attention across input embeddings", "paragraph_id": "m_2"},
    ]
    client = SimpleNamespace(offline=False, complete_json=lambda *_args, **_kwargs: {"0": drafts})
    result = compile_dispositions([slide(paragraph_ids=list(tree["paragraphs"]))], [tree], {}, client)
    kind, nodes, relation = result[0]
    assert kind == "comparison" and relation == "contrast"
    assert len(nodes) == 3
    assert all(node["label"] != "Evidence 1" for node in nodes)


def test_geometry_accounts_for_aspect_and_text_lines():
    data = slide()
    wide = [("figure", {"aspect_ratio": 2.3}, .6)]
    portrait = [("figure", {"aspect_ratio": .85}, .6)]
    _, sparse = solve_geometry(data, None, wide, 0)
    _, dense = solve_geometry(dict(data, bullets=data["bullets"] * 5), None, wide, 0)
    assert sparse.position == "top" and .54 <= dense.fraction < sparse.fraction <= .64
    assert solve_geometry(data, None, portrait, 0, "left")[1].position == "right"
    assert solve_geometry(data, None, portrait, 0, "right")[1].position == "left"


def test_measured_chromium_and_native_pptx_share_geometry(tmp_path):
    tree = local_tree("sequence")
    deck = build_deck_blueprint({"title": "Test", "slides": [
        slide("Example report", archetype="title"),
        slide("An attention architecture preserves locality while allowing independent encoding of dense, "
              "overlapping image regions across several scales", paragraph_ids=list(tree["paragraphs"])),
    ]}, rst_trees=[tree])
    render_deck(deck, tmp_path)
    deck, report = refine_rendered_layout(deck, tmp_path, SimpleNamespace(accent="#4338CA"))
    pptx = export_deck_pptx(deck, tmp_path / "deck.pptx", assets_root=tmp_path)
    native = list(Presentation(pptx).slides[1].shapes)
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto((tmp_path / "slide_02.html").as_uri())
        boxes = page.locator("[data-layout-node]").evaluate_all(
            "nodes => nodes.map(el => {const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height];})")
        assert measure_layout(page) == report["slides"][1]["after"]
        title, header = (page.locator(selector).bounding_box() for selector in ("header h1", "header"))
        assert title["y"] + title["height"] <= header["y"] + header["height"] - 4
        browser.close()
    nodes = [shape for shape in native if shape.name.endswith("LayoutComposer node")]
    assert len(nodes) == len(boxes) == 3
    for shape, html, planned in zip(nodes, boxes, deck.slides[1].layout_params.node_boxes):
        pptx_box = [getattr(shape, field) / 9525 for field in ("left", "top", "width", "height")]
        assert html == pytest.approx(planned, abs=.02)
        assert pptx_box == pytest.approx(planned, abs=.02)
        assert shape.has_text_frame
    assert len([shape for shape in native if shape.name == "LayoutComposer connector"]) == 2
    title = next(shape for shape in native if shape.name == "LayoutComposer title")
    divider = next(shape for shape in native if shape.name == "LayoutComposer header divider")
    assert title.top + title.height < divider.top


def test_node_label_rejects_formula_shards_and_clause_fragments():
    for label in ("S P RN Nto", "S P RN", "li lTrof size Breach", "Since", "While attention", "Although", "However",
                  "Moreover", "Because", "Therefore", "Thus", "Hence", "Given matrix tiles",
                  "Evidence 1", "Attention computes", "feedforward layer where K", "1x1"):
        assert not valid_node_label(label), label
    for label in ("SRAM", "GPT-2 small", "IO-aware scheduling", "AUC@30", "5-shot accuracy",
                  "QKV projections", "Ground Truth Coordinate Normalization", "depth map",
                  "point map estimation", "pre-training compute", "inference costs"):
        assert valid_node_label(label), label


def test_after_t4_prefers_side_chart_and_moderately_wide_figure():
    chart = {"headers": ["Method", "AUC"], "rows": [["Baseline", "80"], ["Ours", "90"]]}
    previous = ["T4_ImageTop"]
    cases = ([("table", chart, .7)], [("figure", {"aspect_ratio": 2.1}, .7)])
    for assets in cases:
        name, params = solve_geometry(slide(archetype="results"), None, assets, 0,
                                      previous_templates=previous)
        assert (name, params.position) == ("T2_ImageRight", "right")
        name, params = solve_geometry(slide(archetype="results"), None, assets, 0,
                                      adjustment=-.045, position_override=params.position)
        assert (name, params.position) == ("T2_ImageRight", "right")
    wide = [("figure", {"aspect_ratio": 4.0}, .7)]
    assert solve_geometry(slide(), None, wide, 0, previous_templates=previous)[0] == "T4_ImageTop"
    assert solve_geometry(slide(), None, wide, 0, previous_templates=previous * 2)[0] == "T2_ImageRight"


def test_blueprint_uses_the_exact_exhibit_selection_reviewed_by_a8():
    chart = {"id": "table_3", "caption": "Table 3: Document classification with Long Context",
             "headers": ["Method", "Document F1"], "rows": [["Baseline", "57"], ["Ours", "64"]], "page": 5}
    draft = [slide("Longer context improves GPT-2 perplexity", archetype="results",
                   matched_tables=[chart], matched_figures=[]),
             slide("Document classification improves with long context", archetype="results",
                   takeaway="Document classification uses longer context.", matched_tables=[], matched_figures=[])]
    bind_slide_exhibits(draft, [], [], [chart])
    assert bound_exhibit_payload(draft[0]) == {"figures": [], "visible_tables": [], "visible_charts": []}
    payload = bound_exhibit_payload(draft[1])
    assert payload["visible_charts"][0]["raw"] == ["57", "64"]
    assert not payload["visible_tables"]
    # The renderer receives the same frozen refs even if its search pool changes.
    blueprint = build_deck_blueprint({"slides": draft}, rst_trees=[])
    assert not blueprint.slides[0].layout_assets
    assert blueprint.slides[1].layout_assets[0]["identity"] == payload["visible_charts"][0]["identity"]


def test_math_dense_evidence_recovers_source_named_operations():
    evidence = {"math_1": "For numerical stability use softmax(x). Within a block compute "
                          "rowmax(S) and rowsum(P)."}
    drafted = slide("Block normalization preserves global statistics",
                    takeaway="Merge key blocks with shared scaling.", paragraph_ids=list(evidence))
    kind, nodes, _ = compile_dispositions([drafted], [{"paragraphs": evidence}], {})[0]
    assert kind
    assert {node["label"] for node in nodes} == {"softmax", "rowmax", "rowsum"}
    assert {node["paragraph_id"] for node in nodes} == {"math_1"}


def test_online_diagram_reduces_source_grounded_label_to_noun_phrase():
    tree = local_tree("joint")
    tree["paragraphs"]["m_0"] = (
        "Feedforward layer where K determines the number of output classes."
    )
    authored = [
        {"label": "Feedforward layer where K", "sublabel": "Determines the number of output classes", "paragraph_id": "m_0"},
        {"label": "Linear Projection", "sublabel": "dense patch embeddings for the encoder", "paragraph_id": "m_1"},
        {"label": "Transformer Encoder", "sublabel": "global attention across input embeddings", "paragraph_id": "m_2"},
    ]
    client = SimpleNamespace(offline=False, complete_json=lambda *_args, **_kwargs: {"0": authored})
    _, nodes, _ = compile_dispositions([slide(paragraph_ids=list(tree["paragraphs"]))], [tree], {}, client)[0]
    assert nodes[0]["label"] == "Feedforward layer"
