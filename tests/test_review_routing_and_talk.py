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
    assert notes_range({"duration_minutes": 15, "target_slides": 11}) == (160, 195)
    delivery = talk_delivery([{"speaker_notes": "evidence " * 191}] * 11, 15)
    assert delivery["page_range_pass"] and delivery["duration_pass"]
    assert delivery["estimated_minutes"] == 15.01
    assert not talk_delivery([{"speaker_notes": "Brief notes"}] * 11, 15)["duration_pass"]


def test_expert_talk_budget_limits_background_and_prioritizes_evidence():
    kinds = ("abstract", "intro", "related", "method", "experiments", "ablation", "limitations", "conclusion")
    sections = [{"id": kind, "title": kind.title(), "kind": kind, "source_ids": ["page_1"]} for kind in kinds]
    rows = {row["section_id"]: row for row in section_budget(sections, 11)}
    assert rows["abstract"]["merged_into"] == rows["related"]["merged_into"] == "intro"
    assert rows["intro"]["section"] == "Background & Significance"
    assert rows["intro"]["source_section"] == "Intro"
    assert "scientific and practical value" in rows["intro"]["purpose"]
    assert "gap or limitation" in rows["intro"]["purpose"]
    counts = {kind: row["suggested_slides"] for kind, row in rows.items()}
    assert counts == dict(zip(kinds, (0, 1, 0, 3, 3, 1, 1, 1)))

    no_intro = section_budget([row for row in sections if row["kind"] not in ("intro", "related")], 11)
    summary = next(row for row in no_intro if row["section_id"] == "abstract")
    assert (summary["role"], summary["section"], summary["suggested_slides"]) == (
        "intro", "Background & Significance", 1,
    )


def test_background_and_significance_are_required_on_the_same_page():
    from zephylo.narrative.contract_review import background_findings, release_passes

    gap = "Existing calibration needs known camera poses."
    significance = "Calibration without known poses enables reconstruction in undocumented archives."
    slide = {"role": "intro", "slide_id": "background", "title": "Reconstruction depends on camera calibration",
             "takeaway": "Camera pose records are unavailable in historical archives.",
             "bullets": [f"**Gap:** {gap}", f"**Significance:** {significance}"], "speaker_notes": significance}
    coverage = {"background_gap": gap, "significance": significance}
    assert background_findings([slide], coverage) == []

    for denied in coverage:
        findings = background_findings([slide], coverage | {denied: None})
        assert [(issue["check"], issue["targets"]) for issue in findings] == [(denied, ["background"])]
        assert not release_passes({"score": 9.5, "decision": "pass", "must_fix": findings})

    notes_only = slide | {"bullets": slide["bullets"][:1]}
    assert [issue["check"] for issue in background_findings([notes_only], coverage)] == ["significance"]
    assert len(background_findings([slide], {})) == 2


def test_background_eyebrow_matches_html_and_editable_pptx(tmp_path):
    from pptx import Presentation

    from zephylo.contracts.blueprint import DeckBlueprint, PresentationIntent, SlideBlueprint
    from zephylo.renderers.deck_html import render_single_slide
    from zephylo.renderers.pptx_exporter import export_deck_pptx

    slide = SlideBlueprint(slide_number=1, archetype="problem", template_id="T1_TextOnly",
                           title="Camera calibration limits reconstruction", takeaway="Known camera poses are rarely available.",
                           bullets=["**Significance:** Unknown poses can exclude historical footage."], source_ids=["page_1"])
    assert '<span class="eyebrow">BACKGROUND &amp; SIGNIFICANCE</span>' in render_single_slide(slide, 1)
    deck = DeckBlueprint(title=slide.title, intent=PresentationIntent(), slides=[slide])
    output = export_deck_pptx(deck, tmp_path / "background.pptx", assets_root=tmp_path)
    assert "BACKGROUND & SIGNIFICANCE" in [shape.text for shape in Presentation(output).slides[0].shapes
                                           if shape.has_text_frame]


