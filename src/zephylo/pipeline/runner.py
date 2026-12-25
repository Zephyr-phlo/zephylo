"""PDF → grounded narrative → design → render → measured repair → credit."""

from typing import Any, Callable, TYPE_CHECKING
import json
import re
import uuid
from collections import Counter
from time import monotonic
from html import escape
from pathlib import Path
from playwright.sync_api import sync_playwright
from zephylo.contracts.narrative import (
    UnifiedNarrativeIR,
    CommitmentContract,
    DiscourseNode,
    Mode,
)
from zephylo.contracts.design import Palette
from zephylo.contracts.telemetry import EpisodeTrace, RepairStep, SpatialReport
from zephylo.narrative.pdf_extractor import extract_source_pack
from zephylo.narrative.commitment_builder import build_commitments
from zephylo.narrative.rst_pruner import prune
from zephylo.design.program_planner import plan_design, density_for_mode
from zephylo.spatial.repair_loop import RepairController, AtomicEdit
from zephylo.spatial.unified_repair import UnifiedRepairController, layout_candidates
from zephylo.rsi.quiz_judge import build_paper_quiz, evaluate_deliverable
from zephylo.rsi.gepa_evolver import ZephyloRSI, archetype, save, OBJECTIVES
from zephylo.rsi.trace_store import TraceStore
from zephylo.pipeline.llm_client import LLMClient, review_call_stats
from zephylo.narrative.talk_preferences import talk_delivery, talk_preferences
from zephylo.pipeline.brains import (
    evaluate_aesthetic_visual,
    propose_visual_repairs,
    validate_narrative_grounding,
)

if TYPE_CHECKING:
    from zephylo.contracts.narrative import SourcePack

# === Shared palette choices ===
PALETTES = {
    "bio-teal": "#0F766E",
    "crimson": "#A8102E",
    "indigo": "#4338CA",
    "slate": "#334155",
}


# === Grounded narrative construction ===
def make_narrative(
    pack: "SourcePack", client: "LLMClient", directives: "list[str]"
) -> "UnifiedNarrativeIR":
    """Build a verbatim narrative and reject ungrounded completion output."""

    def fallback() -> "dict[str, Any]":
        """Build a deterministic narrative from verbatim source sentences."""
        children = []
        for source_index, source in enumerate(pack.sources[:10]):
            sentences = re.split(r"(?<=[.!?])\s+", " ".join(source.excerpt.split()))
            for sentence_index, text in enumerate(sentences[:3]):
                words = text.split()
                if len(words) < 8:
                    continue
                relation = (
                    "limitation"
                    if re.search(r"limit|fail|future", text, re.I)
                    else (
                        "evidence"
                        if re.search(r"result|%|baseline|improv", text, re.I)
                        else "elaboration"
                    )
                )
                children.append(
                    DiscourseNode(
                        id=f"p{source_index + 1}_{sentence_index}",
                        role="satellite",
                        relation=relation,
                        title=f"{relation.title()} · p{source_index + 1}",
                        text=" ".join(words[:45]),
                        source_ids=[source.id],
                        priority=80 if relation in ("evidence", "limitation") else 40,
                    )
                )
        root = DiscourseNode(
            id="source-preview",
            role="nucleus",
            relation="root",
            title="Source preview",
            text=" ".join(
                (
                    re.split(r"(?i)abstract", pack.sources[0].excerpt, maxsplit=1)[
                        -1
                    ].strip()
                    or pack.sources[0].excerpt
                ).split()[:40]
            ),
            source_ids=[pack.sources[0].id],
            priority=100,
            children=children,
        )
        return UnifiedNarrativeIR(
            source_pack=pack,
            root=root,
            commitments=CommitmentContract(must_include=[root.id]),
        ).model_dump(mode="json")

    base = fallback()
    source_summaries = [
        {"id": src.id, "locator": src.locator, "excerpt": src.excerpt[:700]}
        for src in pack.sources[:8]
    ]
    prompt = (
        "You are Zephylo's Narrative Architect (Brain 1). "
        "Synthesize a clean, publication-grade discourse tree from the paper excerpts below. "
        "Return strictly valid JSON with ONLY two top-level keys: 'commitments' and 'root'. "
        "Do NOT include 'source_pack'.\n"
        "Requirements:\n"
        "- 'root': {id:'core-thesis', role:'nucleus', relation:'root', "
        "title:'<concise 3-6 word section title>', text:'<complete 22-36 word core thesis sentence>', "
        "source_ids:['page_1'], priority:100, children:[6 child nodes]}.\n"
        "- Each child node must have: id, role ('satellite'), relation ('evidence'|'elaboration'|'contrast'|'limitation'), "
        "title (meaningful editorial heading like 'IO-Aware Tiling' or '3x Training Speedup', NEVER 'Evidence · p3'), "
        "text (complete, clean, fluent 22-38 word scientific summary with NO truncated sentences and NO garbled math), "
        "source_ids (valid ids from sources), priority (50-95).\n"
        "- Every percentage or numeric claim in text MUST appear in the provided excerpts. Never invent numbers.\n"
        "- 'commitments': {must_include: ['core-thesis'], must_avoid: []}.\n"
        + ("Extra directives: " + str(directives) + "\n" if directives else "")
        + json.dumps({"title": pack.title, "sources": source_summaries}, ensure_ascii=False)
    )
    raw = client.complete_json(
        prompt,
        lambda: {"commitments": base["commitments"], "root": base["root"]},
        role="narrative",
    )
    try:
        if isinstance(raw, dict) and "root" in raw:
            merged_payload = {
                "source_pack": pack.model_dump(mode="json"),
                "commitments": raw.get("commitments", base["commitments"]),
                "root": raw["root"],
            }
        else:
            merged_payload = raw
        ir = UnifiedNarrativeIR.model_validate_json(json.dumps(merged_payload))
        validate_narrative_grounding(ir, pack)
        return ir
    except ValueError:
        client.last_status = "schema_or_grounding_failure_fallback"
        return UnifiedNarrativeIR.model_validate_json(json.dumps(base))


