"""Verify an online VGGT A3–A8 run and produce a machine-readable acceptance record."""

from collections import Counter
import json
from pathlib import Path
import sys

from pptx import Presentation

from zephylo.narrative.contract_review import DIMENSIONS
from zephylo.narrative.rst_hierarchy import validate_tree
from zephylo.narrative.slide_quality import visible_issues, words


def verify(root):
    """Summarize actual results and fail if a requested gate is unmet."""
    def read(name):
        return json.loads((root / name).read_text(encoding="utf-8"))

    contract = read("narrative/commitments.json")
    forest = read("narrative/section_rst.json")
    outline = read("narrative/deck_outline.json")
    report = read("spatial/issues_report.json")
    deck = read("slides/deck_blueprint.json")
    selected = outline["slides"][1:]
    quantities = contract["core_content"]["quantitative_anchors"]
    roles = Counter(slide["role"] for slide in selected)
    rounds = outline["refinement_rounds"]
    kinds = {row["section_kind"] for row in forest}
    relations = Counter(node["type"] for row in forest for node in row["groups"].values())
    all_paragraphs = {pid for row in forest for pid in row["paragraphs"]}
    assigned_paragraphs = [pid for slide in selected for pid in slide["paragraph_ids"]]
    pptx = Presentation(root / "slides/presentation.pptx")
    screenshots = sorted((root / "slides/png").glob("slide_*.png"))
    native_screenshots = sorted((root / "slides/pptx_png").glob("slide_*.png"))
    shapes = [shape for page in pptx.slides for shape in page.shapes]
    gates = {
        "a3": (
            {"snapshot", "talk_contract", "core_content", "narrative_spine", "section_plan"} <= set(contract)
            and contract["mode"] == "llm_grounded_synthesis"
            and len(contract["core_content"]["key_takeaways"]) == 3
            and 5 <= len(contract["narrative_spine"]) <= 7
            and {row["section_id"] for row in contract["section_plan"]} == {row["section_id"] for row in forest}
            and sum(row["suggested_slides"] for row in contract["section_plan"]) + 1
                == contract["talk_contract"]["target_slides"]
            and any(row.get("comparison_rows") for row in quantities)
        ),
        "a4": (
            {"method", "experiments", "limitations"} <= kinds and {"rst", "multinuc"} <= set(relations)
            and all(validate_tree(row["root"], row["groups"], row["paragraphs"]) for row in forest)
            and any(row["parse_status"] == "online" for row in forest)
            and any(sum(map(len, row["paragraphs"].values())) > 1250 for row in forest if row["section_kind"] == "experiments")
        ),
        "a5": (
            outline["planning"]["status"] == "online"
            and roles["method"] >= 2 and roles["experiments"] >= 2
            and any(len(slide["section_ids"]) > 1 for slide in selected)
            and all(slide["rationale"] and slide["paragraph_ids"] and slide["source_ids"] for slide in outline["slides"])
            and len(assigned_paragraphs) == len(set(assigned_paragraphs))
            and all_paragraphs == set(assigned_paragraphs) | set(outline["planning"]["omitted_paragraph_ids"])
            and all(slide["bullets"] and all(len(words(bullet)) <= 20 for bullet in slide["bullets"])
                    and not visible_issues(slide["title"], slide["takeaway"], slide["bullets"], slide["visual_items"],
                                           require_anchors=True) for slide in selected)
        ),
        "a6_a8": (
            1 <= len(rounds) <= 3 and outline["passed"]
            and all(row["priority_fixes"] and row["revisions_applied"]
                    and row["judge_status"] == "online"
                    and set(row["judge"]["dimension_scores"]) == set(DIMENSIONS)
                    and 0 <= row["judge"]["score"] <= 10 for row in rounds)
            and rounds[-1]["judge"]["decision"] == "pass" and rounds[-1]["judge"]["score"] >= 7.5
        ),
        "spatial": all(not item["blockers"] and len(item["probe_modes"]) == 4 for item in report)
                   and Counter(item["mode"] for item in report) == {"slide": len(pptx.slides), "poster": 1},
        "editable_pptx": (
            len(pptx.slides) == len(outline["slides"]) == len(screenshots)
            and all(page.notes_slide.notes_text_frame.text.strip() for page in pptx.slides)
            and any(shape.has_table or shape.shape_type == 13 for page in pptx.slides for shape in page.shapes)
        ),
    }
    result = {
        "gates": gates, "status": read("status.json")["status"],
        "a3_synthesized_fields": contract.get("synthesized_fields", []),
        "a3_spine_beats": len(contract["narrative_spine"]), "a3_section_rows": len(contract["section_plan"]),
        "a4_sections": len(forest), "a4_edus": len(all_paragraphs), "a4_groups": dict(relations),
        "a4_status": dict(Counter(row["parse_status"] for row in forest)),
        "a5_planner_status": outline["planning"]["status"], "a5_role_counts": dict(roles),
        "a5_assigned_edus": len(assigned_paragraphs),
        "a5_support_references": sum(len(slide.get("support_paragraph_ids", [])) for slide in selected),
        "a6_a8_rounds": [{"round": row["round"], "fixes": len(row["priority_fixes"]),
                         "revisions": len(row["revisions_applied"]), "critic_status": row["critic_status"],
                         "reviser_status": row["reviser_status"], "judge_status": row["judge_status"],
                         "score": row["judge"]["score"], "decision": row["judge"]["decision"]} for row in rounds],
        "carp_score": deck["carp_score"],
        "template_distribution": dict(Counter(slide["template_id"] for slide in deck["slides"])),
        "editable_tables": sum(shape.has_table for shape in shapes),
        "pictures": sum(shape.shape_type == 13 for shape in shapes),
        "screenshots": [str(path.resolve()) for path in screenshots],
        "native_screenshots": [str(path.resolve()) for path in native_screenshots],
    }
    (root / "a3_a8_verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    result = verify(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if all(result["gates"].values()) and result["status"] == "complete" else 1)
