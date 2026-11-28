"""Positive and negative controls for the eight rendered quality measures."""

import pytest

from zephylo.evaluation.rendered_deck import score_pages


def element(text, font=20):
    return {"text": text, "font": font, "selector": "main test"}


def page(number=1, **changes):
    return {"slide": number, "template": f"tpl-t{number}", "gap": .1, "title": "Geometry improves",
            "takeaway": "Camera geometry estimates improve.", **changes}


@pytest.mark.parametrize(("kind", "good", "bad", "extra"), [
    ("variety", [page(), page(2), page(3)], [page(i, template="tpl-t4") for i in (1, 2, 3)], {}),
    ("card_uniqueness", [page(cards=[element("Camera geometry")])],
     [page(cards=[element("Camera geometry")]), page(2, cards=[element("Camera geometry")])], {}),
    ("card_relevance", [page(cards=[element("Camera geometry estimates improve")])],
     [page(cards=[element("Unrelated historical catalog of minerals")])], {}),
    ("vertical_balance", [page(gap=.18)], [page(gap=.181)], {}),
    ("body_font", [page(body=[element("Readable", 18)])], [page(body=[element("Tiny", 17)])], {}),
    ("originality", [page(bullets=[element("Geometry estimates combine several sources of complementary information.")])],
     [page(bullets=[element("We compute camera poses by comparing strongly overlapping scene observations.")])],
     {"source": "We compute camera poses by comparing strongly overlapping scene observations."}),
    ("image_utilization", [page(images=["file:///a.png", "file:///b.png"])],
     [page(images=["file:///a.png"])], {"extracted": ("a.png", "b.png", "c.png", "d.png", "e.png")}),
    ("text_cleanliness", [page(title="Why geometry improves", text=[element("DINOv2 measures geometry.")])],
     [page(title="3.1: Why geometry improves", text=[element("The meth7 ods [45] failed...")])], {}),
])
def test_rendered_measure_penalizes_only_detected_signal(kind, good, bad, extra):
    clean = score_pages(good, **extra)
    flawed = score_pages(bad, **extra)
    assert clean["dimensions"][kind] == 1
    assert flawed["dimensions"][kind] < 1
    assert any(issue["kind"] == kind and issue["selector"] for issue in flawed["issues"])
    if kind in {"variety", "card_uniqueness", "text_cleanliness"}:
        assert any(issue["kind"] == kind and issue["severity"] == "blocker" for issue in flawed["issues"])
    if kind == "variety":
        assert flawed["dimensions"]["variety"] == .7
