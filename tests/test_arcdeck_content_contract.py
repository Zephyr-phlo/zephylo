"""Validate content contracts, structural revisions and release gates."""

from collections import Counter

from zephylo.narrative.contract_planner import group_sections
from zephylo.narrative.contract_review import DIMENSIONS, apply_budgeted_operations, apply_operations, release_passes, structured_fixes, valid_judgment
from zephylo.narrative.rst_hierarchy import leaves, validate_tree
from zephylo.narrative.section_rst import parse_sections_rst
from zephylo.narrative.slide_quality import visible_issues
from zephylo.narrative.talk_contract import numbers_supported, section_budget


def section(key, role, *paragraphs):
    return {"id": key, "kind": role, "title": key.title(), "source_ids": ["page_2"],
            "text": "\n\n".join(paragraphs), "paragraphs": list(paragraphs)}


def test_rst_keeps_complete_long_source_and_rejects_invalid_tree():
    text = "The method uses an input sequence to estimate geometry. " * 29
    trees = parse_sections_rst([section("method", "method", text,
        "Specifically, the backbone models dependencies in the input.",
        "The third paragraph contrasts two attention arrangements.",
        "However, unsupported camera configurations limit deployment.")])
    tree = trees[0]
    assert tree["paragraphs"]["method_0"] == text.strip()
    assert len(tree["paragraphs"]["method_0"]) > 1250
    assert set(leaves(tree, tree["root"])) == set(tree["paragraphs"])
    assert {node["type"] for node in tree["groups"].values()} == {"rst", "multinuc"}
    assert validate_tree(tree["root"], tree["groups"], tree["paragraphs"])
    assert not validate_tree(tree["root"], tree["groups"] | {tree["root"]: {
        "type": "rst", "relation": "evidence", "nucleus": tree["root"], "satellite": "method_0",
    }}, tree["paragraphs"])

    fragments = section("heads", "method",
        "The prediction outputs are expressed in the first camera reference",
        "frame while the remaining views have no required ordering.",
        "Figure 4. This caption does not form an EDU.")
    fragments["paragraph_sources"] = ["page_4", "page_5", "page_5"]
    healed = parse_sections_rst([fragments])[0]
    assert list(healed["paragraphs"]) == ["heads_0"]
    assert healed["paragraph_sources"]["heads_0"] == ["page_4", "page_5"]
    assert "reference frame" in healed["paragraphs"]["heads_0"]


def test_budget_splits_core_and_combines_context():
    sections = [
        section("intro", "intro", "The introduction explains foundational motivation and its stakes."),
        section("related", "related", "The baseline differs in how it processes the same input."),
        section("method", "method", *(f"Method stage {i} describes geometry processing and explains input scope." for i in range(8))),
        section("experiments", "experiments", *(f"Experiment {i} compares performance under a fixed test protocol." for i in range(8))),
        section("limits", "limitations", "The approach has not been tested on unsupported cameras."),
    ]
    plan = section_budget(sections, 8)
    groups = group_sections(parse_sections_rst(sections), {"section_plan": plan})
    counts = Counter(role for role, _ in groups)
    assert counts["method"] >= 2 and counts["experiments"] >= 2
    assert next(ids for role, ids in groups if role == "intro") == ["intro_0", "related_0"]
    assert len({pid for _, ids in groups for pid in ids}) == 19
    assert sum(row["suggested_slides"] for row in plan) == 7


