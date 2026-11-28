"""Five specialized LLM/VLM brain helpers with strict grounding and fallback gates.

Each brain delegates reasoning to ``LLMClient`` under a dedicated role name:
1. ``narrative``: Synthesize grounded discourse IR with numeric/citation verification.
2. ``design``: Plan modality layout directives from user preferences and RSI priors.
3. ``vision_repair``: Inspect Playwright screenshots + spatial violations to propose AtomicEdits.
4. ``quiz_judge``: Generate paper-specific PaperQuiz and grade deliverables closed-book.
5. ``rsi_evolver``: Reflect on modality failures, preferences, and feedback to propose new rules.
"""

from typing import Any, TYPE_CHECKING
import json
import re
from html import unescape
from pathlib import Path
from zephylo.contracts.narrative import Mode, NarrativePlan, UnifiedNarrativeIR
from zephylo.contracts.telemetry import EpisodeTrace, QuizItem, SpatialReport

if TYPE_CHECKING:
    from zephylo.contracts.narrative import SourcePack
    from zephylo.pipeline.llm_client import LLMClient
    from zephylo.spatial.repair_loop import AtomicEdit


def _visible_text(html_or_text: "str") -> "str":
    """Strip style/script blocks and HTML tags to isolate visible deliverable text."""
    without_code = re.sub(
        r"<(?:style|script)\b[^>]*>.*?</(?:style|script)>",
        " ",
        html_or_text,
        flags=re.S | re.I,
    )
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", without_code)).split())


def validate_narrative_grounding(ir: "UnifiedNarrativeIR", pack: "SourcePack") -> "None":
    """Ensure every node cites valid source IDs and introduces no fabricated numbers."""
    if ir.source_pack != pack:
        raise ValueError("source_pack mutation detected")
    by_id = {source.id: " ".join(source.excerpt.split()) for source in pack.sources}
    full_source_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?", " ".join(by_id.values())))
    for node in ir.root.walk():
        if not node.source_ids or any(sid not in by_id for sid in node.source_ids):
            raise ValueError(f"invalid source_id on node {node.id}")
        claimed_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%", node.text))
        if claimed_numbers - full_source_numbers:
            raise ValueError(f"unsupported percentage in node {node.id}")


def enrich_design_priors(
    plan: "NarrativePlan",
    base_priors: "dict[str, Any]",
    client: "LLMClient | None",
    space_policy: "dict[str, Any] | None" = None,
) -> "dict[str, Any]":
    """Ask Brain 2 (design) to enrich visual priors from narrative and user preferences."""
    merged = dict(base_priors or {})
    if client is None or client.offline:
        return merged

    summary_nodes = [
        {"id": node.id, "relation": node.relation, "title": node.title, "words": node.word_cost}
        for node in plan.nodes[:12]
    ]
    prompt = (
        "You are Zephylo's Aesthetic Art Director (Brain 2). "
        "Given the modality, narrative blocks, active RSI policy rules, and user preferences, "
        "return a concise JSON object with keys: "
        "'layout_directives' (list of 2-4 short Chinese/English strings), "
        "'visual_focus' (short string), "
        "'slide_archetype_rotation' (list of 2-4 layout names), and "
        "'voiceover_pacing' (short string). Keep it crisp and actionable.\n"
        + json.dumps(
            {
                "mode": plan.mode.value,
                "used_words": plan.used_words,
                "nodes": summary_nodes,
                "base_priors": merged,
                "space_policy": space_policy or {},
            },
            ensure_ascii=False,
        )
    )
    response = client.complete_json(prompt, lambda: {}, role="design", timeout=60)
    if not isinstance(response, dict):
        return merged
    for key in ("layout_directives", "slide_archetype_rotation"):
        value = response.get(key)
        if isinstance(value, list):
            cleaned = [str(item).strip()[:160] for item in value if str(item).strip()][:5]
            if cleaned:
                merged[key] = cleaned
    for key in ("visual_focus", "voiceover_pacing"):
        value = response.get(key)
        if isinstance(value, str) and value.strip():
            merged[key] = value.strip()[:200]
    return merged


