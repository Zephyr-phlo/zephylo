"""Verify a disclosed online VGGT run and its ten Chromium screenshots."""

import argparse
import json
from pathlib import Path

from PIL import Image
from pptx import Presentation

from zephylo.library.visual_primitives import table_caption
from zephylo.narrative.slide_quality import visible_issues


def verify(root: Path) -> dict:
    def read(name):
        return json.loads((root / name).read_text())

    deck = read("slides/deck_blueprint.json")
    slides = deck["slides"]
    outline = read("narrative/deck_outline.json")
    assert len(slides) == 10
    assert outline["editorial"]["validated_pages"] == list(range(2, 11))
    assert outline["editorial"]["status"] == "online"
    assert outline["passed"] and outline["refinement_rounds"][-1]["judge"]["model_review"]["passed"]
    assert read("status.json")["status"] == "complete"
    assert any(call["role"] == "narrative" and call["status"] == "online"
               for call in read("brain_calls.json")["calls"])
    paths = []
    for slide in slides:
        number = slide["slide_number"]
        path = root / f"slides/png/slide_{number:02d}.png"
        with Image.open(path) as image:
            assert image.size == (1280, 720)
            image.verify()
        paths.append(str(path.resolve()))
        if number > 1:
            assert slide["bullets"]
            issues = visible_issues(
                slide["title"], slide["takeaway"], slide["bullets"], slide["visual_items"],
                table_caption(slide["table_data"] or {}), require_anchors=True,
            )
            assert not issues, (number, issues)
            assert slide["visual_element"] != "banner_quote"
    assert not any(page["blockers"] for page in read("spatial/issues_report.json"))
    pptx = Presentation(root / "slides/presentation.pptx")
    assert len(pptx.slides) == 10
    assert all(slide.notes_slide.notes_text_frame.text.strip() for slide in pptx.slides)
    figure = next(f for f in read("narrative/metadata.json")["figures"] if f["caption"].startswith("Figure 3."))
    assert figure["panel_count"] > 8
    return {"status": "verified", "body_slides": 9, "figure_3_embedded_panels": figure["panel_count"],
            "carp": deck["carp_score"], "screenshots": paths}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.run), ensure_ascii=False, indent=2))
