"""Zephylo 3-Layer Content Architecture Engine:
1. `build_logic_graph(paper)` -> `PaperLogicGraph` (1 LLM call per paper, cached permanently to `logic_graph.json`)
2. `run_content_planner(logic, paper, ...)` -> `ContentPlanBundle` (3 lightweight parallel medium calls sharing `LogicGraph`)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import re
from typing import Any

from zephylo.contracts.logic_v4 import (
    ContentPlanBundle,
    LogicClaim,
    LogicEdge,
    LogicExhibit,
    PaperLogicGraph,
    PlannedSlide,
    PosterEvidenceBlock,
    PosterHeroVisual,
    PosterPlan,
    SlidePlan,
    TableSliceSpec,
    WebPlan,
    WebSectionPlan,
)
from zephylo.contracts.outline_v3 import (
    ROLES,
    SCREEN_MAX_WORDS,
    SPEECH_MAX_WORDS,
    SPEECH_MIN_WORDS,
    HeroKPI,
    word_count,
)
from zephylo.evolution.injector import format_evolved_rules_for_prompt
from zephylo.pipeline.v3.codex import call_codex_json
from zephylo.pipeline.v3.outline import (
    _enforce_screen_budget,
    _norm_kpis,
    _norm_role,
    _trim_words,
    build_context,
)
from zephylo.pipeline.v3.render import _parse_md_table


# ---------------------------------------------------------------------------
# Degradation accounting & text helpers
# ---------------------------------------------------------------------------
def _log_ok(entries: list[dict[str, Any]] | None) -> bool:
    """True if at least one logged LLM call for a stage succeeded."""
    return any(e.get("status") == "ok" for e in (entries or []))


def _degrade(log: list[dict[str, Any]], stage: str, reason: str) -> None:
    """Record an explicit degradation and print it to the server console.

    The degradation is surfaced in the console (stderr-visible via print) rather
    than as an on-page banner in Studio; status.json still carries the stage for
    programmatic inspection.
    """
    log.append({"stage": stage, "status": "degraded", "reason": reason})
    print(f"[degraded] stage={stage}: {reason}", flush=True)


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _safe_title(text: str, limit: int = 110) -> str:
    """Truncate on a word/sentence boundary so a title never ends mid-word."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    head = _SENTENCE_END.split(text, maxsplit=1)[0]
    if len(head) <= limit:
        return head
    cut = text[:limit]
    sp = cut.rfind(" ")
    return (cut[:sp] if sp > 40 else cut).rstrip(" ,;:-")


# ---------------------------------------------------------------------------
# Helpers & Deterministic Exhibit Metadata
# ---------------------------------------------------------------------------
def _deterministic_exhibits(paper: dict[str, Any]) -> dict[str, LogicExhibit]:
    """Build ground-truth exhibit catalog with exact parsed table row_keys & col_headers."""
    out: dict[str, LogicExhibit] = {}
    for f in paper.get("figures", []):
        fid = f["id"]
        out[fid] = LogicExhibit(
            exhibit_id=fid,
            kind="figure",
            page=max(1, int(f.get("page") or 1)),
            caption=str(f.get("caption") or fid)[:310],
        )
    for t in paper.get("tables", []):
        tid = t["id"]
        headers, rows = _parse_md_table(t.get("markdown", ""))
        row_keys = [r[0] for r in rows if r and r[0].strip()][:18]
        out[tid] = LogicExhibit(
            exhibit_id=tid,
            kind="table",
            page=max(1, int(t.get("page") or 1)),
            caption=str(t.get("caption") or tid)[:310],
            row_keys=row_keys,
            col_headers=headers[:14],
        )
    return out


def _norm_slice(raw: Any, valid_tables: set[str]) -> TableSliceSpec | None:
    if not isinstance(raw, dict):
        return None
    tid = str(raw.get("table_id") or "").strip()
    if tid not in valid_tables:
        return None
    rows = [str(x).strip()[:80] for x in (raw.get("row_selectors") or []) if str(x).strip()][:6]
    cols = [str(x).strip()[:60] for x in (raw.get("col_selectors") or []) if str(x).strip()][:6]
    cond = str(raw.get("condition_note") or "").strip()[:190]
    return TableSliceSpec(table_id=tid, row_selectors=rows, col_selectors=cols, condition_note=cond)