def propose_visual_repairs(
    html_text: "str",
    report: "SpatialReport",
    screenshot_path: "Path | None",
    mode: "Mode",
    client: "LLMClient | None",
) -> "list[AtomicEdit]":
    """Ask Brain 3 (vision_repair VLM) to inspect screenshot + violations for AtomicEdits."""
    from zephylo.spatial.repair_loop import AtomicEdit

    if client is None or client.offline:
        return []

    style_match = re.search(r"<style\b[^>]*>[\s\S]*?</style>", html_text, flags=re.I)
    style_snippet = style_match.group(0)[:4000] if style_match else html_text[:4000]
    prompt = (
        "You are Zephylo's Vision-Spatial Repair Critic (Brain 3). "
        "Inspect the attached rendered screenshot (if present) and the measured Playwright "
        "SpatialReport JSON. Propose at most 3 safe, minimal CSS/HTML replacements as JSON: "
        '{"edits": [{"old": "<exact unique substring>", "new": "<replacement>", '
        '"description": "<short reason>"}]}. '
        "Each 'old' MUST appear verbatim and uniquely inside the provided CSS/HTML snippet. "
        "Do NOT invent scientific claims or delete evidence.\n"
        + json.dumps(
            {
                "mode": mode.value,
                "blockers": report.blockers,
                "violations": [item.model_dump() for item in report.violations[:12]],
                "measurements": report.measurements,
                "style_snippet": style_snippet,
            },
            ensure_ascii=False,
        )
    )
    images = [screenshot_path] if screenshot_path and screenshot_path.is_file() else []
    response = client.complete_json(
        prompt,
        lambda: {"edits": []},
        role="vision_repair",
        images=images,
        timeout=75,
    )
    if not isinstance(response, dict) or not isinstance(response.get("edits"), list):
        return []
    proposals: list[AtomicEdit] = []
    for raw in response["edits"][:3]:
        if not isinstance(raw, dict):
            continue
        old = str(raw.get("old", ""))
        new = str(raw.get("new", ""))
        description = str(raw.get("description", "Visual spatial polish")).strip()[:160]
        if old and new and old != new and html_text.count(old) == 1:
            proposals.append(AtomicEdit(old=old, new=new, description=description))
    return proposals


def build_llm_paper_quiz(
    ir: "UnifiedNarrativeIR",
    client: "LLMClient | None",
    fallback_items: "list[QuizItem]",
) -> "list[QuizItem]":
    """Ask Brain 4a (quiz_judge) to author 5 grounded paper-specific quiz items."""
    if client is None or client.offline:
        return fallback_items

    source_map = {source.id: source.excerpt[:600] for source in ir.source_pack.sources[:8]}
    valid_ids = set(source_map.keys())
    prompt = (
        "You are Zephylo's Scientific PaperQuiz Author (Brain 4). "
        "Create 5 concise, factual questions covering: Core Thesis, Primary Metric/Comparator, "
        "Key Mechanism, Ablation/Trade-off, and Failure Boundary. "
        'Return JSON: {"items": [{"category": "...", "question": "...", '
        '"answer": "...", "source_id": "<id from sources or empty if unreported>"}]}. '
        "Answers must be strictly grounded in the provided excerpts.\n"
        + json.dumps({"title": ir.source_pack.title, "sources": source_map}, ensure_ascii=False)
    )
    raw = client.complete_json(
        prompt,
        lambda: {"items": [item.model_dump() for item in fallback_items]},
        role="quiz_judge",
        timeout=60,
    )
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return fallback_items
    parsed: list[QuizItem] = []
    for entry in raw["items"][:5]:
        if not isinstance(entry, dict):
            continue
        category = str(entry.get("category", "")).strip()
        question = str(entry.get("question", "")).strip()
        answer = str(entry.get("answer", "")).strip()
        source_id = str(entry.get("source_id", "")).strip()
        if source_id and source_id not in valid_ids:
            source_id = next(iter(valid_ids), "")
        if category and question and answer:
            parsed.append(
                QuizItem(
                    category=category[:80],
                    question=question[:240],
                    answer=answer[:400],
                    source_id=source_id,
                )
            )
    return parsed if len(parsed) >= 3 else fallback_items


