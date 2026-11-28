from zephylo.narrative.talk_contract import section_budget
from zephylo.narrative.talk_preferences import notes_range, talk_delivery, talk_preferences
from zephylo.pipeline import llm_client
from zephylo.spaces.manager import SpaceManager


def test_roles_route_review_separately_without_codex_retry(tmp_path, monkeypatch):
    monkeypatch.delenv("ZEPHYLO_PROVIDER", raising=False)
    monkeypatch.delenv("ZEPHYLO_REVIEW_PROVIDER", raising=False)
    monkeypatch.setattr(llm_client, "detect_local_bridges", lambda: {
        "codex_cli": True, "antigravity_sdk": True, "antigravity_cli": False,
    })
    llm_client.save_brain_settings(
        {"provider": "codex", "review_provider": "antigravity"}, root=tmp_path
    )
    client = llm_client.LLMClient(root=tmp_path)
    assert client.provider_for_role("narrative") == client.provider_for_role("design") == "codex"
    assert client.provider_for_role("vision_repair") == "codex"
    for role in ("narrative_critic", "narrative_judge", "vision_judge", "arcbench_quiz_writer",
                 "arcbench_quiz_answer", "arcbench_checklist", "arcbench_preference"):
        assert client.provider_for_role(role) == "antigravity"
    img = tmp_path / "slide.png"
    img.touch()
    used = []

    def review(prompt, *, timeout, images):
        used.extend(images)
        raise llm_client.AntigravityUnavailable("missing reviewer credential")

    monkeypatch.setattr(client, "_complete_antigravity", review)
    monkeypatch.setattr(client, "_complete_codex", lambda *args, **kwargs: {"unexpected": True})
    assert client.complete_json("A8 Judge", dict, role="vision_judge", images=[img]) == {}
    assert used == [img]
    row = client.call_log[0]
    assert (row["provider"], row["status"], row["fallback_reason"]) == (
        "antigravity", "fallback", "missing reviewer credential"
    )
    stats = llm_client.review_call_stats(client.call_log, client.provider)
    assert stats == {"attempted": 1, "online": 0, "separate": 0, "separation_rate": 0.0, "online_routes": []}
    assert llm_client.LLMClient(root=tmp_path, offline=True).provider_for_role("vision_judge") == "offline"


def test_talk_default_and_delivery_measurements(tmp_path):
    default = talk_preferences({})
    assert default == {"target_audience": "expert peers / advisors", "duration_minutes": 15, "slide_target_count": 11}
    manager = SpaceManager(tmp_path)
    assert manager.read("slide", "preferences")["slide_target_count"] == 11
    edited = manager.save_preferences("slide", {"target_audience": "Lab members", "duration_minutes": 18})
    assert (edited["target_audience"], edited["duration_minutes"]) == ("Lab members", 18)
    assert notes_range({"duration_minutes": 15, "target_slides": 11}) == (181, 200)
    delivery = talk_delivery([{"speaker_notes": "evidence " * 191}] * 11, 15)
    assert delivery["page_range_pass"] and delivery["duration_pass"]
    assert delivery["estimated_minutes"] == 15.01
    assert not talk_delivery([{"speaker_notes": "Brief notes"}] * 11, 15)["duration_pass"]


def test_expert_talk_budget_limits_background_and_prioritizes_evidence():
    kinds = ("abstract", "intro", "related", "method", "experiments", "ablation", "limitations", "conclusion")
    sections = [{"id": kind, "title": kind.title(), "kind": kind, "source_ids": ["page_1"]} for kind in kinds]
    rows = {row["section_id"]: row for row in section_budget(sections, 11)}
    assert rows["abstract"]["merged_into"] == rows["related"]["merged_into"] == "intro"
    counts = {kind: row["suggested_slides"] for kind, row in rows.items()}
    assert counts == dict(zip(kinds, (0, 1, 0, 3, 3, 1, 1, 1)))
