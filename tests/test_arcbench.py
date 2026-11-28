from pathlib import Path

import pytest

from zephylo.evaluation.arcbench import CATEGORIES, CHECKLISTS, answer_quiz, documents, preference, rouge_l
from zephylo.rsi.arcbench_fitness import arcbench_alignment, r1_fitness

ROOT = Path(__file__).resolve().parents[1]


def test_frozen_split_is_disjoint_and_stratified():
    rows, split = documents(ROOT / "benchmarks" / "arcbench")
    assert len(rows) == 100 and split["seed"] == 42
    assert (len(split["dev"]), len(split["test"])) == (20, 77)
    assert split["excluded"] == dict.fromkeys(("68", "75", "79"), "source_pdf_unavailable_403")
    assert sorted(split["dev"] + split["test"] + list(map(int, split["excluded"]))) == list(range(100))
    assert {rows[i]["Conference"] for i in split["dev"]} == set(split["dev_by_conference"])
    assert sum(split["dev_by_conference"].values()) == 20
    assert len(CHECKLISTS) == 4 and all(len(items) == 10 for items in CHECKLISTS.values())


def test_rouge_l_preserves_sequence():
    assert rouge_l("a b c", "a b c") == 100
    assert rouge_l("a b c", "c b a") == pytest.approx(100 / 3)
    assert rouge_l("", "a b c") == 0


def test_quiz_modalities_hide_answer_and_paper(monkeypatch):
    calls = []
    def response(client, role, instruction, payload, images, schema=None):
        calls.append((payload, images))
        return {"answers": {item["id"]: item["options"].index("correct") for item in payload["questions"]}}
    monkeypatch.setattr("zephylo.evaluation.arcbench.ask", response)
    questions = [{"category": category, "question": f"question {category}",
                  "options": ["correct", "a", "b", "c"], "answer": 0} for category in CATEGORIES]
    assert answer_quiz(None, questions, "slide text", ["slide image"], 42) == dict.fromkeys(CATEGORIES, 100)
    assert len(calls) == 2 and calls[0][0]["slides"] == "slide text" and not calls[0][1]
    assert set(calls[1][0]) == {"questions"} and calls[1][1] == ["slide image"]
    assert all("answer" not in item for payload, _ in calls for item in payload["questions"])


def test_pairwise_randomization_remaps_winner(monkeypatch):
    def response(client, role, instruction, payload, images, schema=None):
        assert payload["paper"] == "source"
        return {"winner": "A" if payload["A"] == "preferred" else "B"}
    monkeypatch.setattr("zephylo.evaluation.arcbench.ask", response)
    result = preference(None, ("zephylo", "preferred", []), ("arcdeck", "baseline", []), "source", 3, 42)
    assert result["winner"] == "zephylo"
    assert len({tuple(row["order"]) for row in result["votes"]}) == 2


def test_r1_rejects_partial_external_data():
    with pytest.raises(ValueError, match="20 dev"):
        arcbench_alignment({"split": "dev", "papers": []})
    with pytest.raises(ValueError, match="four measured"):
        r1_fitness(external_alignment=None, rendered_quality=.5, visual_win_rate=1, efficiency=1)
    assert r1_fitness(external_alignment=.5, rendered_quality=.5, visual_win_rate=1, efficiency=1) == pytest.approx(.65)


@pytest.mark.parametrize("index, expected", [(30, [36, 94]), (36, [30, 94]), (94, [30, 36]), (1, [30, 36, 94])])
def test_style_reference_is_dev_only_and_excludes_own_deck(index, expected):
    from zephylo.evaluation.style_references import reference_pages_for

    _, split = documents(ROOT / "benchmarks" / "arcbench")
    references = reference_pages_for(index)
    assert list(references) == expected
    assert set(references).issubset(split["dev"])
    assert all(tuple(pages) == ("cover", "method", "results", "closing") for pages in references.values())


def test_pairwise_keeps_references_out_of_candidates_and_paper_claims(monkeypatch, tmp_path):
    calls = []
    def response(client, role, instruction, payload, images, schema=None):
        calls.append(images)
        assert "outside the two candidates" in instruction
        assert "Never use it as evidence" in instruction
        assert set(payload) == {"A", "B", "paper"}
        return {"winner": "A"}
    monkeypatch.setattr("zephylo.evaluation.arcbench.ask", response)
    ref = tmp_path / "style.jpg"
    result = preference(None, ("one", "a", []), ("two", "b", []), "source", 3, 42,
                        references=[{"index": 36, "image": str(ref)}])
    assert calls == [[ref]] * 3
    assert result["reference_ids"] == [36]