def evaluate_closed_book_quiz(
    artifact_text: "str",
    quiz: "list[QuizItem]",
    client: "LLMClient | None",
    fallback_retention: "float",
) -> "tuple[float, list[str]]":
    """Ask Brain 4b (quiz_judge) to answer PaperQuiz seeing ONLY the rendered deliverable."""
    if client is None or client.offline or not quiz:
        return fallback_retention, []

    deliverable_visible = _visible_text(artifact_text)[:8000]
    blind_prompt = (
        "You are an independent closed-book reader (Brain 4). "
        "Using ONLY the deliverable text below (never external knowledge), answer each question "
        "and judge whether the deliverable retains the reference fact. "
        'Return JSON: {"results": [{"category": "...", "retained": 0.0_to_1.0, '
        '"missing_detail": "<short critique if retained < 0.8 else empty>"}]}.\n'
        + json.dumps(
            {
                "deliverable_text": deliverable_visible,
                "quiz": [
                    {
                        "category": item.category,
                        "question": item.question,
                        "reference_answer": item.answer,
                    }
                    for item in quiz
                ],
            },
            ensure_ascii=False,
        )
    )
    raw = client.complete_json(
        blind_prompt,
        lambda: {"results": []},
        role="quiz_judge",
        timeout=60,
    )
    if not isinstance(raw, dict) or not isinstance(raw.get("results"), list) or not raw["results"]:
        return fallback_retention, []
    scores: list[float] = []
    critiques: list[str] = []
    for entry in raw["results"][: len(quiz)]:
        if not isinstance(entry, dict):
            continue
        try:
            score = max(0.0, min(1.0, float(entry.get("retained", 0.0))))
        except (TypeError, ValueError):
            continue
        scores.append(score)
        missing = str(entry.get("missing_detail", "")).strip()
        if score < 0.8 and missing:
            category = str(entry.get("category", "Evidence")).strip()
            critiques.append(f"{category}: {missing[:180]}")
    if not scores:
        return fallback_retention, []
    return sum(scores) / len(scores), critiques


