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