# ---------------------------------------------------------------------------
# Layer 1: Build PaperLogicGraph (1 LLM Call, Zero Medium Jargon)
# ---------------------------------------------------------------------------
def build_logic_graph(
    paper: dict[str, Any],
    *,
    log: list[dict[str, Any]] | None = None,
) -> PaperLogicGraph:
    """Extract the medium-agnostic scientific Claim-Evidence-Condition-Boundary graph."""
    ctx = build_context(paper)
    det_ex = _deterministic_exhibits(paper)
    ex_prompt_brief = [
        {
            "exhibit_id": ex.exhibit_id,
            "kind": ex.kind,
            "page": ex.page,
            "caption": ex.caption[:200],
            **({"row_keys": ex.row_keys, "col_headers": ex.col_headers} if ex.kind == "table" else {}),
        }
        for ex in det_ex.values()
    ]
    table_previews = {t["id"]: t["markdown"][:650] for t in ctx["tables"]}

    prompt = (
        "You are building Layer 1 (`PaperLogicGraph`) — the medium-agnostic scientific truth graph of a research paper.\n"
        "STRICT EPISTEMIC RULES:\n"
        "1. NO medium words ('slide', 'poster', 'column', 'page layout'). Capture pure scientific claims, evidence, controlled conditions, and scope boundaries.\n"
        "2. PREVENT GROUP MISMATCH: Every quantitative claim (`C1..Cn`) MUST state WHAT is compared against WHAT under WHICH controlled dataset/setup (`conditions`), linked to exact `supporting_exhibits` IDs.\n"
        "3. `hero_kpis`: 3 ABSOLUTE headline results `{value, label, context}` (e.g. `'3.60 FID'`, `'Class-conditional ImageNet 256x256'`, `'LDM-4-G (400M) vs ADM-G 4.59 FID (608M)'`). NEVER bare deltas.\n"
        "4. For each exhibit in `exhibit_annotations`, summarize `experimental_setup` and `key_comparison`.\n"
        "5. `edges`: 8-16 directed cross-section causal links (`motivates | explains | proves | qualifies`) connecting claim IDs (`C1..Cn`) and exhibit IDs (`figure_1`, `table_1`, ...).\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        "  \"one_line_breakthrough\": \"1 crisp sentence stating core mechanism + headline proof\",\n"
        "  \"hero_kpis\": [{\"value\": \"...\", \"label\": \"...\", \"context\": \"...\"}],\n"
        "  \"claims\": [{\"claim_id\": \"C1\", \"category\": \"problem|mechanism|benchmark|ablation|boundary\", "
        "\"statement\": \"...\", \"conditions\": \"...\", \"supporting_exhibits\": [\"table_1\"], \"source_locator\": \"Sec. 3 / p. 4\"}],\n"
        "  \"exhibit_annotations\": {\"table_1\": {\"experimental_setup\": \"...\", \"key_comparison\": \"...\"}},\n"
        "  \"mandatory_formulas\": [\"...\"],\n"
        "  \"boundaries\": [\"...\"],\n"
        "  \"edges\": [{\"source\": \"C1\", \"target\": \"C2\", \"relation\": \"motivates|explains|proves|qualifies\", \"rationale\": \"...\"}]\n"
        "}\n\n"
        f"PAPER TITLE: {ctx['title']}\n"
        f"SECTIONS: {json.dumps(ctx['sections'], ensure_ascii=False)}\n"
        f"EXHIBITS: {json.dumps(ex_prompt_brief, ensure_ascii=False)}\n"
        f"TABLE MARKDOWN PREVIEWS: {json.dumps(table_previews, ensure_ascii=False)}\n"
        f"PAPER BODY:\n{ctx['body_text'][:17500]}"
    )

    raw = call_codex_json(prompt, log=log, stage="logic_graph", timeout=300) or {}
    if log is not None and not _log_ok([e for e in log if e.get("stage") == "logic_graph"]):
        _degrade(log, "logic_graph", "LLM 调用失败，逻辑图来自确定性兜底（claims 抽取质量受限）")

    # Enrich deterministic exhibits with LLM semantic annotations
    ann = raw.get("exhibit_annotations") if isinstance(raw.get("exhibit_annotations"), dict) else {}
    for eid, ex_obj in det_ex.items():
        a = ann.get(eid) if isinstance(ann.get(eid), dict) else {}
        if a.get("experimental_setup"):
            ex_obj.experimental_setup = str(a["experimental_setup"])[:210]
        if a.get("key_comparison"):
            ex_obj.key_comparison = str(a["key_comparison"])[:250]

    valid_ex_ids = set(det_ex.keys())
    valid_cats = {"problem", "mechanism", "benchmark", "ablation", "boundary"}
    claims: list[LogicClaim] = []
    for idx, c in enumerate((raw.get("claims") or [])[:16], start=1):
        if not isinstance(c, dict) or not c.get("statement"):
            continue
        cid = str(c.get("claim_id") or f"C{idx}")[:20]
        cat = str(c.get("category") or "mechanism").lower()
        if cat not in valid_cats:
            cat = "mechanism"
        sup = [x for x in (c.get("supporting_exhibits") or []) if x in valid_ex_ids][:4]
        claims.append(
            LogicClaim(
                claim_id=cid,
                category=cat,  # type: ignore[arg-type]
                statement=str(c["statement"])[:350],
                conditions=str(c.get("conditions") or "")[:210],
                supporting_exhibits=sup,
                source_locator=str(c.get("source_locator") or "")[:55],
            )
        )

    if len(claims) < 3:
        # Deterministic fallback claims from sections so validation never crashes
        for idx, sec in enumerate(paper.get("sections", [])[:5], start=1):
            txt = (sec.get("paragraphs") or [{}])[0].get("text", sec.get("title", "Core finding"))[:260]
            if len(txt) >= 10:
                claims.append(LogicClaim(claim_id=f"C{idx}", category="mechanism", statement=txt))
            if len(claims) >= 4:
                break

    valid_rels = {"motivates", "explains", "proves", "qualifies"}
    edges: list[LogicEdge] = []
    for e in (raw.get("edges") or [])[:32]:
        if not isinstance(e, dict) or not e.get("source") or not e.get("target"):
            continue
        rel = str(e.get("relation") or "proves").lower()
        if rel not in valid_rels:
            rel = "proves"
        edges.append(
            LogicEdge(
                source=str(e["source"])[:60],
                target=str(e["target"])[:60],
                relation=rel,  # type: ignore[arg-type]
                rationale=str(e.get("rationale") or "")[:210],
            )
        )

    kpis = [HeroKPI(**k) for k in _norm_kpis(raw.get("hero_kpis"))]
    breakthrough = str(raw.get("one_line_breakthrough") or claims[0].statement)[:310]

    return PaperLogicGraph(
        paper_id=paper["paper_id"],
        title=paper["title"],
        one_line_breakthrough=breakthrough,
        hero_kpis=kpis,
        claims=claims,
        exhibits=list(det_ex.values()),
        mandatory_formulas=[str(x)[:290] for x in (raw.get("mandatory_formulas") or [])][:8],
        boundaries=[str(x)[:290] for x in (raw.get("boundaries") or [])][:8],
        edges=edges,
    )