def reflect_space_evolution(
    *,
    modality: "str",
    config_rules: "tuple[str, ...]",
    traces: "list[EpisodeTrace]",
    spatial_evidence: "list[dict[str, Any]]",
    preferences: "dict[str, Any]",
    feedback: "list[dict[str, Any]]",
    client: "LLMClient | None",
    issue_summary: "list[dict[str, Any]] | None" = None,
    carp_score: "dict[str, Any] | None" = None,
) -> "dict[str, Any]":
    """Ask Brain 5 (RSI v2.0) to evolve structured v2_genes, rules, and prompt patches."""
    from zephylo.library.arcdeck_themes import GENES, discipline_genes, validated_genes

    default_genes: dict[str, Any] = {
        **discipline_genes(preferences.get("discipline", "general")),
        **validated_genes(preferences),
        "dialect": "apple_keynote" if modality == "slide" else "swiss_editorial",
        "avoid_consecutive_same": True,
        "preferred_templates": ["T2_ImageRight", "T3_ImageLeft", "T4_ImageTop"],
        "visual_element_overrides": {
            "method": "process_flow",
            "results": "stats_callout",
            "ablation": "comparison",
        },
        "poster_chart_preference": "table_and_svg",
    }
    fallback = {
        "reflection": "基于本空间历史实测、探针缺陷与个人偏好，稳步优化版式轮换与视觉组件基因。",
        "rules": list(config_rules),
        "prompt_patch": "",
        "word_cap_factor": 1.0,
        "v2_genes": default_genes,
        "brain_provider": "offline",
        "brain_status": "offline_fallback",
    }
    if client is None or client.offline:
        return fallback

    gradients: dict[str, list[str]] = {}
    for trace in traces[-8:]:
        for stage, messages in trace.stage_gradients.items():
            gradients.setdefault(stage, []).extend(messages[:3])
    prompt = (
        "You are Zephylo v2.0's Reflective GEPA-RSI Evolver (Brain 5) for modality "
        f"'{modality}'. Analyze the current rules, 4-probe Issue IDs, CARP+ design metrics, "
        "measured spatial evidence, user preferences, and explicit user feedback. "
        "Return strictly valid JSON with keys:\n"
        "- 'reflection': concise 1-2 sentence Chinese diagnosis;\n"
        "- 'rules': list of 3 to 5 concise actionable Chinese rules;\n"
        "- 'prompt_patch': 1 concise directive injected into future Brain 1/2/3 prompts;\n"
        "- 'word_cap_factor': float between 0.75 and 1.15;\n"
        "- 'v2_genes': {\n"
        "    'dialect': one of ['apple_keynote', 'swiss_editorial', 'bio_science_grid'],\n"
        "    'avoid_consecutive_same': true/false,\n"
        "    'preferred_templates': subset of ['T1_TextOnly','T2_ImageRight','T3_ImageLeft','T4_ImageTop','T5_TwoImages2','T6_2x2_TopImage','T14_2Text'],\n"
        "    'visual_element_overrides': map of archetype ('method'|'problem'|'results'|'ablation'|'limitations') to one of ['process_flow','comparison','stats_callout','split_panel','before_after','callout_cards','timeline','equation_highlight','stacked_list'],\n"
        f"    ArcDeck finite genes: {json.dumps(GENES)},\n"
        "    'poster_chart_preference': one of ['table_and_svg', 'figure_first', 'kpi_focus']\n"
        "  }.\n"
        "Never fabricate performance scores.\n"
        + json.dumps(
            {
                "modality": modality,
                "current_rules": list(config_rules),
                "trace_count": len(traces),
                "recent_blockers": [t.spatial_blockers for t in traces[-6:]],
                "stage_gradients": gradients,
                "issue_summary": (issue_summary or [])[:10],
                "carp_score": carp_score or {},
                "spatial_evidence": [
                    {"title": item.get("title"), "metrics": item.get("metrics")}
                    for item in spatial_evidence[:4]
                ],
                "user_preferences": preferences,
                "user_feedback": feedback[-5:],
            },
            ensure_ascii=False,
        )
    )
    raw = client.complete_json(prompt, lambda: fallback, role="rsi_evolver", timeout=75)
    if not isinstance(raw, dict):
        return fallback
    reflection = str(raw.get("reflection") or fallback["reflection"]).strip()[:320]
    raw_rules = raw.get("rules")
    rules = (
        [str(item).strip()[:120] for item in raw_rules if str(item).strip()][:5]
        if isinstance(raw_rules, list)
        else list(config_rules)
    )
    if len(rules) < 2:
        rules = list(config_rules)
    prompt_patch = str(raw.get("prompt_patch") or "").strip()[:400]
    try:
        factor = max(0.75, min(1.15, float(raw.get("word_cap_factor", 1.0))))
    except (TypeError, ValueError):
        factor = 1.0

    # Strictly validate v2_genes against Pattern Library vocabularies
    from zephylo.library import DIALECTS, SLIDE_TEMPLATES, VISUAL_PRIMITIVE_TYPES

    raw_genes = raw.get("v2_genes") if isinstance(raw.get("v2_genes"), dict) else {}
    genes = dict(default_genes) | validated_genes(raw_genes)
    if raw_genes.get("dialect") in DIALECTS:
        genes["dialect"] = raw_genes["dialect"]
    if isinstance(raw_genes.get("avoid_consecutive_same"), bool):
        genes["avoid_consecutive_same"] = raw_genes["avoid_consecutive_same"]
    if isinstance(raw_genes.get("preferred_templates"), list):
        valid_tpls = [t for t in raw_genes["preferred_templates"] if t in SLIDE_TEMPLATES][:5]
        if valid_tpls:
            genes["preferred_templates"] = valid_tpls
    if isinstance(raw_genes.get("visual_element_overrides"), dict):
        valid_ov = {
            str(k): str(v)
            for k, v in raw_genes["visual_element_overrides"].items()
            if str(v) in VISUAL_PRIMITIVE_TYPES
        }
        if valid_ov:
            genes["visual_element_overrides"] = valid_ov
    if raw_genes.get("poster_chart_preference") in ("table_and_svg", "figure_first", "kpi_focus"):
        genes["poster_chart_preference"] = raw_genes["poster_chart_preference"]

    provider_used = (
        client.provider_for_role("rsi_evolver")
        if hasattr(client, "provider_for_role")
        else client.provider
    )
    return {
        "reflection": reflection,
        "rules": rules,
        "prompt_patch": prompt_patch,
        "word_cap_factor": factor,
        "v2_genes": genes,
        "brain_provider": provider_used,
        "brain_status": client.last_status,
    }


