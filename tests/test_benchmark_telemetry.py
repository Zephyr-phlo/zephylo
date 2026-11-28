from pathlib import Path
import json

import pytest

from zephylo.evaluation.benchmark import evaluate, select_papers
from zephylo.pipeline.llm_client import LLMClient


def test_a4_records_one_real_call_and_all_batch_sections():
    client = LLMClient(offline=True)
    snapshots = []
    client.telemetry_sink = lambda rows: snapshots.append(list(rows))
    assert client.complete_json('A4 parse\n[{"section_id":"s1"},{"section_id":"s2"}]', dict) == {}
    row, = snapshots[-1]
    assert row["stage"] == "A4" and row["section_ids"] == ["s1", "s2"]
    assert row["status"] == "fallback" and row["fallback_reason"]
    assert row["latency_ms"] >= 0 and row["prompt_chars"] > 0 and row["response_chars"] == 0


def test_invalid_response_retains_response_length_and_fallback_reason(monkeypatch):
    client = LLMClient(offline=True)
    monkeypatch.setattr(client, "provider_for_role", lambda role: "openai")
    monkeypatch.setattr(client, "_complete_openai", lambda *args, **kwargs: client._parse_response("not JSON"))
    assert client.complete_json("A8 review", dict) == {}
    row, = client.call_log
    assert row["stage"] == "A8" and row["fallback_reason"] == "JSONDecodeError"
    assert row["status"] == "fallback" and row["response_chars"] == 8


def test_eval_cannot_reuse_an_output_directory(tmp_path):
    train = tmp_path / "train"
    train.mkdir()
    for name in ("a.pdf", "b.pdf"):
        (train / name).touch()
    assert [p.name for _, p in select_papers(tmp_path, "train", names="a,b.pdf", limit=1)] == ["a.pdf"]
    occupied = tmp_path / "existing"
    occupied.mkdir()
    (occupied / "checkpoint_provenance.json").write_text(json.dumps({"retained_stages": ["A3"]}))
    with pytest.raises(ValueError, match="must be empty"):
        evaluate(tmp_path, occupied, "train")