# ---------------------------------------------------------------------------
# Layer 2: Unified ContentPlanner (3 Medium-Specific Branches on Shared LogicGraph)
# ---------------------------------------------------------------------------
def _logic_brief_json(logic: PaperLogicGraph) -> str:
    return json.dumps(logic.model_dump(), ensure_ascii=False)


def _plan_slide_branch(
    logic: PaperLogicGraph,
    *,
    target_slides: int,
    audience: str,
    minutes: int,
    directives: str,
    log: list[dict[str, Any]],
) -> SlidePlan:
    valid_ex = {e.exhibit_id for e in logic.exhibits}
    valid_tables = {e.exhibit_id for e in logic.exhibits if e.kind == "table"}
    evolved_rules = format_evolved_rules_for_prompt("slide", "layer2_planner")
    extra = (f"USER DIRECTIVES: {directives}\n" if directives else "") + evolved_rules

    prompt = (
        "You are the `SlidePlan` branch of Zephylo's ContentPlanner (Assertion-Evidence + Chain-of-Speech).\n"
        f"Target: {minutes}-minute live talk ({target_slides - 1}-{target_slides} slides) for {audience}.\n"
        f"{extra}"
        "MEDIUM RHETORIC RULES FOR SLIDES:\n"
        "1. Linear QUD Progression: Each slide answers the question raised by the previous slide's `transition`, then plants the next question.\n"
        f"2. Screen vs Speech Split: `screen` holds ONLY 2-3 terse evidence bullets (<= {SCREEN_MAX_WORDS - 8} words total: numbers, symbols, compact comparisons). `speech` holds {SPEECH_MIN_WORDS}-{SPEECH_MAX_WORDS} words of natural spoken reasoning ending with `transition`.\n"
        "3. SAFE TABLE SLICING: Whenever a slide cites a table in `exhibits`, populate `table_slice` with `table_id`, 2-4 decisive `row_selectors` (from that table's `row_keys`), key `col_selectors`, and `condition_note` so the audience sees big, readable comparison rows instead of a tiny 12-row table!\n"
        "4. Each exhibit ID used AT MOST ONCE across the deck. Final slide MUST have `role: \"conclusion\"`.\n"
        "Return ONLY valid JSON:\n"
        "{\"slides\": [{\"slide_number\": 1, \"role\": \"intro|background|method|experiments|ablation|limitations|conclusion\", "
        "\"title\": \"Assertion title\", \"core_takeaway\": \"1-sentence answer\", \"screen\": [\"...\"], \"speech\": \"...\", "
        "\"exhibits\": [\"figure_1\"], \"table_slice\": {\"table_id\": \"table_1\", \"row_selectors\": [\"...\"], \"col_selectors\": [\"...\"], \"condition_note\": \"...\"}, "
        "\"claim_ids\": [\"C1\"], \"transition\": \"...\"}]}\n\n"
        f"SHARED_PAPER_LOGIC_GRAPH:\n{_logic_brief_json(logic)}"
    )

    raw = call_codex_json(prompt, log=log, stage="plan_slide", timeout=300) or {}
    if not _log_ok([e for e in log if e.get("stage") == "plan_slide"]):
        _degrade(log, "plan_slide", "LLM 调用失败，SlidePlan 来自逻辑图确定性兜底（标题/要点为 claim 摘录）")
    raw_slides = raw.get("slides") if isinstance(raw.get("slides"), list) else []

    seen_ex: set[str] = set()
    planned: list[PlannedSlide] = []
    for s in raw_slides[:15]:
        if not isinstance(s, dict) or not s.get("title"):
            continue
        exs = []
        for eid in s.get("exhibits") or []:
            if eid in valid_ex and eid not in seen_ex:
                seen_ex.add(eid)
                exs.append(eid)
        exs = exs[:2]
        ts = _norm_slice(s.get("table_slice"), valid_tables)
        if ts and ts.table_id not in exs and ts.table_id not in seen_ex and len(exs) < 2:
            seen_ex.add(ts.table_id)
            exs.append(ts.table_id)
        elif ts and ts.table_id not in exs:
            ts = None

        raw_screen = [str(x).strip() for x in (s.get("screen") or []) if str(x).strip()][:4]
        if not raw_screen:
            raw_screen = [str(s.get("core_takeaway") or s["title"])[:140]]
        screen = _enforce_screen_budget(raw_screen)
        speech_raw = " ".join(str(s.get("speech") or "").split())
        if word_count(speech_raw) < 30:
            speech_raw = f"{s.get('core_takeaway', s['title'])} {' '.join(screen)} {s.get('transition', '')}".strip()
        speech = _trim_words(speech_raw, SPEECH_MAX_WORDS + 8)

        planned.append(
            PlannedSlide(
                slide_number=len(planned) + 1,
                role=_norm_role(s.get("role")),  # type: ignore[arg-type]
                title=str(s["title"])[:155],
                core_takeaway=str(s.get("core_takeaway") or s["title"])[:310],
                screen=screen,
                speech=speech,
                exhibits=exs,
                table_slice=ts,
                claim_ids=[str(c)[:20] for c in (s.get("claim_ids") or [])][:4],
                transition=str(s.get("transition") or "")[:190],
            )
        )

    if len(planned) < 3:
        # Deterministic fallback from LogicGraph claims
        for idx, cl in enumerate(logic.claims[:6], start=1):
            role = "intro" if idx == 1 else ("conclusion" if idx == len(logic.claims[:6]) else "method")
            # Second screen bullet: the controlled condition, else the claim's
            # source locator — never a bare English placeholder the reader can see.
            cond_or_loc = cl.conditions[:90] or cl.source_locator or ""
            screen_items = [cl.statement[:120]]
            if cond_or_loc:
                screen_items.append(cond_or_loc)
            planned.append(
                PlannedSlide(
                    slide_number=idx,
                    role=role,  # type: ignore[arg-type]
                    title=_safe_title(cl.statement, 110),
                    core_takeaway=cl.statement,
                    screen=_enforce_screen_budget(screen_items),
                    speech=_trim_words((cl.statement + " " + cl.conditions + " ") * 2, 70),
                    exhibits=[e for e in cl.supporting_exhibits if e in valid_ex and e not in seen_ex][:1],
                    claim_ids=[cl.claim_id],
                )
            )
            seen_ex.update(planned[-1].exhibits)

    planned[-1].role = "conclusion"
    for i, sl in enumerate(planned, start=1):
        sl.slide_number = i
    return SlidePlan(audience=audience, duration_minutes=minutes, slides=planned)