def evaluate_aesthetic_visual(
    rendered_png: "Path | None",
    reference_pngs: "list[Path]",
    mode: "Mode | str",
    client: "LLMClient | None",
) -> "dict[str, Any]":
    """Grade visual aesthetics (5th objective) via side-by-side VLM comparison."""
    mode_name = mode.value if isinstance(mode, Mode) else str(mode)
    fallback = {
        "aesthetic_score": 0.72,
        "subscores": {
            "whitespace": 0.72,
            "hierarchy": 0.72,
            "alignment": 0.75,
            "focus": 0.70,
            "color_restraint": 0.75,
        },
        "critiques": [],
        "status": "offline_fallback",
    }
    if (
        client is None
        or client.offline
        or rendered_png is None
        or not Path(rendered_png).is_file()
    ):
        return fallback

    images = [Path(rendered_png)] + [
        Path(ref) for ref in reference_pngs[:2] if ref and Path(ref).is_file()
    ]
    ref_note = (
        "Image 1 is the candidate render. Remaining image(s) are golden academic "
        "design references for comparison."
        if len(images) > 1
        else "Image 1 is the candidate render."
    )
    prompt = (
        "You are Zephylo's Reference-Guided VLM Aesthetic Judge (5th RSI objective) "
        f"for scientific '{mode_name}' deliverables. {ref_note} "
        "Rate Image 1 strictly and honestly on 5 axes (each 0.0 to 1.0): "
        "'whitespace', 'hierarchy', 'alignment', 'focus', 'color_restraint'. "
        "Return strictly valid JSON: "
        '{"subscores": {"whitespace": 0.0, "hierarchy": 0.0, "alignment": 0.0, '
        '"focus": 0.0, "color_restraint": 0.0}, '
        '"critiques": ["<2-3 concise actionable Chinese aesthetic critiques>"]}.'
    )
    raw = client.complete_json(
        prompt,
        lambda: fallback,
        role="vision_judge",
        images=images,
        timeout=75,
    )
    if client.last_status != "online" or not isinstance(raw, dict):
        return {**fallback, "status": client.last_status}
    raw_sub = raw.get("subscores")
    keys = ("whitespace", "hierarchy", "alignment", "focus", "color_restraint")
    if not isinstance(raw_sub, dict) or any(
        type(raw_sub.get(key)) not in (int, float) or not 0 <= raw_sub[key] <= 1 for key in keys
    ):
        return {**fallback, "status": "invalid_judgment"}
    subscores = {key: float(raw_sub[key]) for key in keys}
    raw_critiques = raw.get("critiques")
    critiques = (
        [str(item).strip()[:180] for item in raw_critiques if str(item).strip()][:4]
        if isinstance(raw_critiques, list)
        else []
    )
    return {
        "aesthetic_score": round(sum(subscores.values()) / len(subscores), 4),
        "subscores": subscores,
        "critiques": critiques,
        "status": client.last_status,
    }
