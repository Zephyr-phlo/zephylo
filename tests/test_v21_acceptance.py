"""Zephylo v2.1 acceptance against the shipped PDFs and live Chromium."""

import io
import json
from pathlib import Path
import re
import tokenize

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
import pytest

from zephylo.narrative.deck_refiner import plan_and_refine_deck
from zephylo.narrative.pdf_extractor import segment_sections
from zephylo.contracts.narrative import Source
from zephylo.pipeline.runner import run_paper_pipeline
from zephylo.spatial.repair_loop import AtomicEdit
from zephylo.spatial.unified_repair import UnifiedRepairController

ROOT = Path(__file__).resolve().parents[1]
PAPERS = {
    "vggt": ("train/cv_vggt_2503.11651.pdf", {"78.9", "93.5", "RealEstate10K", "VGGSfM"}),
    "flashattn": ("val/sys_flashattn_2205.14135.pdf", {"15%", "3×", "MLPerf"}),
}


def load(root, name):
    return json.loads((root / name).read_text())


@pytest.fixture(scope="module", params=PAPERS, ids=PAPERS)
def rendered_pdf(request, tmp_path_factory):
    name = request.param
    pdf, _ = PAPERS[name]
    root = tmp_path_factory.mktemp(name)
    result = run_paper_pipeline(
        ROOT / "benchmarks/papers" / pdf, root, modalities=("slide", "poster"),
        offline=True, rsi_store_dir=root / "rsi",
    )
    assert result["status"] == "complete"
    return name, root, result


def test_paper_evidence_and_full_section_coverage(rendered_pdf):
    name, root, _ = rendered_pdf
    commitments = load(root, "narrative/commitments.json")
    readout = (root / "narrative/commitments.md").read_text()
    assert len(readout) > 600
    assert not re.search(r"\bcore-thesis\b", readout)
    assert all(metric in readout for metric in PAPERS[name][1])
    assert not commitments["missing_evidence"]
    assert commitments["core_claim"]["source_ids"]
    assert len(commitments["narrative_spine"]) == 5
    assert all(s["source_ids"] for s in commitments["narrative_spine"])
    evidence = " ".join(item["text"] for item in commitments["must_avoid"])
    if name == "vggt":
        assert "fisheye" in evidence and "non-rigid" in evidence
        tables = load(root, "narrative/tables.json")
        camera_table = next(table for table in tables if table["caption"].startswith("Table 1. Camera Pose"))
        assert any(row[0].startswith("VGGSfM") and "78.9" in row for row in camera_table["rows"])
        assert any("with BA" in row[0] and "93.5" in row for row in camera_table["rows"])
    sections = load(root, "narrative/section_rst.json")
    extracted = load(root, "narrative/sections.json")
    assert [s["section_id"] for s in sections] == [s["id"] for s in extracted]
    assert {"intro", "method", "experiments", "limitations"} <= {s["section_kind"] for s in sections}
    titles = [s["section_title"] for s in sections]
    assert not any(re.search(r"state-of-the-a|(?:^|\s)(?:fig(?:ure)?|table)\s+\d+|achieves", title, re.I) for title in titles)
    if name == "vggt":
        assert {"4. Experiments", "5. Discussions", "6. Conclusions"} <= set(titles)
        assert {"Method", "Methods"}.isdisjoint(titles)
    else:
        assert {"4 Experiments", "5 Limitations and Future Directions"} <= set(titles)
        assert "CUDA kernel" in evidence and "single GPU" in evidence
        assert "NIH" not in evidence


def test_paper_blueprint_refinement_and_editable_pptx(rendered_pdf):
    _, root, result = rendered_pdf
    deck = load(root, "slides/deck_blueprint.json")
    slides = deck["slides"]
    # A wide source figure and a native table share T4 by design. Information
    # graphics under T1 are visible content too, so check the rendered structures.
    designs = {(item["template_id"], item["visual_element"], bool(item["table_data"])) for item in slides}
    assert len(designs) >= 5
    assert sum(item["template_id"] == "T1_TextOnly" and not item["visual_element"] for item in slides) / len(slides) <= .35
    assert len(deck["carp_score"]["principles"]) == 7
    empirical = [s for s in slides if s["archetype"] in ("results", "ablation")]
    assert any(s["figure_paths"] or s["table_data"] for s in empirical)
    for slide in empirical:
        for figure in slide["figure_paths"]:
            assert (root / figure).stat().st_size > 1000
        if slide["table_data"]:
            assert slide["table_data"]["rows"]
    outline = load(root, "narrative/deck_outline.json")
    reviewed = outline["refinement_rounds"][-1]["reviewed_exhibits"]
    assert len(reviewed) == len(slides)
    for visible, slide in zip(reviewed, slides):
        assert slide["slide_number"] == visible["slide_number"]
        assert {ref["identity"] for ref in slide["layout_assets"]} == {
            ref["identity"] for key in ("figures", "visible_tables", "visible_charts") for ref in visible[key]
        }
    first = outline["refinement_rounds"][0]
    assert first["critique"] and first["revisions_applied"]
    assert all(change["before"] != change["after"] for change in first["revisions_applied"])
    assert len(first["judge"]["scores"]) >= 4
    assert outline["refinement_rounds"][-1]["judge"]["passed"]
    pptx = Presentation(result["pptx"])
    assert len(pptx.slides) == len(slides) >= 8
    assert all(s.notes_slide.notes_text_frame.text.strip() for s in pptx.slides)
    pictures = sum(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for slide in pptx.slides for shape in slide.shapes)
    tables = sum(shape.has_table for slide in pptx.slides for shape in slide.shapes)
    assert pictures == sum(len(slide["figure_paths"]) for slide in slides)
    charts = sum(shape.has_chart for slide in pptx.slides for shape in slide.shapes)
    assert tables + charts == sum(bool(slide["table_data"]) for slide in slides)
    assert pictures + tables + charts > 0