def _plan_poster_branch(
    logic: PaperLogicGraph,
    *,
    audience: str,
    directives: str,
    log: list[dict[str, Any]],
) -> PosterPlan:
    valid_figs = {e.exhibit_id for e in logic.exhibits if e.kind == "figure"}
    valid_tables = {e.exhibit_id for e in logic.exhibits if e.kind == "table"}
    evolved_rules = format_evolved_rules_for_prompt("poster", "layer2_planner")
    extra = (f"USER DIRECTIVES: {directives}\n" if directives else "") + evolved_rules

    prompt = (
        "You are the `PosterPlan` branch of Zephylo's ContentPlanner (Paper2Poster Intellectual Compression).\n"
        f"Target Audience: {audience} scanning an A0 conference poster in 30-90 seconds WITHOUT a speaker present.\n"
        f"{extra}"
        "MEDIUM RHETORIC RULES FOR POSTERS:\n"
        "1. ZERO CLIFFHANGERS, SELF-CONTAINED UNITS: Every block must pair its claim title + controlled `condition_badge` + key visual/sliced table + concise `scope_note` in the SAME block.\n"
        "2. `hero_visual`: Pick the single best architecture/framework figure (`figure_id`), optional `secondary_figure_id` (qualitative showcase if >=4 figures exist, distinct from other blocks), and 2 crisp mechanism bullets.\n"
        "3. `evidence_blocks`: Produce 4 self-contained blocks in roles: `motivation`, `formulation`, `benchmark`, `ablation`.\n"
        "4. SAFE TABLE SLICING: In `benchmark` (and `formulation`/`ablation` if tabular), specify `table_slice` with 3-5 decisive `row_selectors` (from `row_keys` — e.g. strongest baselines + our variants), key `col_selectors`, and exact `condition_note`. NEVER duplicate a figure across hero_visual and evidence_blocks!\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        "  \"headline_thesis\": \"1 self-contained punchy sentence\",\n"
        "  \"hero_visual\": {\"title\": \"Core Architecture & Mechanism\", \"figure_id\": \"figure_1\", \"secondary_figure_id\": \"\", \"mechanism_points\": [\"...\", \"...\"], \"claim_ids\": [\"C2\"]},\n"
        "  \"evidence_blocks\": [\n"
        "    {\"block_id\": \"B1\", \"role\": \"motivation|formulation|benchmark|ablation\", \"title\": \"...\", "
        "\"condition_badge\": \"Dataset / setup\", \"figure_id\": \"\", "
        "\"table_slice\": {\"table_id\": \"table_1\", \"row_selectors\": [\"...\"], \"col_selectors\": [\"...\"], \"condition_note\": \"...\"}, "
        "\"points\": [\"...\"], \"scope_note\": \"...\", \"claim_ids\": [\"C1\"]}\n"
        "  ],\n"
        "  \"takeaways\": [\"...\", \"...\", \"...\"],\n"
        "  \"scope_boundaries\": [\"...\", \"...\"]\n"
        "}\n\n"
        f"SHARED_PAPER_LOGIC_GRAPH:\n{_logic_brief_json(logic)}"
    )

    raw = call_codex_json(prompt, log=log, stage="plan_poster", timeout=260) or {}
    if not _log_ok([e for e in log if e.get("stage") == "plan_poster"]):
        _degrade(log, "plan_poster", "LLM 调用失败，PosterPlan 来自逻辑图确定性兜底")
    used_figs: set[str] = set()

    hv_raw = raw.get("hero_visual") if isinstance(raw.get("hero_visual"), dict) else {}
    h_fig = str(hv_raw.get("figure_id") or "")
    if h_fig not in valid_figs:
        h_fig = next(iter(valid_figs), "")
    if h_fig:
        used_figs.add(h_fig)
    sec_fig = str(hv_raw.get("secondary_figure_id") or "")
    if sec_fig not in valid_figs or sec_fig in used_figs:
        sec_fig = ""
    if sec_fig:
        used_figs.add(sec_fig)

    hero_visual = PosterHeroVisual(
        title=str(hv_raw.get("title") or "Core Architecture & Method Overview")[:115],
        figure_id=h_fig,
        secondary_figure_id=sec_fig,
        mechanism_points=[str(x)[:200] for x in (hv_raw.get("mechanism_points") or []) if str(x).strip()][:3]
        or [logic.one_line_breakthrough[:180]],
        claim_ids=[str(c)[:20] for c in (hv_raw.get("claim_ids") or [])][:4],
    )

    valid_roles = ("motivation", "formulation", "benchmark", "ablation")
    blocks: list[PosterEvidenceBlock] = []
    for idx, b in enumerate((raw.get("evidence_blocks") or [])[:4], start=1):
        if not isinstance(b, dict) or not b.get("title"):
            continue
        r = str(b.get("role") or valid_roles[min(idx - 1, 3)]).lower()
        if r not in valid_roles:
            r = valid_roles[min(idx - 1, 3)]
        bf = str(b.get("figure_id") or "")
        if bf not in valid_figs or bf in used_figs:
            bf = ""
        if bf:
            used_figs.add(bf)
        ts = _norm_slice(b.get("table_slice"), valid_tables)
        blocks.append(
            PosterEvidenceBlock(
                block_id=str(b.get("block_id") or f"P{idx}")[:20],
                role=r,  # type: ignore[arg-type]
                title=str(b["title"])[:115],
                condition_badge=str(b.get("condition_badge") or (ts.condition_note if ts else ""))[:155],
                figure_id=bf,
                table_slice=ts,
                points=[str(x)[:200] for x in (b.get("points") or []) if str(x).strip()][:3],
                scope_note=str(b.get("scope_note") or "")[:190],
                claim_ids=[str(c)[:20] for c in (b.get("claim_ids") or [])][:4],
            )
        )

    while len(blocks) < 3:
        role_fill = valid_roles[len(blocks)]
        cl = logic.claims[min(len(blocks), len(logic.claims) - 1)]
        rem_fig = next((f for f in valid_figs if f not in used_figs), "")
        if rem_fig:
            used_figs.add(rem_fig)
        blocks.append(
            PosterEvidenceBlock(
                block_id=f"P{len(blocks) + 1}",
                role=role_fill,  # type: ignore[arg-type]
                title=cl.statement[:90],
                condition_badge=cl.conditions[:140],
                figure_id=rem_fig,
                points=[cl.statement[:180]],
                claim_ids=[cl.claim_id],
            )
        )

    takeaways = [str(x)[:210] for x in (raw.get("takeaways") or []) if str(x).strip()][:3]
    if not takeaways:
        takeaways = [c.statement[:190] for c in logic.claims[-3:]]
    scopes = [str(x)[:210] for x in (raw.get("scope_boundaries") or logic.boundaries) if str(x).strip()][:3]

    return PosterPlan(
        headline_thesis=str(raw.get("headline_thesis") or logic.one_line_breakthrough)[:250],
        hero_kpis=list(logic.hero_kpis)[:3],
        hero_visual=hero_visual,
        evidence_blocks=blocks,
        takeaways=takeaways,
        scope_boundaries=scopes,
    )