# === Publishing orchestration ===
def run_paper_pipeline(
    pdf_path: "str | Path",
    out_dir: "str | Path",
    *,
    modalities: "tuple[str, ...]" = ("slide", "poster", "web", "video"),
    palette: "str" = "auto",
    offline: "bool" = False,
    rsi_store_dir: "str | Path | None" = None,
    progress_cb: "Callable[[dict[str, Any]], None] | None" = None,
    space_context: "dict[str, Any] | None" = None,
    resume_outline: "str | Path | None" = None,
    arcdeck_choices: "dict[str, Any] | None" = None,
) -> "dict[str, Any]":
    """Run extraction, planning, rendering, measured repair, and credit recording."""
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    modes = tuple(dict.fromkeys(Mode(match) for match in modalities))
    if not modes:
        raise ValueError("At least one modality required")
    prior_outline = json.loads(Path(resume_outline).read_text()) if resume_outline is not None else None

    started = last_transition = monotonic()
    durations = Counter()
    active_stage = None
    client = None
    delivery = None

    def progress(stage: "str", status: "str" = "running", **extra: "Any") -> "None":
        """Persist stage status and notify the optional progress callback."""
        nonlocal last_transition, active_stage
        now = monotonic()
        if active_stage:
            durations[active_stage] += now - last_transition
        active_stage = "/".join(filter(None, (stage, extra.get("modality"))))
        last_transition = now
        state = dict(stage=stage, status=status, **extra)
        save(out / "status.json", state)
        if progress_cb:
            progress_cb(state)

    progress("extract")
    try:
        pack = extract_source_pack(Path(pdf_path), out)
        from zephylo.narrative.figure_matcher import match_assets_to_sections
        from zephylo.narrative.section_rst import parse_sections_rst
        from zephylo.narrative.deck_refiner import plan_and_refine_deck
        from zephylo.library import build_deck_blueprint
        from zephylo.library.arcdeck_themes import discipline_genes, normalize_arcdeck_fields, validated_genes
        from zephylo.library.visual_primitives import (
            render_native_table,
        )
        from zephylo.renderers.deck_html import render_deck
        from zephylo.renderers.pptx_exporter import export_deck_pptx

        extracted_sections = json.loads((out / "narrative/sections.json").read_text())
        extracted_tables = json.loads((out / "narrative/tables.json").read_text())
        extracted_meta = json.loads((out / "narrative/metadata.json").read_text())
        tables_by_id = {tbl["id"]: tbl for tbl in extracted_tables}
        matched_assets = match_assets_to_sections(
            extracted_sections,
            extracted_meta.get("figures", []),
            extracted_tables,
            out_path=out / "narrative/matched_assets.json",
        )
        kind = archetype(pack.title + " " + pack.sources[0].excerpt[:1500])
        store = (
            Path(rsi_store_dir)
            if rsi_store_dir
            else Path(__file__).resolve().parents[3] / "data/rsi"
        )
        rsi = ZephyloRSI(store)
        policy = rsi.resolve_policy(kind)
        client = LLMClient(offline=offline)
        client.telemetry_sink = lambda calls: save(out / "brain_calls.json", {"provider": client.provider, "calls": calls})
        client.telemetry_sink([])
        directives = (
            []
            if space_context
            else list(policy.layer1_pruning_rules.get("directives", []))
        )
        if space_context:
            save(out / "space_context.json", space_context)
        for modality, context in (space_context or {}).items():
            preferences = context.get("preferences", {})
            directives.append(f"{modality} user preferences: {json.dumps(preferences)}")
            if context.get("prompt_patch"):
                directives.append(
                    f"{modality} RSI prompt patch: {context['prompt_patch']}"
                )
            if context.get("rules"):
                directives.append(
                    f"{modality} RSI rules: {'; '.join(str(r) for r in context['rules'][:5])}"
                )
            if preferences.get("include_failure_boundaries"):
                directives.append(
                    "Preserve source-supported failure boundaries and limitations."
                )
        ir = make_narrative(pack, client, directives)
        save(out / "narrative/rst_tree.json", ir.model_dump(mode="json"))
        section_rst = parse_sections_rst(
            extracted_sections, client=client, out_path=out / "narrative/section_rst.json"
        ) if Mode.SLIDE in modes else None
        progress("commitments")
        talk = talk_preferences((space_context or {}).get("slide", {}).get("preferences", {}))
        talk_target = talk["slide_target_count"]
        commitments = build_commitments(
            pack, extracted_sections, extracted_tables, out / "narrative", client,
            target=talk_target, audience=talk["target_audience"], duration=talk["duration_minutes"],
            trees=section_rst, figures=extracted_meta.get("figures", []),
        )
        source_text = "\n".join(source.excerpt for source in pack.sources)
        save(out / "active_policy.json", policy.model_dump(mode="json"))
        quiz = build_paper_quiz(ir, client=client)
        save(out / "quiz.json", [quiz_item.model_dump() for quiz_item in quiz])
        progress("plan")
        selected = (
            policy.layer2_design_priors.get("palette_affinity", "indigo")
            if palette == "auto"
            else palette
        )
        if selected == "slate" and palette == "auto":
            selected = "indigo"
        if selected not in PALETTES:
            raise ValueError("Unknown palette")
        colors = Palette(
            paper="#FFFFFF",
            ink="#18181B",
            accent=PALETTES[selected],
            muted="#516269",
            rule="#D1D5DB",
        )
        reports = []
        unified_reports = []
        unified_trace = []
        narrative_passed = True
        repairs = []
        episodes = []
        outputs = {}
        pptx_output: str | None = None
        save(out / "episode_trace.json", episodes)
        from zephylo.renderers import slide_html, poster_html, web_html
        from zephylo.exemplars.hub import configured_poster_template

        for mode in modes:
            context = (space_context or {}).get(mode.value, {})
            preferences = context.get("preferences", {})
            scoped_priors = (
                context["layer2_design_priors"]
                if context
                else policy.layer2_design_priors
            )
            budget = min(
                density_for_mode(mode).max_words,
                context.get("layer1_pruning_rules", {}).get("word_cap", 10000)
                if context
                else policy.layer1_pruning_rules["word_budgets"].get(mode.value, 170),
            )
            weights = (
                context.get("layer1_pruning_rules", {}).get("relation_weights", {})
                if context
                else policy.layer1_pruning_rules.get("relation_weights", {})
            )
            plan = prune(
                ir, mode, budget, {key: 1 - value for key, value in weights.items()}
            )
            # Footer includes only cited pages; full provenance remains in source_pack.json.
            ids = {sid for node in plan.nodes for sid in node.source_ids}
            plan = plan.model_copy(
                update={
                    "sources": [
                        source.model_copy(update={"locator": source.id})
                        for source in pack.sources
                        if source.id in ids
                    ]
                }
            )
            max_blocks = min(
                density_for_mode(mode).max_blocks,
                {Mode.SLIDE: 3, Mode.POSTER: 7}.get(mode, 100),
            )
            if len(plan.nodes) > max_blocks:
                kept = [plan.nodes[0]] + sorted(
                    plan.nodes[1:], key=lambda n: n.priority, reverse=True
                )[: max_blocks - 1]
                plan = plan.model_copy(
                    update={
                        "nodes": kept,
                        "used_words": sum(node.word_cost for node in kept),
                        "omitted_ids": plan.omitted_ids
                        + [node.id for node in plan.nodes[max_blocks:]],
                    }
                )
            scoped_colors = colors
            preferred_palette = preferences.get("preferred_palette", "auto")
            if palette == "auto" and preferred_palette in PALETTES:
                scoped_colors = colors.model_copy(
                    update={"accent": PALETTES[preferred_palette]}
                )
            program = plan_design(
                plan,
                scoped_colors,
                design_priors=scoped_priors,
                client=client,
                space_policy=context or None,
            )
            # Let Brain 2's visual_focus actively prioritize matching narrative nodes before rendering.
            visual_focus = str(program.priors.get("visual_focus", "")).strip().casefold()
            if visual_focus and len(plan.nodes) > 2:
                focus_tokens = {
                    token for token in re.findall(r"\w+", visual_focus) if len(token) >= 3
                }
                if focus_tokens:
                    rest = sorted(
                        plan.nodes[1:],
                        key=lambda n: (
                            sum(
                                token in (n.title + " " + n.text).casefold()
                                for token in focus_tokens
                            ),
                            n.priority,
                        ),
                        reverse=True,
                    )
                    plan = plan.model_copy(update={"nodes": [plan.nodes[0]] + rest})
            save(
                out / f"narrative/{mode.value}_plan.json", plan.model_dump(mode="json")
            )
            save(
                out / f"design/{mode.value}_program.json",
                program.model_dump(mode="json"),
            )
            progress("render", modality=mode.value)
            directory = out / ("slides" if mode == Mode.SLIDE else mode.value)
            directory.mkdir(exist_ok=True)
            if mode == Mode.VIDEO:
                from zephylo.renderers.video_synth import synthesize

                path = synthesize(plan, directory / "presentation.mp4")
                frame_reports = json.loads(path.with_suffix(".frames.json").read_text())
                credit = evaluate_deliverable(
                    " ".join(node.text for node in plan.nodes),
                    quiz,
                    frame_reports,
                    [],
                    source_text=" ".join(source.excerpt for source in pack.sources),
                    client=client,
                )
                trace = EpisodeTrace(
                    episode_id=uuid.uuid4().hex,
                    paper_id=out.name,
                    mode=mode,
                    spatial_blockers=sum(
                        report["blockers"] for report in frame_reports
                    ),
                    quiz_score=credit.quiz_retention,
                    fidelity=credit.scientific_rigor,
                    cost=0.0,
                    evidence=[
                        str(path),
                        "Narration transcript and measured frame geometry",
                    ],
                    scores={key: getattr(credit, key) for key in OBJECTIVES},
                    stage_gradients=credit.stage_gradients,
                    policy_id=context.get("policy_id", policy.policy_id),
                )
                TraceStore(store / "traces").append(trace)
                episodes.append(trace.model_dump(mode="json"))
                save(out / "episode_trace.json", episodes)
                outputs["video"] = str(path)
                continue
            path = directory / (
                "slide_01.html"
                if mode == Mode.SLIDE
                else "poster.html"
                if mode == Mode.POSTER
                else "index.html"
            )
            renderer = {
                Mode.SLIDE: slide_html,
                Mode.POSTER: poster_html,
                Mode.WEB: web_html,
            }[mode]
            # The results poster uses paper evidence directly, even without a slide outline.
            poster_style = configured_poster_template() if mode == Mode.POSTER else None
            has_v22_bundle = (out / "narrative/commitments.json").is_file() and (
                poster_style is not None or (out / "narrative/deck_outline.json").is_file()
            )
            if mode == Mode.POSTER and has_v22_bundle:
                from zephylo.renderers.multimodal_core import load_multimodal_bundle

                mm_bundle = load_multimodal_bundle(run_dir=out, plan=plan)
                poster_html.render_and_repair_poster(
                    mm_bundle, program, directory, export_assets=False, style_spec=poster_style
                )
                html = path.read_text(encoding="utf-8")
            elif mode == Mode.WEB and has_v22_bundle:
                html = web_html.render(plan, program, run_dir=out, html_dir=directory)
            else:
                html = renderer.render(plan, program)
            if mode == Mode.SLIDE:
                html = html.replace(
                    "repeat(4,minmax(0,1fr))", "repeat(2,minmax(0,1fr))"
                )
            if mode == Mode.POSTER and not has_v22_bundle:
                ratio = scoped_priors.get("column_ratio", [1.12, 1.0, 1.0])
                html = html.replace(
                    "grid-template-columns:1.12fr 1fr 1fr",
                    "grid-template-columns:"
                    + " ".join(str(item) + "fr" for item in ratio),
                )
            metadata = json.loads((out / "narrative/metadata.json").read_text())

            if mode == Mode.POSTER and not has_v22_bundle:
                poster_assets = []
                for role, kinds in (
                    ("Method", {"method"}),
                    ("Experimental evidence", {"experiments", "ablation"}),
                ):
                    relevant = [
                        fig for match in matched_assets if match["section_kind"] in kinds
                        for fig in match["matched_figures"]
                    ]
                    poster_assets.append((
                        role, max(relevant, key=lambda item: item["match_score"], default=None)
                    ))
                for column, (role, figure) in enumerate(poster_assets, start=1):
                    if figure is None:
                        continue
                    variant = "fig-hero" if column == 1 else "fig-secondary"
                    caption = f"{figure['caption']} ({figure['source_id'].replace('page_', 'p. ')})"
                    card = (
                        f'<section class="card {variant}" data-spatial="block"><h2>{role}</h2>'
                        f'<figure><img src="../{escape(figure["path"], quote=True)}" '
                        f'alt="{escape(caption, quote=True)}"><figcaption>{escape(caption)}'
                        '</figcaption></figure></section>'
                    )
                    marker = f'<div class="column" data-column="{column}">'
                    html = html.replace(marker, marker + card, 1)
                if not poster_assets[1][1] and extracted_tables:
                    table = next((tables_by_id[ref["id"]]
                                  for match in matched_assets if match["section_kind"] == "experiments"
                                  for ref in match["matched_tables"]), None)
                    if table:
                        marker = '<div class="column" data-column="2">'
                        card = (
                            '<section class="card fig-secondary" data-spatial="block">'
                            '<h2>Experimental evidence</h2>' + render_native_table(table) + '</section>'
                        )
                        html = html.replace(marker, marker + card, 1)
            if mode == Mode.SLIDE:
                from functools import partial
                from zephylo.library.layout_composer import bind_slide_exhibits, refine_rendered_layout

                target_slide_count = talk_target
                bind_exhibits = partial(bind_slide_exhibits, trees=section_rst, figures=metadata["figures"],
                                        tables=list(tables_by_id.values()))
                progress("narrative_review", modality=mode.value)
                deck_outline = plan_and_refine_deck(
                    title=pack.title,
                    rst_trees=section_rst,
                    matched_assets=matched_assets,
                    target_slides=target_slide_count,
                    commitments=commitments,
                    commitment_path=out / "narrative/commitments.md",
                    source_sections=extracted_sections,
                    tables_by_id=tables_by_id,
                    resume_outline=prior_outline,
                    client=client,
                    out_path=out / "narrative/deck_outline.json",
                    bind_exhibits=bind_exhibits,
                )
                narrative_passed = deck_outline["passed"]
                from zephylo.narrative.editorial import editorial_repair_trace
                unified_trace.extend(editorial_repair_trace(deck_outline))
                delivery = talk_delivery(deck_outline["slides"], talk["duration_minutes"])
                appearance = (discipline_genes(kind)
                              | validated_genes(scoped_priors.get("v2_genes", {}))
                              | validated_genes(scoped_priors)
                              | validated_genes(arcdeck_choices or {}))
                if arcdeck_choices and normalize_arcdeck_fields(arcdeck_choices) != validated_genes(arcdeck_choices):
                    raise ValueError("Invalid ArcDeck appearance")
                from zephylo.contracts.blueprint import PresentationIntent

                deck_blueprint = build_deck_blueprint(
                    deck_outline,
                    intent=PresentationIntent(target_slides=target_slide_count),
                    tables_by_id=tables_by_id,
                    rsi_priors=scoped_priors | appearance,
                    rst_trees=section_rst,
                    source_figures=metadata["figures"],
                    composer_client=client,
                )
                deck_files = render_deck(deck_blueprint, directory, palette=scoped_colors)
                deck_blueprint, layout_audit = refine_rendered_layout(deck_blueprint, directory, scoped_colors)
                save(directory / "layout_audit.json", layout_audit)
                deck_files = render_deck(deck_blueprint, directory, palette=scoped_colors)
                pptx_path = export_deck_pptx(
                    deck_blueprint,
                    directory / "presentation.pptx",
                    assets_root=out,
                    accent_hex=scoped_colors.accent,
                )
                pptx_output = str(pptx_path)

            if mode == Mode.WEB and metadata["figures"] and not has_v22_bundle:
                gallery = (
                    '<section class="card"><h2>Source figures</h2>'
                    + "".join(
                        '<figure><img style="max-width:100%;height:auto" src="../'
                        + escape(figure["path"], quote=True)
                        + '" alt="'
                        + escape(figure["caption"], quote=True)
                        + '"><figcaption>'
                        + escape(figure["caption"])
                        + "</figcaption></figure>"
                        for figure in metadata["figures"]
                    )
                    + "</section>"
                )
                html = html.replace("</main>", gallery + "</main>")
            if mode != Mode.SLIDE:
                path.write_text(html)
            progress("spatial", modality=mode.value)
            audited_paths = [path]
            if mode in (Mode.SLIDE, Mode.POSTER):
                audited = (
                    [(directory / file, blueprint)
                     for file, blueprint in zip(deck_files["slides"], deck_blueprint.slides)]
                    if mode == Mode.SLIDE else [(path, None)]
                )
                audited_paths = [artifact for artifact, _ in audited]
                mode_spatial = []
                steps = []
                for artifact, blueprint in audited:
                    controller = UnifiedRepairController(
                        artifact, mode, source_text=source_text, quiz=quiz, slide_blueprint=blueprint,
                    )
                    location = artifact.relative_to(out).as_posix()
                    initial = controller.diagnostic()
                    unified_trace.append({
                        "event": "probe", "artifact": artifact.name, "path": location, "before": initial,
                    })
                    if blueprint and blueprint.layout_params:
                        layout_step = layout_audit["slides"][blueprint.slide_number - 1]
                        unified_trace.append({"event": "layout_composer", "artifact": artifact.name,
                                              "path": location, **layout_step})
                    candidates = [] if blueprint and blueprint.layout_params else layout_candidates(controller.report, mode)
                    for description, css in candidates:
                        if not controller.report.blockers:
                            break
                        decision = controller.step(AtomicEdit(
                            old="</head>", new=f"<style>{css}</style></head>", description=description
                        ))
                        unified_trace.append({
                            "event": "repair", "artifact": artifact.name, "path": location, **decision
                        })
                        steps.append(RepairStep(
                            edit=description, before=decision["blockers_before"], after=decision["blockers_after"],
                            delta_viol=decision["blockers_after"] - decision["blockers_before"],
                            accepted=decision["accepted"], rolled_back=decision["rolled_back"],
                        ))
                    final = controller.diagnostic()
                    mode_spatial.append(controller.spatial_report)
                    unified_reports.append({
                        **final, "path": location, "mode": mode.value,
                        "probe_modes": {
                            "spatial": "chromium_geometry", "visual": "chromium_asset_and_coverage",
                            "content": "source_metric_and_quiz_evidence", "coherence": "rendered_structure",
                        },
                    })
                    unified_trace.append({
                        "event": "decision", "artifact": artifact.name, "path": location,
                        "decision": "needs_repair" if final["blockers"] else "accepted",
                        "before": initial, "after": final,
                    })
                save(out / "spatial/issues_report.json", unified_reports)
                ordered_trace = sorted(unified_trace, key=lambda event: event["event"] == "editorial_repair")
                save(out / "spatial/repair_trace.json", ordered_trace)
                if mode == Mode.SLIDE:
                    from zephylo.library.slide_templates import apply_rendered_quality
                    final_quality = [item for item in unified_reports if item["mode"] == "slide"]
                    deck_blueprint = apply_rendered_quality(deck_blueprint, final_quality)
                    from zephylo.evaluation.rendered_deck import SNAPSHOT, score_pages

                    rendered_pages = []
                    visual_reviews = []
                    screenshot_dir = directory / "png"
                    screenshot_dir.mkdir(exist_ok=True)
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.launch()
                        page = browser.new_page(viewport={"width": 1280, "height": 720})
                        for artifact in audited_paths:
                            page.goto(artifact.as_uri(), wait_until="load")
                            page.evaluate("document.fonts.ready")
                            rendered_pages.append(dict(page.evaluate(SNAPSHOT), slide=int(artifact.stem.split("_")[-1])))
                            page.screenshot(path=str(screenshot_dir / f"{artifact.stem}.png"))
                        browser.close()
                    if not client.offline:
                        for artifact in audited_paths:
                            result = evaluate_aesthetic_visual(screenshot_dir / f"{artifact.stem}.png", [], mode, client)
                            visual_reviews.append({
                                "slide": artifact.stem, "status": result["status"],
                                "score": result["aesthetic_score"] if result["status"] == "online" else None,
                                "subscores": result["subscores"] if result["status"] == "online" else None,
                                "critiques": result["critiques"],
                            })
                    save(out / "spatial/visual_reviews.json", visual_reviews)
                    quality = score_pages(
                        rendered_pages, (out / "narrative/paper_full.md").read_text(encoding="utf-8"),
                        [figure.name for figure in (out / "figures").glob("*.png")],
                    )
                    deck_blueprint.carp_score.update(quality)
                    save(out / "rendered_quality.json", quality)
                    save(directory / "deck_blueprint.json", deck_blueprint.model_dump(mode="json"))
                spatial = SpatialReport(
                    mode=mode, observations=sum(report.observations for report in mode_spatial),
                    violations=[issue for report in mode_spatial for issue in report.violations],
                    measurements={f"{artifact.name}:{key}": value
                                  for artifact, report in zip(audited_paths, mode_spatial)
                                  for key, value in report.measurements.items()}
                    if len(mode_spatial) > 1 else mode_spatial[0].measurements,
                )
            else:
                controller = RepairController(path, mode)
                if controller.report.blockers and not client.offline:
                    shot_path = directory / f"{mode.value}_audit.png"
                    try:
                        with sync_playwright() as playwright:
                            browser = playwright.chromium.launch()
                            vp = (
                                {"width": 2000, "height": 1415}
                                if mode == Mode.POSTER
                                else {"width": 1440, "height": 900}
                                if mode == Mode.WEB
                                else {"width": 1280, "height": 720}
                            )
                            page = browser.new_page(viewport=vp)
                            page.goto(path.as_uri())
                            page.screenshot(path=str(shot_path))
                            browser.close()
                    except Exception:
                        shot_path = None
                    for visual_edit in propose_visual_repairs(
                        path.read_text(), controller.report, shot_path, mode, client
                    ):
                        if not controller.report.blockers:
                            break
                        if path.read_text().count(visual_edit.old) == 1:
                            controller.step(visual_edit)
                edits = [
                    (
                        "header h1{font-size:",
                        "header h1{overflow-wrap:anywhere;font-size:",
                        "Wrap long scientific titles",
                    ),
                    (
                        "main{display:grid;",
                        "main{display:grid;align-content:start;",
                        "Align grid content",
                    ),
                    ("footer{", "footer{overflow-wrap:anywhere;", "Wrap source locators"),
                ]
                for old, new, description in edits:
                    if not controller.report.blockers:
                        break
                    if path.read_text().count(old) == 1:
                        controller.step(
                            AtomicEdit(old=old, new=new, description=description)
                        )
                spatial, steps = controller.report, controller.steps
            reports.append(spatial)
            repairs.extend(steps)
            save(
                out / f"{mode.value}_spatial_metrics.json", spatial.as_dict()
            )
            save(
                out / "spatial_metrics.json",
                {
                    "blockers": sum(report.blockers for report in reports),
                    "reports": [report.as_dict() for report in reports],
                },
            )
            save(
                out / "repair_trace.json",
                [report.model_dump(mode="json") for report in repairs],
            )
            if mode == Mode.POSTER:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(
                        viewport={"width": 2000, "height": 1415}, device_scale_factor=2
                    )
                    page.goto(path.as_uri())
                    page.screenshot(path=str(directory / "poster_4k.png"))
                    page.pdf(
                        path=str(directory / "poster_A0.pdf"),
                        width="1189mm",
                        height="841mm",
                        print_background=True,
                        scale=1,
                        prefer_css_page_size=False,
                    )
                    browser.close()
            credit = evaluate_deliverable(
                "\n".join(artifact.read_text() for artifact in audited_paths),
                quiz,
                spatial,
                steps,
                source_text=" ".join(source.excerpt for source in pack.sources),
                client=client,
            )
            failure = next(
                (
                    stage
                    for stage in ("extract", "plan", "render")
                    if credit.stage_gradients[stage]
                ),
                None,
            )
            trace = EpisodeTrace(
                episode_id=uuid.uuid4().hex,
                paper_id=out.name,
                mode=mode,
                spatial_blockers=spatial.blockers,
                quiz_score=credit.quiz_retention,
                fidelity=credit.scientific_rigor,
                cost=float(len(steps)),
                failure_stage=failure,
                evidence=[
                    str(path),
                    "Deterministic lexical quiz proxy; not human validation",
                ],
                repairs=steps,
                scores={key: getattr(credit, key) for key in OBJECTIVES},
                stage_gradients=credit.stage_gradients,
                policy_id=context.get("policy_id", policy.policy_id),
            )
            TraceStore(store / "traces").append(trace)
            episodes.append(trace.model_dump(mode="json"))
            save(out / "episode_trace.json", episodes)
            outputs[mode.value] = str(path)
        save(
            out / "spatial_metrics.json",
            {
                "blockers": sum(report.blockers for report in reports),
                "reports": [report.as_dict() for report in reports],
            },
        )
        save(
            out / "repair_trace.json",
            [report.model_dump(mode="json") for report in repairs],
        )
        save(out / "episode_trace.json", episodes)
        save(
            out / "brain_calls.json",
            {"provider": client.provider, "calls": client.call_log},
        )
        status = (
            "complete"
            if narrative_passed and all(report.blockers == 0 for report in reports)
            and all(report["blockers"] == 0 for report in unified_reports)
            else "needs_repair"
        )
        progress("finished", status, outputs=outputs)
        return {
            "status": status,
            "outputs": outputs,
            "pptx": pptx_output,
            "episodes": episodes,
            "policy_id": policy.policy_id,
        }
    except Exception as exc:
        progress("failed", "failed", error=type(exc).__name__ + ": " + str(exc))
        raise
    finally:
        calls = client.call_log if client else []
        model_durations = Counter()
        for row in calls:
            model_durations[row["stage"]] += row["latency_ms"]
        save(out / "run_summary.json", {
            "elapsed_seconds": round(monotonic() - started, 3),
            "stage_seconds": {key: round(value, 3) for key, value in durations.items()},
            "model_stage_seconds": {key: value / 1000 for key, value in model_durations.items()},
            "calls": len(calls),
            "generation_provider": client.provider if client else None,
            "generation_model": client.model_for_role("general") if client else None,
            "review_provider": client.review_provider if client else None,
            "review_model": client.model_for_role("narrative_judge") if client else None,
            "review_calls": review_call_stats(calls, client.provider, client.model_for_role("general")) if client
                            else review_call_stats(calls, None),
            "talk_delivery": delivery,
            "fallbacks": sum(row["status"] == "fallback" for row in calls),
            "errors": sum(row["status"] == "error" for row in calls),
            "fallback_reasons": dict(Counter(row["fallback_reason"] for row in calls if row["status"] == "fallback")),
        })