def test_a6_routes_missing_significance_to_reviser_and_a8_vetoes_release(monkeypatch):
    from zephylo.narrative import contract_review

    gap = "Existing calibration needs known camera poses."
    intro = {
        "role": "intro", "slide_id": "background", "slide_number": 2, "paragraph_ids": ["intro_0"],
        "source_ids": ["page_1"], "title": "Camera calibration limits archive reconstruction",
        "takeaway": "Historical footage rarely comes with camera pose records.",
        "bullets": [f"**Gap:** {gap}", "**Inputs:** Archival footage comes from undocumented cameras."],
        "rationale": "Introduce the calibration problem and motivate the method.",
        "speaker_notes": "Discuss the evidence aloud.", "editorial_validated": True,
    }
    cover = intro | {"slide_id": "cover", "role": "title", "slide_number": 1}
    monkeypatch.setattr(contract_review, "plan_contract_deck", lambda *args: (
        [cover, intro], {"quotas": {"intro": 1}}, {"intro_0": gap}, lambda ids: gap,
    ))
    monkeypatch.setattr(contract_review, "prepare_speaker_notes", lambda *args: [])

    prompts = {}

    class Reviewer:
        offline = False
        last_status = "online"

        def complete_json(self, prompt, fallback, *, role, **kwargs):
            prompts[role] = prompt
            coverage = {"background_gap": gap, "significance": None}
            if role == "narrative_critic":
                return {"priority_fixes": [], "background_coverage": coverage}
            if role == "narrative_judge":
                return {"score": 9, "decision": "pass", "dimension_scores": dict.fromkeys(contract_review.DIMENSIONS, 9),
                        "must_fix": [], "green_flags": [], "background_coverage": coverage}
            return {"operations": []}

    contract = {"talk_contract": {"target_slides": 2, "duration_minutes": 2}}
    trees = [{"section_id": "intro", "source_ids": ["page_1"], "groups": {}}]
    output = contract_review.review_contract_deck("Camera calibration", trees, [], contract, "", {}, Reviewer(), 1, None)
    review = output["refinement_rounds"][0]
    assert review["priority_fixes"][0]["check"] == "significance"
    assert review["priority_fixes"][0]["operation"] == "align_commitment"
    assert "research significance" in prompts["narrative"]
    assert any(item.get("check") == "significance" for item in review["judge"]["must_fix"])
    assert not output["passed"]


def test_same_provider_independent_model_is_recorded_per_call(tmp_path, monkeypatch):
    from zephylo.pipeline import llm_client

    monkeypatch.delenv("ZEPHYLO_PROVIDER", raising=False)
    monkeypatch.delenv("ZEPHYLO_REVIEW_PROVIDER", raising=False)
    monkeypatch.delenv("ZEPHYLO_REVIEW_MODEL", raising=False)
    monkeypatch.setattr(llm_client, "detect_local_bridges", lambda: {
        "codex_cli": True, "antigravity_sdk": False, "antigravity_cli": False,
    })
    llm_client.save_brain_settings(
        {"provider": "codex", "codex_model": "generation", "review_provider": "codex", "review_model": "reviewer"},
        root=tmp_path,
    )
    client = llm_client.LLMClient(root=tmp_path)
    used = []

    def response(prompt, *, role, **kwargs):
        used.append(client.model_for_role(role))
        if prompt == "error":
            raise TimeoutError
        return {"ok": True}

    monkeypatch.setattr(client, "_complete_codex", response)
    client.complete_json("generation", dict, role="narrative")
    client.complete_json("review", dict, role="narrative_judge")
    client.complete_json("error", dict, role="vision_judge")
    assert used == ["generation", "reviewer", "reviewer"]
    assert [row["separate_model_review"] for row in client.call_log] == [False, True, False]
    assert llm_client.review_call_stats(client.call_log, "codex", "generation")["separation_rate"] == .5


def test_note_completion_preserves_the_transition_and_uses_source_once():
    from zephylo.narrative.contract_review import supplement_speaker_notes

    source = "Resolution improves when the attention mechanism conditions on longer image sequences."
    transition = "Next, turn to the experimental results."
    draft = f"Here we describe our experimental setup. {transition}"
    notes = supplement_speaker_notes(draft, f"{source} {source}", 16, 36)
    assert notes.count(source) == 1
    assert notes.endswith(transition)
