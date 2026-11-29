"""Tests for the four independent per-space top-venue evolution frameworks."""

from __future__ import annotations

import json
from pathlib import Path

from zephylo.evolution import (
    SPACE_EVOLUTION_CLASSES,
    SpaceRuleMemory,
    all_space_summaries,
    get_space_framework,
    resolve_critic_endpoint,
)
from zephylo.pipeline.llm_client import load_brain_settings, save_brain_settings


def test_four_independent_space_frameworks_registered(tmp_path: Path) -> None:
    assert set(SPACE_EVOLUTION_CLASSES.keys()) == {"slide", "poster", "web", "video"}
    summaries = all_space_summaries(root=tmp_path)
    for space in ("slide", "poster", "web", "video"):
        info = summaries[space]
        assert info["space"] == space
        assert len(info["observer_rubric"]) >= 3
        assert len(info["aesthetic_rubric"]) >= 2
        assert info["memory"]["space"] == space


def test_regression_gate_isolation_and_rollback(tmp_path: Path) -> None:
    slide_fw = get_space_framework("slide", root=tmp_path)
    poster_fw = get_space_framework("poster", root=tmp_path)

    # Positive delta + zero blockers -> promoted in slide space only
    ev1 = slide_fw.propose_and_gate(
        rule_id="slide_r1",
        layer="layer2_planner",
        title="Keep bullets under 40 words",
        instruction="Limit on-screen bullets to 3 concise lines.",
        source_gap="Dense slides vs CVPR oral decks",
        before_score=7.1,
        after_score=8.3,
        zero_blockers=True,
    )
    assert ev1["accepted"] is True
    assert len(slide_fw.memory.active_rules()) == 1
    assert len(poster_fw.memory.active_rules()) == 0

    # Regression or layout blockers -> rejected cleanly
    ev2 = poster_fw.propose_and_gate(
        rule_id="poster_bad",
        layer="layer3_layout",
        title="Shrink margins too aggressively",
        instruction="Use 4px padding everywhere",
        source_gap="Trying to fit extra table",
        before_score=8.0,
        after_score=8.5,
        zero_blockers=False,
    )
    assert ev2["accepted"] is False
    assert len(poster_fw.memory.active_rules()) == 0


def test_free_api_brain_settings_roundtrip(tmp_path: Path) -> None:
    saved = save_brain_settings(
        {
            "provider": "codex",
            "observer_provider": "free_api",
            "observer_model": "gemini-2.5-flash",
            "observer_base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
            "observer_api_key": "AIzaTestObserverKey1234",
            "aesthetic_provider": "free_api",
            "aesthetic_model": "Qwen/Qwen2.5-VL-72B-Instruct",
            "aesthetic_base_url": "https://api.siliconflow.cn/v1",
            "aesthetic_api_key": "sk-TestAestheticKey5678",
        },
        root=tmp_path,
    )
    assert saved["has_observer_key"] is True
    assert saved["has_aesthetic_key"] is True
    assert saved["observer_model"] == "gemini-2.5-flash"
    assert saved["aesthetic_model"] == "Qwen/Qwen2.5-VL-72B-Instruct"

    ep_obs = resolve_critic_endpoint("observer", root=tmp_path)
    ep_aes = resolve_critic_endpoint("aesthetic", root=tmp_path)
    assert ep_obs.provider == "free_api" and ep_obs.model == "gemini-2.5-flash"
    assert ep_aes.provider == "free_api" and ep_aes.model == "Qwen/Qwen2.5-VL-72B-Instruct"

    loaded = load_brain_settings(root=tmp_path)
    assert len(loaded["free_critic_models"]) >= 5


def test_dry_run_diagnostic_across_all_spaces(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "demo_run"
    run_dir.mkdir(parents=True)
    (run_dir / "logic_graph.json").write_text(
        json.dumps({"claims": [{"claim_id": "C1"}], "hero_kpis": [{"value": "9.39 FID"}]}),
        encoding="utf-8",
    )
    (run_dir / "content_plan.json").write_text(
        json.dumps({
            "slide_plan": {"slides": [{"slide_number": 1, "title": "Intro"}]},
            "poster_plan": {"headline_takeaway": "LDM", "blocks": [{"title": "Method"}]},
            "web_plan": {"tldr": "Fast diffusion", "sections": [{"title": "Overview"}]},
        }),
        encoding="utf-8",
    )
    for space in ("slide", "poster", "web", "video"):
        fw = get_space_framework(space, root=tmp_path)
        res = fw.run_diagnostic_round(run_dir, dry_run=True)
        assert res["mode"] == "dry_run"
        assert res["space"] == space
        assert res["our_artifacts_found"] is True


def test_four_autonomous_space_engines_and_rule_injection_loop(tmp_path: Path) -> None:
    from zephylo.contracts.logic_v4 import LogicClaim, PaperLogicGraph
    from zephylo.spaces.engines import SPACE_ENGINES, all_space_architectures, get_space_engine

    assert set(SPACE_ENGINES.keys()) == {"slide", "poster", "web", "video"}
    manifests = all_space_architectures(root=tmp_path)
    for space in ("slide", "poster", "web", "video"):
        assert manifests[space]["space"] == space
        assert manifests[space]["active_planner_rules"] == 0

    poster_eng = get_space_engine("poster", root=tmp_path)
    slide_eng = get_space_engine("slide", root=tmp_path)
    video_eng = get_space_engine("video", root=tmp_path)

    # Promote a poster rule -> auto-injected ONLY into poster planner prompt
    ev = poster_eng.promote_rule(
        rule_id="poster_hero_ratio",
        layer="layer2_planner",
        title="Hero figure dominance",
        instruction="Reserve top-center hero visual for the primary architecture figure.",
        source_gap="Compared with CVPR 2024 top posters",
        before_score=7.4,
        after_score=8.6,
        zero_blockers=True,
    )
    assert ev["accepted"] is True
    assert "Hero figure dominance" in poster_eng.planner_rules_prompt()
    assert slide_eng.planner_rules_prompt() == ""

    # VideoSpaceEngine produces a dedicated VideoPlan storyboard from PaperLogicGraph
    logic = PaperLogicGraph(
        paper_id="demo_vid",
        title="Latent Diffusion Models",
        one_line_breakthrough="Diffusion in a perceptual latent space cuts compute while preserving fidelity.",
        claims=[
            LogicClaim(claim_id="C1", category="problem", statement="Pixel diffusion wastes compute on imperceptible detail."),
            LogicClaim(claim_id="C2", category="mechanism", statement="Perceptual autoencoder compresses images into latent space."),
            LogicClaim(claim_id="C3", category="benchmark", statement="LDM achieves 9.39 FID on Places inpainting."),
        ],
    )
    vplan = video_eng.plan(logic, target_minutes=4)
    assert vplan.medium == "video"
    assert len(vplan.scenes) == 3
    assert vplan.scenes[0].beat == "opening_hook"