def _plan_web_branch(
    logic: PaperLogicGraph,
    *,
    audience: str,
    directives: str,
    log: list[dict[str, Any]],
) -> WebPlan:
    valid_figs = {e.exhibit_id for e in logic.exhibits if e.kind == "figure"}
    valid_tables = {e.exhibit_id for e in logic.exhibits if e.kind == "table"}
    evolved_rules = format_evolved_rules_for_prompt("web", "layer2_planner")
    extra = (f"USER DIRECTIVES: {directives}\n" if directives else "") + evolved_rules

    prompt = (
        "You are the `WebPlan` branch of Zephylo's ContentPlanner (Distill.pub / Project-Page Progressive Disclosure).\n"
        f"Target Audience: {audience} reading asynchronously (10-second skim AND 10-minute deep audit).\n"
        f"{extra}"
        "MEDIUM RHETORIC RULES FOR INTERACTIVE WEB:\n"
        "1. Pyramid Layering: Top `tldr` + `hero_figure_id` gives the 10-second takeaway.\n"
        "2. Build 4-5 navigable `sections` (e.g. Problem & Intuition, Method & Architecture, Main Benchmarks, Ablations & Failure Modes).\n"
        "3. DUAL-LAYER TABLES: In benchmark/ablation sections, set `highlight_table_slice` (2-4 key comparison rows for instant reading) AND list the underlying `full_table_ids` + `deep_dive_notes` (formulas, hyperparams, caveats) + `source_pages` for the expandable 'Deep Audit Drawer'!\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        "  \"tldr\": \"2-sentence crystal-clear overview\",\n"
        "  \"hero_figure_id\": \"figure_1\",\n"
        "  \"sections\": [\n"
        "    {\"section_id\": \"sec_1\", \"nav_label\": \"Method\", \"title\": \"...\", \"summary_lead\": \"...\", "
        "\"key_points\": [\"...\"], \"figure_ids\": [\"figure_2\"], "
        "\"highlight_table_slice\": {\"table_id\": \"table_1\", \"row_selectors\": [\"...\"], \"col_selectors\": [\"...\"], \"condition_note\": \"...\"}, "
        "\"full_table_ids\": [\"table_1\"], \"deep_dive_notes\": [\"...\"], \"source_pages\": [4, 6], \"claim_ids\": [\"C2\"]}\n"
        "  ]\n"
        "}\n\n"
        f"SHARED_PAPER_LOGIC_GRAPH:\n{_logic_brief_json(logic)}"
    )

    raw = call_codex_json(prompt, log=log, stage="plan_web", timeout=260) or {}
    if not _log_ok([e for e in log if e.get("stage") == "plan_web"]):
        _degrade(log, "plan_web", "LLM 调用失败，WebPlan 来自逻辑图确定性兜底")
    h_fig = str(raw.get("hero_figure_id") or "")
    if h_fig not in valid_figs:
        h_fig = next(iter(valid_figs), "")

    secs: list[WebSectionPlan] = []
    for idx, s in enumerate((raw.get("sections") or [])[:6], start=1):
        if not isinstance(s, dict) or not s.get("title"):
            continue
        fids = [x for x in (s.get("figure_ids") or []) if x in valid_figs][:3]
        ts = _norm_slice(s.get("highlight_table_slice"), valid_tables)
        ftids = [x for x in (s.get("full_table_ids") or []) if x in valid_tables][:3]
        if ts and ts.table_id not in ftids:
            ftids.insert(0, ts.table_id)
        pages = [int(p) for p in (s.get("source_pages") or []) if str(p).isdigit() and int(p) >= 1][:6]
        secs.append(
            WebSectionPlan(
                section_id=str(s.get("section_id") or f"wsec_{idx}")[:22],
                nav_label=str(s.get("nav_label") or f"Section {idx}")[:36],
                title=str(s["title"])[:135],
                summary_lead=str(s.get("summary_lead") or s["title"])[:310],
                key_points=[str(x)[:220] for x in (s.get("key_points") or []) if str(x).strip()][:4],
                figure_ids=fids,
                highlight_table_slice=ts,
                full_table_ids=ftids,
                deep_dive_notes=[str(x)[:260] for x in (s.get("deep_dive_notes") or []) if str(x).strip()][:5],
                source_pages=pages,
                claim_ids=[str(c)[:20] for c in (s.get("claim_ids") or [])][:5],
            )
        )

    if len(secs) < 3:
        for idx, cl in enumerate(logic.claims[:4], start=1):
            secs.append(
                WebSectionPlan(
                    section_id=f"wsec_{idx}",
                    nav_label=cl.category.title(),
                    title=_safe_title(cl.statement, 110),
                    summary_lead=cl.statement,
                    key_points=[cl.conditions] if cl.conditions else [],
                    figure_ids=[x for x in cl.supporting_exhibits if x in valid_figs][:2],
                    full_table_ids=[x for x in cl.supporting_exhibits if x in valid_tables][:2],
                    deep_dive_notes=list(logic.boundaries[:2]),
                    claim_ids=[cl.claim_id],
                )
            )

    return WebPlan(
        tldr=str(raw.get("tldr") or logic.one_line_breakthrough)[:310],
        hero_figure_id=h_fig,
        hero_kpis=list(logic.hero_kpis)[:3],
        sections=secs,
    )


