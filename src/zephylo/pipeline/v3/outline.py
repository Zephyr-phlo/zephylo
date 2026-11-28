"""Zephylo v3 Stage 2: networked outline ("Mechanism B", ported from paper_struct_lab).

Cross-section claim/evidence/boundary graph + enhanced global commitment + QUD flow
(round 1), deterministic hard-rule audit (0 tokens), diff-based round 2, then a final
deterministic guard (zero duplicate exhibits, last slide = conclusion) and strict
pydantic validation (``contracts.outline_v3``).

Stage 3 (``add_screen_speech``) splits every slide into ``screen`` (<=45 words of
evidence) and ``speech`` (60-80 words incl. the transition).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from zephylo.contracts.outline_v3 import (
    ROLES,
    SCREEN_MAX_WORDS,
    SPEECH_MAX_WORDS,
    SPEECH_MIN_WORDS,
    OutlineV3,
    word_count,
)
from zephylo.pipeline.v3.codex import call_codex_json

METRIC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|×|x\b|ms\b|s\b|GB\b|TB/s|BLEU|FID|PSNR|AUC|F1|mAP|FLOPs?|PPL|hours?|days?|GPUs?|M\b|B\b|K\b)",
    re.I,
)
MAIN_RES_ROLE_RE = re.compile(r"\b(main result|benchmark|comparison|baseline|bleu|wmt|imagenet|superglue)\b", re.I)


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------
def build_context(paper: dict[str, Any]) -> dict[str, Any]:
    """Shared Stage-1 context.  Appendix isolation already happened in extraction (v2)."""
    out_dir = Path(paper["out_dir"])
    md = (out_dir / "markdown.md").read_text(encoding="utf-8") if (out_dir / "markdown.md").is_file() else ""
    figs = [{"id": f["id"], "page": f["page"], "caption": (f.get("caption") or "")[:220], "path": f["path"],
             "aspect": f.get("aspect", 1.4)} for f in paper["figures"]]
    tabs = [{"id": t["id"], "page": t["page"], "caption": (t.get("caption") or "")[:220],
             "markdown": (t.get("markdown") or "")[:900], "is_ablation": bool(t.get("is_ablation")),
             "path": t["path"], "aspect": t.get("aspect", 2.0)} for t in paper["tables"]][:10]
    sections = [{
        "id": s["id"], "title": s["title"], "kind": s["kind"], "tp": s.get("tp", 0),
        "subsections": s.get("subsections", [])[:8],
        "cited_figures": sorted({n for p in s["paragraphs"] for n in p.get("cited_figures", [])}),
        "cited_tables": sorted({n for p in s["paragraphs"] for n in p.get("cited_tables", [])}),
    } for s in paper.get("sections", [])]
    return {"title": paper["title"], "paper_id": paper["paper_id"], "body_text": md[:22000],
            "sections": sections, "main_figures": figs, "tables": tabs}


def _valid_ids(ctx: dict[str, Any]) -> set[str]:
    return {f["id"] for f in ctx["main_figures"]} | {t["id"] for t in ctx["tables"]}


def _asset_brief(ctx: dict[str, Any]) -> dict[str, Any]:
    return {
        "main_figures": [{"id": f["id"], "page": f["page"], "caption": f["caption"]} for f in ctx["main_figures"]],
        "tables": [{"id": t["id"], "page": t["page"], "is_ablation": t["is_ablation"], "caption": t["caption"],
                    "markdown": t["markdown"][:600]} for t in ctx["tables"]],
    }


def _norm_role(role: Any) -> str:
    r = str(role or "method").strip().lower()
    if r in ROLES:
        return r
    for key in ROLES:
        if key in r:
            return key
    return {"abstract": "intro", "related": "background", "results": "experiments", "result": "experiments",
            "summary": "conclusion"}.get(r, "method")


def normalize_slides(raw: Any, valid: set[str], max_slides: int = 14) -> list[dict[str, Any]]:
    slides = raw.get("slides") if isinstance(raw, dict) else raw if isinstance(raw, list) else None
    if not isinstance(slides, list):
        return []
    out = []
    for s in slides[:max_slides]:
        if not isinstance(s, dict) or not s.get("title"):
            continue
        out.append({
            "slide_number": len(out) + 1,
            "role": _norm_role(s.get("role")),
            "title": str(s["title"])[:150],
            "core_takeaway": str(s.get("core_takeaway") or s["title"])[:300],
            "bullets": [str(b)[:240] for b in (s.get("bullets") or [])[:4] if str(b).strip()],
            "formulas_or_details": str(s.get("formulas_or_details") or "")[:300],
            "exhibits": [x for x in (s.get("exhibits") or []) if x in valid][:3],
            "limitations_or_notes": str(s.get("limitations_or_notes") or "")[:250],
            "transition": str(s.get("transition") or "")[:190],
            "screen": [str(x)[:300] for x in (s.get("screen") or [])[:4] if str(x).strip()],
            "speech": str(s.get("speech") or "")[:880],
        })
    return out


def _norm_kpis(raw: Any) -> list[dict[str, str]]:
    out = []
    for k in (raw or [])[:6]:
        if isinstance(k, dict) and k.get("value"):
            val, label, ctx = str(k["value"]), str(k.get("label") or ""), str(k.get("context") or "")
        else:
            text = str(k)
            m = METRIC_RE.search(text) or re.search(r"\d+(?:\.\d+)?\S*", text)
            if not m:
                continue
            val, label, ctx = m.group(0), text[:80], text[:200]
        val = " ".join(val.split())[:40]
        if not re.search(r"\d", val):
            continue
        out.append({"value": val, "label": (label or val)[:80], "context": ctx[:200]})
        if len(out) == 3:
            break
    return out


# ---------------------------------------------------------------------------
# Hard-rule audit (deterministic, 0 tokens)
# ---------------------------------------------------------------------------
def hard_rule_audit(slides: list[dict[str, Any]], ctx: dict[str, Any], min_slides: int = 9) -> list[str]:
    issues: list[str] = []
    figs = {f["id"] for f in ctx["main_figures"]}
    tabs = {t["id"]: t for t in ctx["tables"]}
    used: dict[str, int] = {}
    for s in slides:
        sn, role, tl = s["slide_number"], s["role"], s["title"].lower()
        for eid in s["exhibits"]:
            if eid in used:
                issues.append(f"Slide {sn} duplicates exhibit '{eid}' already used on Slide {used[eid]}.")
            used[eid] = sn
            if eid in tabs and tabs[eid]["is_ablation"] and role == "experiments" and MAIN_RES_ROLE_RE.search(tl) \
                    and "ablat" not in tl:
                issues.append(f"Slide {sn} ('{s['title']}') is a main results slide but attached ablation table "
                              f"'{eid}'. Move '{eid}' to an ablation slide.")
            if eid not in figs and eid not in tabs:
                issues.append(f"Slide {sn} references invalid/appendix exhibit '{eid}'.")
        if role in ("method", "experiments", "ablation"):
            blob = s["core_takeaway"] + " " + " ".join(s["bullets"]) + " " + s["formulas_or_details"]
            if not METRIC_RE.search(blob) and not s["exhibits"] and not s["formulas_or_details"]:
                issues.append(f"Slide {sn} ('{s['title']}') lacks concrete numbers, formulas, or exhibits.")
    if len(slides) < min_slides:
        issues.append(f"Outline has only {len(slides)} slides; expand to {min_slides}-{min_slides + 2} slides.")
    if not any(s["role"] in ("limitations", "conclusion") or s["limitations_or_notes"] for s in slides):
        issues.append("Outline lacks explicit limitations / scope boundaries.")
    if slides and slides[-1]["role"] != "conclusion":
        issues.append("Final slide must be a 'conclusion' slide combining scope boundaries and 2-3 take-home messages.")
    return issues


def _round2_diff(slides: list[dict[str, Any]], ctx: dict[str, Any], paper: dict[str, Any]) -> dict[str, Any]:
    used = {e for s in slides for e in s["exhibits"]}
    blob = " ".join(s["title"] + " " + s["core_takeaway"] + " " + " ".join(s["bullets"]) + " " +
                    s["formulas_or_details"] for s in slides).lower()
    snippets: list[str] = []
    for sec in paper.get("sections", []):
        for p in sec.get("paragraphs", []):
            sub = (p.get("subsection") or sec["title"]).lower()
            kws = [w for w in re.findall(r"[a-z]{4,}", sub) if w not in {"section", "introduction", "model", "results"}]
            if kws and not any(w in blob for w in kws[:2]):
                snippets.append(f"[{sec['title']} / {p.get('subsection', '')}] {p['text'][:320]}")
                if len(snippets) >= 6:
                    break
        if len(snippets) >= 6:
            break
    return {
        "unused_tables": [{"id": t["id"], "is_ablation": t["is_ablation"], "caption": t["caption"],
                           "markdown": t["markdown"][:420]} for t in ctx["tables"] if t["id"] not in used][:4],
        "unused_figures": [{"id": f["id"], "caption": f["caption"]} for f in ctx["main_figures"] if f["id"] not in used][:4],
        "uncovered_section_excerpts": snippets,
        "all_exhibit_captions": {**{f["id"]: f["caption"] for f in ctx["main_figures"]},
                                 **{t["id"]: t["caption"] for t in ctx["tables"]}},
    }


SLIDE_SCHEMA = (
    "{\"role\": \"intro|background|method|experiments|ablation|limitations|conclusion\", "
    "\"title\": \"sharp QUD question or claim\", \"core_takeaway\": \"direct 1-sentence answer with exact numbers\", "
    "\"bullets\": [\"deep technical point 1\", \"point 2\", \"point 3\"], "
    "\"formulas_or_details\": \"exact equation, algorithmic step, complexity, or hyperparameter\", "
    "\"exhibits\": [\"figure_1\"], \"limitations_or_notes\": \"explicit scope boundary or trade-off\", "
    "\"transition\": \"causal bridge to next slide's question\"}"
)


def _talk_line(target_slides: int, audience: str, minutes: int) -> str:
    return (f"Target: {minutes}-minute talk for {audience} ({target_slides - 1}-{target_slides} deep, "
            "high-breadth slides).\n")


def finalize(slides: list[dict[str, Any]], ctx: dict[str, Any], commitment: dict[str, Any],
             trace: dict[str, Any]) -> OutlineV3:
    """Deterministic guard + strict validation.  Never silently drops the contract."""
    seen: set[str] = set()
    removed = []
    for s in slides:
        keep = []
        for e in s["exhibits"]:
            if e in seen:
                removed.append((s["slide_number"], e))
            else:
                seen.add(e)
                keep.append(e)
        s["exhibits"] = keep
    if removed:
        trace.setdefault("guard_actions", []).append({"dedup_removed": removed})
    if slides and slides[-1]["role"] != "conclusion":
        last = slides[-1]
        if last["role"] == "limitations" or re.search(r"conclu|take-?home|summary|limitation", last["title"], re.I):
            trace.setdefault("guard_actions", []).append({"relabel_last_as_conclusion": last["slide_number"]})
            last["role"] = "conclusion"
    for i, s in enumerate(slides, start=1):
        s["slide_number"] = i
    return OutlineV3(
        paper_id=ctx["paper_id"],
        title=ctx["title"],
        hero_kpis=_norm_kpis(commitment.get("hero_kpis")),
        mandatory_formulas=[str(x)[:300] for x in (commitment.get("mandatory_formulas") or [])][:8],
        boundaries=[str(x)[:300] for x in (commitment.get("boundaries") or [])][:6],
        slides=slides,
        valid_exhibits=sorted(_valid_ids(ctx)),
    )


def generate_outline(
    paper: dict[str, Any],
    *,
    target_slides: int = 11,
    audience: str = "expert conference audience",
    minutes: int = 15,
    directives: str = "",
    log: list[dict[str, Any]] | None = None,
) -> tuple[OutlineV3, dict[str, Any]]:
    """Run Mechanism B and return (validated outline, trace)."""
    t0 = time.perf_counter()
    log = log if log is not None else []
    ctx = build_context(paper)
    valid = _valid_ids(ctx)
    extra = f"USER DIRECTIVES (obey): {directives}\n" if directives else ""
    p1 = (
        "You are executing our upgraded Networked Narrative Mechanism (Cross-Section Claim-Evidence-Boundary Graph + "
        "Enhanced Global Commitment + QUD Audience Question-Answer Flow).\n"
        + _talk_line(target_slides, audience, minutes) + extra +
        "STRICT RULES:\n"
        "1. Break section walls: link intro claims <-> concrete method equations/architectures <-> exact quantitative proof tables <-> explicit failure/compute boundaries.\n"
        "2. Frame each slide title as a sharp expert-audience question OR crisp scientific claim answered immediately in `core_takeaway` with exact paper numbers.\n"
        "3. HARD EXHIBIT GROUNDING: Each exhibit ID may be used AT MOST ONCE across the entire deck. NEVER put an ablation table (is_ablation=true) on a main benchmark comparison slide; put ablation tables ONLY on ablation slides!\n"
        "4. DEPTH & BREADTH: Include exact equations/complexity/hyperparameters in `formulas_or_details`, real baseline vs method numbers from `tables`, and smooth causal `transition` to the next slide.\n"
        "5. CONCLUSION CLOSURE: The FINAL slide MUST have `role: \"conclusion\"` titled as Limitations & Take-Home Conclusion, summarizing scope boundaries AND 2-3 crisp take-home messages.\n"
        "6. hero_kpis: exactly 3 ABSOLUTE headline results as objects {value (number+unit, e.g. '28.4 BLEU'), label (metric + benchmark), context (vs. which baseline)}. NEVER relative deltas like '2 BLEU'.\n"
        "Return ONLY valid JSON:\n"
        "{\"enhanced_commitment\": {\"hero_kpis\": [{\"value\": \"28.4 BLEU\", \"label\": \"WMT14 En-De\", \"context\": \"...\"}], "
        "\"mandatory_formulas\": [\"...\"], \"mandatory_tables\": [\"table_1\"], \"boundaries\": [\"...\"]},\n"
        " \"cross_links\": [{\"from\": \"claim_or_method\", \"to\": \"exhibit_or_boundary\", \"relation\": \"proves|bounds|explains\"}],\n"
        f" \"slides\": [{SLIDE_SCHEMA}]}}\n\n"
        f"PAPER TITLE: {ctx['title']}\n"
        f"SECTIONS_WITH_CITATIONS: {json.dumps(ctx['sections'], ensure_ascii=False)}\n"
        f"CLEAN_ASSET_DICTIONARY (appendix exhibits already isolated): {json.dumps(_asset_brief(ctx), ensure_ascii=False)}\n"
        f"FULL PAPER BODY:\n{ctx['body_text'][:18000]}"
    )
    draft = call_codex_json(p1, log=log, stage="outline_round1", timeout=300)
    draft_slides = normalize_slides(draft, valid)
    if not draft_slides:
        raise RuntimeError("v3 outline round 1 returned no slides (codex unavailable or invalid JSON)")
    commitment = (draft or {}).get("enhanced_commitment") or {}
    issues = hard_rule_audit(draft_slides, ctx, min_slides=max(5, target_slides - 2))
    issues_block = "\n".join(f"- [HARD RULE] {x}" for x in issues) if issues else \
        "- [HARD RULE] 0 deterministic violations (keep 0 duplicates, 0 mismatches, and final conclusion slide!)."
    p2 = (
        "You are our Diff-Based Hybrid Hard-Rule & Technical-Depth Critic + Reviser (Round 2).\n" + extra +
        "Upgrade the Draft Outline concisely using ONLY the compact Diff Context below:\n"
        "1. Fix every [HARD RULE] violation (0 duplicate exhibits; ablation tables ONLY on ablation slides; final slide MUST have role='conclusion' with Limitations + 2-3 Take-Home Messages).\n"
        "2. Check `unused_tables` and `uncovered_section_excerpts` for any missing Hard conceptual explanations, secondary datasets/transfer tasks, or ablations, and weave them in concisely.\n"
        "3. Verify every slide's `exhibits` ID matches its exact caption in `all_exhibit_captions`.\n"
        f"AUDIT FINDINGS:\n{issues_block}\n"
        "Return ONLY valid JSON: {\"critique_summary\": \"1-2 concise Chinese sentences on what gaps were filled\", \"slides\": [same schema]}.\n\n"
        f"CURRENT_SLIDES: {json.dumps({'slides': draft_slides}, ensure_ascii=False)}\n"
        f"DIFF_CONTEXT: {json.dumps(_round2_diff(draft_slides, ctx, paper), ensure_ascii=False)}"
    )
    rev = call_codex_json(p2, log=log, stage="outline_round2", timeout=300)
    slides = normalize_slides(rev, valid) or draft_slides
    trace: dict[str, Any] = {
        "mechanism": "networked_qud_v3",
        "round1_hard_issues": issues,
        "critique": (rev or {}).get("critique_summary", ""),
        "cross_links": (draft or {}).get("cross_links", []),
        "mandatory_tables": commitment.get("mandatory_tables", []),
    }
    trace["round2_remaining_issues"] = hard_rule_audit(slides, ctx, min_slides=max(5, target_slides - 2))
    outline = finalize(slides, ctx, commitment, trace)
    trace["latency_s"] = round(time.perf_counter() - t0, 1)
    return outline, trace


# ---------------------------------------------------------------------------
# Stage 3: screen / speech split
# ---------------------------------------------------------------------------
def _trim_words(text: str, n: int) -> str:
    words = text.split()
    return text if len(words) <= n else " ".join(words[:n]).rstrip(",;:") + "…"


def _enforce_screen_budget(screen: list[str]) -> list[str]:
    out, total = [], 0
    for line in screen:
        w = word_count(line)
        if total + w > SCREEN_MAX_WORDS:
            room = SCREEN_MAX_WORDS - total
            if room >= 5:
                out.append(_trim_words(line, room))
            break
        out.append(line)
        total += w
    return out


def _fallback_speech(s: dict[str, Any]) -> str:
    text = " ".join(x for x in [s["core_takeaway"], *s["bullets"][:2], s["transition"]] if x)
    return _trim_words(text, SPEECH_MAX_WORDS)


def add_screen_speech(outline: OutlineV3, paper: dict[str, Any], *, log: list[dict[str, Any]] | None = None,
                      only: set[int] | None = None) -> tuple[OutlineV3, dict[str, Any]]:
    """Split each slide into on-screen evidence and spoken narration (one batched LLM call)."""
    data = outline.model_dump()
    targets = [s for s in data["slides"] if only is None or s["slide_number"] in only]
    brief = [{k: s[k] for k in ("slide_number", "role", "title", "core_takeaway", "bullets", "formulas_or_details",
                                "exhibits", "limitations_or_notes", "transition")} for s in targets]
    prompt = (
        "You split conference-talk slides into what is SHOWN and what is SAID.\n"
        "For every slide return:\n"
        f"- screen: 2-3 short evidence lines, TOTAL <= {SCREEN_MAX_WORDS - 5} words per slide. Show evidence, not prose: metric names, "
        "exact numbers, the compared conditions (method vs baseline), key formula symbols. No full sentences, no 'we'.\n"
        f"- speech: ~20 seconds of natural spoken narration, {SPEECH_MIN_WORDS}-{SPEECH_MAX_WORDS} words. Explain WHY the evidence matters, "
        "interpret the numbers instead of reading the screen verbatim, never list a table of contents, and END with the "
        "slide's transition sentence leading to the next slide (the final slide ends with a closing remark).\n"
        "Keep every number faithful to the slide content. Return ONLY valid JSON: "
        "{\"slides\": [{\"slide_number\": 1, \"screen\": [\"...\"], \"speech\": \"...\"}]}\n\n"
        f"PAPER: {outline.title}\nSLIDES: {json.dumps(brief, ensure_ascii=False)}"
    )
    raw = call_codex_json(prompt, log=log, stage="screen_speech", timeout=300)
    got = {int(x.get("slide_number", 0)): x for x in (raw or {}).get("slides", []) if isinstance(x, dict)}
    stats = {"llm_ok": bool(got), "trimmed_screen": 0, "fallback_speech": 0}
    for s in data["slides"]:
        if only is not None and s["slide_number"] not in only:
            continue
        g = got.get(s["slide_number"], {})
        screen = [str(x).strip() for x in (g.get("screen") or []) if str(x).strip()][:4]
        if not screen:
            screen = [s["core_takeaway"], *s["bullets"][:2]]
        trimmed = _enforce_screen_budget(screen)
        if trimmed != screen:
            stats["trimmed_screen"] += 1
        s["screen"] = trimmed
        speech = " ".join(str(g.get("speech") or "").split())
        if not speech or word_count(speech) < SPEECH_MIN_WORDS - 15:
            speech = _fallback_speech(s)
            stats["fallback_speech"] += 1
        s["speech"] = _trim_words(speech, SPEECH_MAX_WORDS + 10)
    return OutlineV3.model_validate(data), stats


# ---------------------------------------------------------------------------
# Stage 5: one-sentence global edit and single-slide regeneration
# ---------------------------------------------------------------------------
def revise_outline_global(outline: OutlineV3, paper: dict[str, Any], instruction: str,
                          *, log: list[dict[str, Any]] | None = None) -> tuple[OutlineV3, dict[str, Any]]:
    """Apply a one-sentence global edit (audience / duration / depth) to the whole outline."""
    ctx = build_context(paper)
    valid = _valid_ids(ctx)
    cur = [{k: v for k, v in s.items() if k not in ("screen", "speech")} for s in outline.model_dump()["slides"]]
    prompt = (
        "You revise a conference-talk outline according to ONE user instruction (it may change audience, duration, "
        "level of detail, or emphasis). Apply it globally: add/merge/drop slides as needed (e.g. 'less derivation' => "
        "fewer method/derivation slides, formulas compressed). Keep: each exhibit ID at most once, only IDs from "
        "ASSETS, exact paper numbers, final slide role='conclusion'.\n"
        f"USER INSTRUCTION: {instruction}\n"
        f"Return ONLY valid JSON: {{\"change_summary\": \"1 Chinese sentence\", \"slides\": [{SLIDE_SCHEMA}]}}\n\n"
        f"ASSETS: {json.dumps(_asset_brief(ctx), ensure_ascii=False)}\n"
        f"CURRENT_SLIDES: {json.dumps(cur, ensure_ascii=False)}"
    )
    raw = call_codex_json(prompt, log=log, stage="outline_global_edit", timeout=300)
    slides = normalize_slides(raw, valid)
    if not slides:
        raise RuntimeError("global edit returned no slides")
    trace: dict[str, Any] = {"instruction": instruction, "change_summary": (raw or {}).get("change_summary", "")}
    commitment = {"hero_kpis": [k.model_dump() for k in outline.hero_kpis],
                  "mandatory_formulas": outline.mandatory_formulas, "boundaries": outline.boundaries}
    new = finalize(slides, ctx, commitment, trace)
    return new, trace


def regenerate_slide(outline: OutlineV3, paper: dict[str, Any], slide_number: int, instruction: str,
                     *, log: list[dict[str, Any]] | None = None) -> tuple[OutlineV3, dict[str, Any]]:
    """Regenerate only one slide (content + screen + speech); all other slides stay byte-identical."""
    ctx = build_context(paper)
    valid = _valid_ids(ctx)
    data = outline.model_dump()
    idx = slide_number - 1
    if not 0 <= idx < len(data["slides"]):
        raise ValueError("slide_number out of range")
    target = data["slides"][idx]
    used_elsewhere = sorted({e for s in data["slides"] if s["slide_number"] != slide_number for e in s["exhibits"]})
    prompt = (
        "Rewrite exactly ONE slide of a conference talk according to the user instruction. Keep the same role "
        "unless told otherwise (the last slide must stay role='conclusion'). Exhibits must come from ASSETS and must "
        f"NOT be any of {used_elsewhere}. Also produce screen (<= {SCREEN_MAX_WORDS - 5} words of evidence lines) and "
        f"speech ({SPEECH_MIN_WORDS}-{SPEECH_MAX_WORDS} words, ends with the transition).\n"
        f"USER INSTRUCTION: {instruction}\n"
        "Return ONLY valid JSON: one slide object with keys role,title,core_takeaway,bullets,formulas_or_details,"
        "exhibits,limitations_or_notes,transition,screen,speech.\n\n"
        f"ASSETS: {json.dumps(_asset_brief(ctx), ensure_ascii=False)}\n"
        f"PREVIOUS SLIDE: {json.dumps(data['slides'][idx - 1] if idx else None, ensure_ascii=False)}\n"
        f"CURRENT SLIDE: {json.dumps(target, ensure_ascii=False)}\n"
        f"NEXT SLIDE: {json.dumps(data['slides'][idx + 1] if idx + 1 < len(data['slides']) else None, ensure_ascii=False)}"
    )
    raw = call_codex_json(prompt, log=log, stage="slide_edit", timeout=240)
    if isinstance(raw, dict) and "slides" in raw:
        raw = raw["slides"][0] if raw["slides"] else None
    new = normalize_slides([raw] if isinstance(raw, dict) else [], valid - set(used_elsewhere))
    if not new:
        raise RuntimeError("slide edit returned no slide")
    s = new[0]
    s["slide_number"] = slide_number
    if slide_number == len(data["slides"]):
        s["role"] = "conclusion"
    s["screen"] = _enforce_screen_budget(s["screen"] or [s["core_takeaway"], *s["bullets"][:2]])
    s["speech"] = _trim_words(s["speech"] or _fallback_speech(s), SPEECH_MAX_WORDS + 10)
    data["slides"][idx] = s
    return OutlineV3.model_validate(data), {"slide_number": slide_number, "instruction": instruction}
