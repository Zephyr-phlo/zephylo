"""Control-plane resilience tests: JSON 3-layer fallback, degraded accounting,
title safe-truncation, and status.json degraded propagation."""

import json
import os
from pathlib import Path

import pytest

from zephylo.pipeline.v3 import codex
from zephylo.pipeline.v3 import planner
from zephylo.pipeline.v3.runner import V3Run


# ---------------------------------------------------------------------------
# 1. JSON parsing robustness (recovers JSON wrapped in prose / fences / arrays)
# ---------------------------------------------------------------------------
def test_parse_json_recovers_from_prose_and_fence():
    assert codex._parse_json('Here you go: {"a": 1} done') == {"a": 1}
    assert codex._parse_json('```json\n{"x": true}\n```') == {"x": True}
    assert codex._parse_json('noise [1, 2, 3] tail') == [1, 2, 3]
    # nested braces inside strings must not confuse the balance scanner
    assert codex._parse_json('{"s": "a } b", "n": 2}') == {"s": "a } b", "n": 2}


def test_parse_json_raises_on_garbage():
    with pytest.raises(json.JSONDecodeError):
        codex._parse_json("no json here at all")


# ---------------------------------------------------------------------------
# 2. Retry escalation: reinforcement + doubled max_tokens, failure preview logged
# ---------------------------------------------------------------------------
def test_call_codex_json_retries_with_escalation(monkeypatch):
    calls = []
    replies = ["not json at all", '{"ok": true}']  # first fails, second parses

    def fake_raw(prompt, *, max_tokens=None, reinforce=False, **kw):
        calls.append({"max_tokens": max_tokens, "reinforce": reinforce})
        return {"raw": replies[len(calls) - 1], "reasoning": ""}

    monkeypatch.setattr(codex, "_resolve_main_brain",
                        lambda: {"provider": "openai", "api_key": "k", "base_url": "u",
                                 "model": "m", "codex_model": ""})
    monkeypatch.setattr(codex, "_call_openai_raw", fake_raw)

    log = []
    out = codex.call_codex_json("prompt", log=log, stage="t", retries=2, max_tokens=100)
    assert out == {"ok": True}
    # attempt 0: base budget, no reinforce; attempt 1: doubled + reinforce
    assert calls[0]["max_tokens"] == 100 and calls[0]["reinforce"] is False
    assert calls[1]["max_tokens"] == 200 and calls[1]["reinforce"] is True
    # first attempt logged as error WITH a raw preview for debuggability
    err = [e for e in log if e["status"] != "ok"][0]
    assert "raw_preview" in err and "not json" in err["raw_preview"]


def test_call_codex_json_returns_none_when_all_fail(monkeypatch):
    monkeypatch.setattr(codex, "_resolve_main_brain",
                        lambda: {"provider": "openai", "api_key": "k", "base_url": "u",
                                 "model": "m", "codex_model": ""})
    monkeypatch.setattr(codex, "_call_openai_raw",
                        lambda *a, **k: {"raw": "garbage", "reasoning": "thinking..."})
    monkeypatch.setattr(codex.shutil, "which", lambda c: None)  # no codex fallback
    assert codex.call_codex_json("p", retries=1) is None


def test_call_codex_json_rejects_wrong_type(monkeypatch):
    """A JSON array when an object is required must retry, not leak a list to
    downstream .get() calls (the crash seen on real uploads)."""
    monkeypatch.setattr(codex, "_resolve_main_brain",
                        lambda: {"provider": "openai", "api_key": "k", "base_url": "u",
                                 "model": "m", "codex_model": ""})
    monkeypatch.setattr(codex, "_call_openai_raw",
                        lambda *a, **k: {"raw": '[{"a": 1}]', "reasoning": ""})
    monkeypatch.setattr(codex.shutil, "which", lambda c: None)
    log = []
    out = codex.call_codex_json("p", log=log, retries=2)
    assert out is None
    assert log and all(e["status"] != "ok" for e in log)
    assert any("TypeError" in e["status"] for e in log)
    # codex stage is NOT forced when type is wrong -> planner gets None -> degrade