def run_content_planner(
    logic: PaperLogicGraph,
    *,
    target_slides: int = 11,
    audience: str = "expert conference audience",
    minutes: int = 15,
    directives: str = "",
    mediums: tuple[str, ...] = ("slide", "poster", "web"),
    existing: ContentPlanBundle | None = None,
    log: list[dict[str, Any]] | None = None,
) -> ContentPlanBundle:
    """Execute the unified ContentPlanner across requested mediums in parallel (~25s total).

    When editing a single medium (e.g. `mediums=('poster',)` with `existing` bundle),
    ONLY that medium's branch calls the LLM while preserving the other plans untouched.
    """
    log_s: list[dict[str, Any]] = []
    log_p: list[dict[str, Any]] = []
    log_w: list[dict[str, Any]] = []

    want = set(mediums)
    slide_res: SlidePlan | None = existing.slide_plan if existing and "slide" not in want else None
    poster_res: PosterPlan | None = existing.poster_plan if existing and "poster" not in want else None
    web_res: WebPlan | None = existing.web_plan if existing and "web" not in want else None

    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_s = (
            pool.submit(
                _plan_slide_branch,
                logic,
                target_slides=target_slides,
                audience=audience,
                minutes=minutes,
                directives=directives,
                log=log_s,
            )
            if slide_res is None
            else None
        )
        fut_p = (
            pool.submit(_plan_poster_branch, logic, audience=audience, directives=directives, log=log_p)
            if poster_res is None
            else None
        )
        fut_w = (
            pool.submit(_plan_web_branch, logic, audience=audience, directives=directives, log=log_w)
            if web_res is None
            else None
        )

        if fut_s is not None:
            slide_res = fut_s.result()
        if fut_p is not None:
            poster_res = fut_p.result()
        if fut_w is not None:
            web_res = fut_w.result()

    if log is not None:
        log.extend(log_s + log_p + log_w)

    assert slide_res is not None and poster_res is not None and web_res is not None
    return ContentPlanBundle(
        paper_id=logic.paper_id,
        title=logic.title,
        audience=audience,
        duration_minutes=minutes,
        slide_plan=slide_res,
        poster_plan=poster_res,
        web_plan=web_res,
    )