def test_transaction_executes_split_merge_reorder_with_preserved_inventory():
    base = {"role": "method", "takeaway": "The backbone predicts scene geometry from visual inputs.",
            "title": "The backbone predicts scene geometry", "bullets": ["**Input:** The system uses several calibrated views."],
            "rationale": "Explain the mechanism and prepare its evaluation.", "speaker_notes": "Discuss the evidence aloud.",
            "matched_figures": [], "matched_tables": [], "source_ids": ["page_2"]}
    slides = [{"slide_id": "cover", "slide_number": 1}]
    for i, ids in enumerate((["method_0", "method_1"], ["method_2"], ["method_3"]), 2):
        slides.append({**base, "slide_id": f"beat-{i}", "slide_number": i, "paragraph_ids": ids})
    paragraphs = dict.fromkeys((f"method_{i}" for i in range(4)), "The source describes geometry input.")
    operations = [
        {"operation": "split", "targets": ["beat-2"], "outputs": [
            {"paragraph_ids": ["method_0"], "title": "Visual inputs support geometry prediction"},
            {"paragraph_ids": ["method_1"], "title": "The backbone organizes visual features"}]},
        {"operation": "merge", "targets": ["beat-3", "beat-4"], "outputs": [
            {"paragraph_ids": ["method_2", "method_3"], "title": "The predictions yield complementary geometry outputs"}]},
        {"operation": "reorder", "targets": ["beat-3"], "before_id": "beat-2"},
    ]
    assert not structured_fixes(operations, slides)
    assert structured_fixes(operations, slides, require_issue=False) == operations
    revised, trace, rejected = apply_operations(slides, operations, paragraphs, lambda _: "", {"method": ["page_2"]})
    assert not rejected
    assert [change["operation"] for change in trace] == ["split", "merge", "reorder"]
    assert Counter(pid for slide in revised[1:] for pid in slide["paragraph_ids"]) == Counter(paragraphs.keys())
    assert len(revised) == len(slides)
    independent = {"operation": "tighten", "targets": ["beat-3"], "outputs": [
        {"title": "A focused slide explains complementary outputs"},
    ]}
    kept, trace, rejected = apply_budgeted_operations(
        slides, [operations[0], independent], paragraphs, lambda _: "",
        {"method": ["page_2"]}, {}, {}, {"method": 3}, [],
    )
    assert [item["operation"] for item in trace] == ["tighten"]
    assert kept[2]["title"] == independent["outputs"][0]["title"]
    assert rejected[0]["operation"] == "split"

    redistribute = {"operation": "align_commitment", "targets": ["beat-2", "beat-4"], "outputs": [
        {"paragraph_ids": ["method_0"]},
        {"paragraph_ids": ["method_1", "method_3"]},
    ]}
    redistributed, trace, rejected = apply_budgeted_operations(
        slides, [redistribute], paragraphs, lambda _: "", {"method": ["page_2"]}, {}, {}, {"method": 3}, [],
    )
    assert not rejected and trace[0]["field"] == "structure"
    assert redistributed[2]["slide_id"] == "beat-3"
    assert redistributed[3]["paragraph_ids"] == ["method_1", "method_3"]


    cited = {"operation": "align_commitment", "targets": ["beat-2"], "outputs": [{
        "bullets": ["**Metric:** The experiment reports 12.5% improvement."],
        "support_paragraph_ids": ["method_3"],
    }]}
    shared = {**paragraphs, "method_3": "The experiment reports 12.5% improvement."}
    evaluated, trace, rejected = apply_operations(
        slides, [cited], shared, lambda ids: " ".join(shared[pid] for pid in ids),
        {"method": ["page_2"]}, {"method_3": ["page_3"]},
    )
    assert trace and not rejected
    assert evaluated[1]["paragraph_ids"] == slides[1]["paragraph_ids"]
    assert evaluated[1]["support_paragraph_ids"] == ["method_3"]
    assert "page_3" in evaluated[1]["source_ids"]


def test_explicit_metric_grounding_and_judge_schema():
    assert numbers_supported("The model reports 0.20 s.", "The model takes approximately 0.2 seconds.")
    assert not numbers_supported("The model reports 96.5%.", "The model reports 69.5%.")
    judge = {"score": 8, "decision": "pass", "dimension_scores": dict.fromkeys(DIMENSIONS, 8),
             "must_fix": [], "green_flags": ["Grounded comparisons"]}
    assert valid_judgment(judge)
    assert not valid_judgment(judge | {"score": True})
    assert not valid_judgment(judge | {"dimension_scores": {"global_flow": 8}})
    assert release_passes(judge | {"score": 7.5})
    assert not release_passes(judge | {"score": 7.49})
    assert not release_passes(judge | {"must_fix": [{"severity": "high", "issue": "Invented metric"}]})
    assert not release_passes(judge | {"decision": "revise"})
    assert any(issue[0] == "repeated_visual_copy" for issue in visible_issues(
        "Mechanism and evidence", "", [],
        [{"label": "A", "sublabel": "The same supporting result"},
         {"label": "B", "sublabel": "The same supporting result."}],
    ))