def test_all_pages_get_four_measured_probes_and_rollback_protection(rendered_pdf):
    _, root, _ = rendered_pdf
    reports = load(root, "spatial/issues_report.json")
    traces = load(root, "spatial/repair_trace.json")
    actual = {p.relative_to(root).as_posix() for p in (root / "slides").glob("slide_*.html")}
    assert {report["path"] for report in reports} == actual | {"poster/poster.html"}
    for report in reports:
        assert set(report["probe_modes"]) == {"spatial", "visual", "content", "coherence"}
        assert not report["blockers"]
        assert {"spatial_clean_rate", "occupied_area_ratio", "metric_grounding", "coherence_source_linkage"} <= set(report["scores"])
        issues = [item["issue_id"] for item in report["issues"]]
        assert len(issues) == len(set(issues))
        assert next(event["event"] for event in traces if event["path"] == report["path"]) == "probe"
        assert any(event["event"] == "decision" and event["path"] == report["path"] for event in traces)
    for event in (event for event in traces if event["event"] == "repair"):
        assert event["before"]["measurements"] and event["candidate"]["measurements"]
        assert event["resolved_issue_ids"] or event["introduced_issue_ids"] or event["rolled_back"]
    # Exercise transaction protection on the actual generated slide using the browser.
    path = root / "slides" / "slide_01.html"
    original = path.read_bytes()
    controller = UnifiedRepairController(path, "slide")
    result = controller.step(AtomicEdit(
        old="</head>", new="<style>.cover-box h1{font-size:6px}</style></head>",
        description="Regression check on the measured title slide",
    ))
    assert result["rolled_back"] and result["introduced_issue_ids"]
    assert result["blockers_after"] > result["blockers_before"]
    assert path.read_bytes() == original


def test_extractor_rejects_numbered_caption_fragments():
    source = Source(
        id="page_1", title="Page 1", locator="p. 1",
        excerpt="1 Introduction\nScientific context and experimental goals.\n\n"
        "2\n\nVGGT achieves state-of-the-a\nCaption continuation.\n\n"
        "2 Method\nA method with training and inference.\n\n"
        "3 Experiments\nEvaluation on an independent dataset.\n\n"
        "4 Limitations\nRemaining weaknesses in dynamic scenes.",
    )
    assert [section["kind"] for section in segment_sections([source])] == [
        "intro", "method", "experiments", "limitations",
    ]


def test_concrete_model_critique_reaches_separate_reviser_and_judge():
    class ScriptedClient:
        offline = False
        last_status = "online"

        def __init__(self):
            self.prompts = []

        def complete_json(self, prompt, fallback, **kwargs):
            self.prompts.append(prompt)
            if "You are the Critic" in prompt:
                return {"issues": [{"slide": 2, "message": "State the inference regime in the headline."}]}
            if "You are the Reviser" in prompt:
                return {"patches": [{"slide": 2, "title": "Camera estimation from single-view inputs"}]}
            return {"passed": True, "scores": {"evidence": 1, "arc": 1, "clarity": 1, "delivery": 1}}

    client = ScriptedClient()
    deck = plan_and_refine_deck(
        title="Camera estimation", client=client, matched_assets=[],
        rst_trees=[{"section_id": "intro", "section_title": "Introduction", "section_kind": "intro",
                    "nucleus": "We estimate camera parameters from single-view inputs.",
                    "source_ids": ["page_1"], "satellites": []}],
    )
    assert len(client.prompts) == 3
    assert "State the inference regime" in client.prompts[1]
    assert "Camera estimation from single-view inputs" in client.prompts[2]
    assert deck["passed"]
    assert any(change["field"] == "title" for change in deck["refinement_rounds"][0]["revisions_applied"])


def test_no_python_semicolon_tokens():
    assert not [
        (file, token.start) for file in (ROOT / "src/zephylo").rglob("*.py")
        for token in tokenize.tokenize(io.BytesIO(file.read_bytes()).readline)
        if token.type == tokenize.OP and token.string == ";"
    ]