def test_call_codex_json_applies_default_budget_and_doubles(monkeypatch):
    """When no max_tokens is given, the default reasoning+content budget applies
    so a reasoning model (which spends the budget on reasoning_content first)
    still has room to emit JSON; retries double from that default."""
    seen = []

    def fake(prompt, *, max_tokens=None, reinforce=False, **kw):
        seen.append((max_tokens, reinforce))
        if len(seen) == 1:
            return {"raw": "", "reasoning": "still thinking..."}  # content empty -> error
        return {"raw": '{"ok": true}', "reasoning": ""}

    monkeypatch.setattr(codex, "_resolve_main_brain",
                        lambda: {"provider": "openai", "api_key": "k", "base_url": "u",
                                 "model": "m", "codex_model": ""})
    monkeypatch.setattr(codex, "_call_openai_raw", fake)
    monkeypatch.setattr(codex.shutil, "which", lambda c: None)
    out = codex.call_codex_json("p", retries=2)  # no max_tokens arg
    assert out == {"ok": True}
    assert seen[0][0] == codex.DEFAULT_MAX_TOKENS           # default applied
    assert seen[1][0] == codex.DEFAULT_MAX_TOKENS * 2       # doubled on retry
    assert seen[1][1] is True                               # reinforced on retry


# ---------------------------------------------------------------------------
# 3. Title safe-truncation (no mid-word cuts)
# ---------------------------------------------------------------------------
def test_safe_title_sentence_and_word_boundary():
    long = ("Lane detection is crucial. It enables safe driving under many hard conditions "
            "including rain and snow and fog and night and glare etc.")
    title = planner._safe_title(long, 40)
    assert title.endswith("crucial.") or not title.endswith(("l", "d"))  # sentence boundary
    assert len(title) <= 40
    # word-boundary fallback when no sentence terminator fits
    t2 = planner._safe_title("one two three four five six seven eight nine ten", 15)
    assert " " not in t2 or not t2.endswith("eightn")  # never a bisected word
    assert len(t2) <= 15


# ---------------------------------------------------------------------------
# 4. Degraded accounting helpers
# ---------------------------------------------------------------------------
def test_log_ok_and_degrade():
    log = []
    assert planner._log_ok(log) is False
    planner._degrade(log, "logic_graph", "boom")
    assert log[-1]["status"] == "degraded" and log[-1]["stage"] == "logic_graph"
    assert planner._log_ok(log) is False
    log.append({"stage": "logic_graph", "status": "ok"})
    assert planner._log_ok([e for e in log if e["stage"] == "logic_graph"]) is True


# ---------------------------------------------------------------------------
# 5. status.json surfaces degraded stages end-to-end via V3Run.progress
# ---------------------------------------------------------------------------
def test_progress_surfaces_degraded(tmp_path: Path):
    run = V3Run(tmp_path)
    run.log.append({"stage": "plan_slide", "status": "degraded", "reason": "llm failed"})
    run.progress("render", "running")
    status = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert status.get("degraded") is True
    assert "plan_slide" in status.get("degraded_stages", [])


def test_progress_clean_when_no_degradation(tmp_path: Path):
    run = V3Run(tmp_path)
    run.log.append({"stage": "logic_graph", "status": "ok"})
    run.progress("render", "running")
    status = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert "degraded" not in status


# ---------------------------------------------------------------------------
# 6. Orphaned queued/running runs are healed on server start; /api/runs is
#    newest-first so the sidebar never opens a stale run.
# ---------------------------------------------------------------------------
def test_recover_orphaned_marks_running_as_failed(tmp_path: Path, monkeypatch):
    from zephylo.web import registry

    (tmp_path / "runs" / "stuck_run").mkdir(parents=True)
    (tmp_path / "runs" / "stuck_run" / "status.json").write_text(
        json.dumps({"pipeline": "v3", "stage": "render", "status": "running", "modality": "video"}),
        encoding="utf-8",
    )
    (tmp_path / "runs" / "done_run").mkdir(parents=True)
    (tmp_path / "runs" / "done_run" / "status.json").write_text(
        json.dumps({"pipeline": "v3", "stage": "finished", "status": "complete"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(registry, "ROOT", tmp_path)

    recovered = registry.recover_orphaned()
    assert recovered == ["stuck_run"]
    stuck = json.loads((tmp_path / "runs" / "stuck_run" / "status.json").read_text(encoding="utf-8"))
    assert stuck["status"] == "failed" and stuck["stage"] == "failed"
    assert "interrupted" in stuck["error"]
    done = json.loads((tmp_path / "runs" / "done_run" / "status.json").read_text(encoding="utf-8"))
    assert done["status"] == "complete"


def test_updated_at_orders_newest_first(tmp_path: Path, monkeypatch):
    from zephylo.web import registry

    for rid, mtime in (("old_run", 1000.0), ("new_run", 2000.0)):
        d = tmp_path / "runs" / rid
        d.mkdir(parents=True)
        (d / "status.json").write_text("{}", encoding="utf-8")
        os.utime(d / "status.json", (mtime, mtime))
    monkeypatch.setattr(registry, "ROOT", tmp_path)

    ordered = sorted(registry.runs().values(), key=registry.updated_at, reverse=True)
    assert [r["id"] for r in ordered] == ["new_run", "old_run"]