def test_studio_renders_real_artifacts_at_nodes_02_to_05(rendered_pdf, monkeypatch):
    import threading

    from playwright.sync_api import sync_playwright

    from zephylo.web import registry
    from zephylo.web.server import make_server

    name, root, _ = rendered_pdf
    run = {"id": name, "title": name, "accent": "#0F766E", "roots": {"run": root}}
    monkeypatch.setattr(registry, "runs", lambda: {name: run})
    server = make_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.locator(f'[data-run="{name}"]').first.click()
            for node, text in (
                (2, "量化锚点与对比基线"), (3, "叙事评审与修订"),
                (4, "CARP+ 七项设计评分"), (5, "全页四路探针与修复轨迹"),
            ):
                page.locator(f'[data-node="{node}"]').click()
                page.get_by_role("heading", name=text).wait_for()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("#nodebody .audit-page").count() >= 9
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator("#nodebody .audit-page summary").first.click()
            page.get_by_text("空间 ·", exact=False).first.wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_resume_a_rejected_outline_uses_judges_remaining_feedback():
    class ReviewClient:
        offline = False
        last_status = "online"

        def __init__(self, accept):
            self.accept = accept
            self.calls = []

        def complete_json(self, prompt, fallback, **kwargs):
            self.calls.append(prompt)
            if "You are the Critic" in prompt:
                return {"issues": [{"slide": 2, "message": "Include the input scope in the headline."}]}
            if "You are the Reviser" in prompt:
                return {"patches": [{"slide": 2, "title":
                    "Camera estimation from one input view" if self.accept else "Camera Estimation"}]}
            return {
                "passed": self.accept, "scores": {"evidence": 1, "arc": 1, "clarity": 1, "delivery": 1},
                "unresolved": [] if self.accept else [{"slide": 2, "message": "The single-view condition is still missing."}],
            }

    inputs = {
        "title": "Camera estimation",
        "rst_trees": [{"section_id": "intro", "section_title": "Introduction", "section_kind": "intro",
                       "nucleus": "We can estimate camera parameters from one input view.",
                       "source_ids": ["page_1"], "satellites": []}],
        "matched_assets": [],
        "max_rounds": 1,
    }
    rejected = plan_and_refine_deck(**inputs, client=ReviewClient(accept=False))
    assert not rejected["passed"]
    client = ReviewClient(accept=True)
    result = plan_and_refine_deck(**inputs, client=client, resume_outline=rejected)
    assert result["passed"]
    assert len(client.calls) == 2
    assert "The single-view condition is still missing." in client.calls[0]
    assert result["refinement_rounds"][0] == rejected["refinement_rounds"][0]
    assert result["refinement_rounds"][1]["critic_status"] == "carried_forward"


def test_a3_to_a8_real_pdf_contract_and_discourse(rendered_pdf):
    from collections import Counter
    from zephylo.narrative.contract_review import DIMENSIONS
    from zephylo.narrative.rst_hierarchy import validate_tree

    name, root, _ = rendered_pdf
    contract = load(root, "narrative/commitments.json")
    assert {"snapshot", "talk_contract", "core_content", "narrative_spine", "section_plan"} <= set(contract)
    assert len(contract["core_content"]["key_takeaways"]) == 3
    assert sum(row["suggested_slides"] for row in contract["section_plan"]) == contract["talk_contract"]["target_slides"] - 1
    forest = load(root, "narrative/section_rst.json")
    assert {row["section_id"] for row in forest} == {row["section_id"] for row in contract["section_plan"]}
    assert all(validate_tree(row["root"], row["groups"], row["paragraphs"]) for row in forest)
    assert all(row["paragraph_sources"].keys() == row["paragraphs"].keys() for row in forest)
    assert {node["type"] for row in forest for node in row["groups"].values()} == {"rst", "multinuc"}
    assert any(sum(map(len, row["paragraphs"].values())) > 1250 for row in forest if row["section_kind"] == "experiments")
    outline = load(root, "narrative/deck_outline.json")
    assert all(row["rationale"] and row["paragraph_ids"] and row["source_ids"] for row in outline["slides"])
    body = outline["slides"][1:]
    assert not any(re.match(r"^\d+(?:\.\d+)*\.?\s", row["title"]) for row in body)
    assert all(len(re.findall(r"[\w]+(?:[-'][\w]+)*", bullet)) <= 20 for row in body for bullet in row["bullets"])
    assert all(Counter(row["role"] for row in body)[role] >= 2 for role in ("method", "experiments"))
    assert any(len(row["section_ids"]) > 1 for row in body)
    assert all(row["priority_fixes"] and row["revisions_applied"] for row in outline["refinement_rounds"])
    for row in outline["refinement_rounds"]:
        judge = row["judge"]
        assert set(judge["dimension_scores"]) == set(DIMENSIONS)
        assert judge["score"] >= 7.5 and judge["decision"] == "pass"
    if name == "vggt":
        assert any(row["section_title"] == "5. Discussions" and row["paragraphs"] for row in forest)
