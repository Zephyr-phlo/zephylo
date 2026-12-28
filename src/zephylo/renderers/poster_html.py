"""Zephylo poster html: Structured binary-tree academic poster with KPI banner and closed-loop geometry repair."""

from dataclasses import asdict, dataclass
from html import escape
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

from playwright.sync_api import sync_playwright

from zephylo.contracts.narrative import Mode
from zephylo.narrative.commitment_builder import COMPARISON, METRIC, source_sentences
from zephylo.renderers.common import card, check_compatibility, document, evidence_footer, heading
from zephylo.renderers.multimodal_core import (
    FigureAsset,
    KPIItem,
    MultimodalBundle,
    TableAsset,
    clean_pdf_text,
    load_multimodal_bundle,
    render_clean_table_html,
    render_zero_baseline_chart_svg,
    strip_markdown_bold,
    truncate_sentence,
)
from zephylo.spatial.engine import SpatialEngine

if TYPE_CHECKING:
    from zephylo.contracts.design import DesignProgram
    from zephylo.contracts.narrative import NarrativePlan

A0_WIDTH_PT: float = (1189.0 / 25.4) * 72.0
POSTER_WIDTH_PX: int = 2000
POSTER_HEIGHT_PX: int = 1415
PT_PER_CSS_PX: float = A0_WIDTH_PT / POSTER_WIDTH_PX
# Chromium prints a CSS pixel at 96 dpi. Fit the same 2000 x 1415 canvas to A0.
A0_PRINT_CSS = """
@page { size: 1189mm 841mm; margin: 0 }
@media print {
  [data-canvas="poster"] { transform-origin: top left; transform: scale(2.246);
    print-color-adjust: exact; -webkit-print-color-adjust: exact; }
}
"""


@dataclass
class PosterTuning:
    """Parameterized CSS geometry knobs adjusted by the closed-loop repair controller."""

    body_px: float = 17.5
    h2_px: float = 22.0
    line_height: float = 1.36
    card_pad_y: float = 12.0
    card_pad_x: float = 16.0
    grid_gap: float = 14.0
    hero_img_h: float = 460.0
    side_img_h: float = 520.0
    qual_img_h: float = 340.0
    bullet_chars: int = 185
    table_rows: int = 5


def _extract_legacy_kpis(plan: "NarrativePlan") -> list[tuple[str, str]]:
    """Extract up to 3 grounded quantitative highlights from a legacy NarrativePlan."""
    kpis: list[tuple[str, str]] = []
    seen_labels: set[str] = set()
    delta_pat = re.compile(
        r"(?:from\s+)?(\d+(?:\.\d+)?)\s*(?:GB|ms|%|×|x)?\s*(?:to|→|-)\s*(\d+(?:\.\d+)?\s*(?:GB|ms|%|×|x|TB/s|GFLOPs))\b",
        re.I,
    )
    single_pat = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:%|×|x|GB|ms|TB/s|GFLOPs))\b")
    for node in plan.nodes:
        if node.title in seen_labels:
            continue
        delta_match = delta_pat.search(node.text)
        if delta_match:
            kpis.append((f"{delta_match.group(1)} → {delta_match.group(2)}", node.title[:40]))
            seen_labels.add(node.title)
        else:
            single_match = single_pat.search(node.text)
            if single_match:
                kpis.append((" ".join(single_match.group(1).split()), node.title[:40]))
                seen_labels.add(node.title)
        if len(kpis) == 3:
            break
    return kpis


def _render_legacy_poster(plan: "NarrativePlan", program: "DesignProgram") -> str:
    """Render legacy 3-column poster when v2.2 narrative bundle is absent."""
    columns: list[list[str]] = [[], [], []]
    loads = [0, 0, 0]
    for node in plan.nodes:
        target = min(range(3), key=lambda i: loads[i])
        columns[target].append(card(node))
        loads[target] += node.word_cost
    for col in columns:
        if not col:
            col.append(
                '<section class="card" data-spatial="block"><h2>Source Provenance</h2><p>'
                + escape(plan.sources[0].locator)
                + '</p><span class="cite">Verified excerpt</span></section>'
            )
    kpis = _extract_legacy_kpis(plan)
    kpi_html = (
        '<section class="kpi-strip" data-spatial="block">'
        + "".join(
            f'<div class="kpi-item"><strong>{escape(val)}</strong><span>{escape(label)}</span></div>'
            for val, label in kpis
        )
        + "</section>"
        if kpis
        else ""
    )
    rows_css = "108px 92px 1fr 40px" if kpis else "114px 1fr 40px"
    css = f""".canvas{{width:2000px;height:1415px;padding:40px 56px 32px;display:grid;grid-template-rows:{rows_css};gap:22px;background:#FFFFFF}}
    header{{display:flex;flex-direction:column;justify-content:center;gap:4px;border-bottom:3px solid var(--accent);padding-bottom:10px}}
    .eyebrow{{font-size:15px;font-weight:700;letter-spacing:0.14em;color:var(--accent)}}
    header h1{{font-size:40px;line-height:1.12;margin:0;color:#0F172A;letter-spacing:-0.02em;overflow-wrap:anywhere}}
    .kpi-strip{{display:grid;grid-template-columns:repeat({max(1, len(kpis))},minmax(0,1fr));gap:22px;align-items:stretch}}
    .kpi-item{{background:#F8FAFC;border-left:4px solid var(--accent);border-radius:6px;padding:12px 20px;display:flex;flex-direction:column;justify-content:center;gap:3px}}
    .kpi-item strong{{font-size:36px;line-height:1.05;color:var(--accent);letter-spacing:-0.02em}}
    .kpi-item span{{font-size:16px;color:#475569;font-weight:600}}
    main{{display:grid;grid-template-columns:1.12fr 1fr 1fr;gap:32px;min-height:0;align-items:stretch}}
    .column{{display:flex;flex-direction:column;gap:18px;min-width:0}}
    .column .card{{flex:1;background:#FFFFFF;border:0;border-top:2px solid #CBD5E1;padding:14px 0 4px;display:flex;flex-direction:column;gap:8px;min-height:0}}
    .card h2{{font-size:25px;line-height:1.2;color:#0F172A;margin:0;letter-spacing:-0.01em}}
    .card p{{font-size:20px;line-height:1.44;margin:0;color:#334155}}
    footer{{border-top:1px solid #E2E8F0;padding-top:8px;align-self:stretch;font-size:15px;color:#475569}}
    .cite{{font-size:15px;color:#475569;margin-top:4px}}"""
    body = (
        '<div class="canvas" data-canvas="poster">'
        + heading(plan)
        + kpi_html
        + "<main>"
        + "".join(
            f'<div class="column" data-column="{idx}">{"".join(col)}</div>'
            for idx, col in enumerate(columns)
        )
        + "</main>"
        + evidence_footer(plan)
        + "</div>"
    )
    return document(plan.title, program, css, body)


def _fig_number_key(fig: FigureAsset) -> str:
    """Extract canonical 'Figure N' prefix to prevent duplicate sub-crop selection."""
    m = re.match(r"(?i)^fig(?:ure|\.)?\s*(\d+)", fig.caption)
    return f"fig_{m.group(1)}" if m else fig.id


def _select_poster_exhibits(
    bundle: MultimodalBundle,
    accent: str = "#4338CA",
) -> tuple[FigureAsset | None, FigureAsset | None, FigureAsset | None, FigureAsset | None, TableAsset | None, TableAsset | None]:
    """Assign hero figure, concept figure, experiment figure, optional 4th showcase figure, and tables without duplication."""
    used_figs: set[str] = set()
    used_fig_nums: set[str] = set()

    def mark(fig: FigureAsset | None) -> None:
        if fig is not None:
            used_figs.add(fig.id)
            used_fig_nums.add(_fig_number_key(fig))

    method_figs = sorted(
        [f for f in bundle.figures if f.role == "method"],
        key=lambda f: (
            1 if re.search(r"overview|architecture|framework|pipeline|condition|model", f.caption, re.I) else 0,
            1 if f.match_score > 0 else 0,
            -abs(f.aspect_ratio - 1.8),
        ),
        reverse=True,
    )
    hero_fig = method_figs[0] if method_figs else (bundle.figures[0] if bundle.figures else None)
    mark(hero_fig)

    exp_candidates = [
        f
        for f in bundle.figures
        if f.id not in used_figs and _fig_number_key(f) not in used_fig_nums and f.role in ("experiments", "ablation")
    ]
    if not exp_candidates:
        exp_candidates = [f for f in bundle.figures if f.id not in used_figs and _fig_number_key(f) not in used_fig_nums]
    exp_fig = (
        sorted(exp_candidates, key=lambda f: (f.match_score, 1 if 0.8 <= f.aspect_ratio <= 3.6 else 0), reverse=True)[0]
        if exp_candidates
        else None
    )
    mark(exp_fig)

    intro_candidates = [
        f
        for f in bundle.figures
        if f.id not in used_figs and _fig_number_key(f) not in used_fig_nums and 0.65 <= f.aspect_ratio <= 3.8
    ]
    concept_fig = (
        sorted(intro_candidates, key=lambda f: (f.match_score, 1 if len(f.caption) < 340 else 0), reverse=True)[0]
        if intro_candidates
        else None
    )
    mark(concept_fig)

    qual_candidates = [
        f
        for f in bundle.figures
        if f.id not in used_figs and _fig_number_key(f) not in used_fig_nums and 0.75 <= f.aspect_ratio <= 4.0
    ]
    qual_fig = (
        sorted(
            qual_candidates,
            key=lambda f: (
                1 if re.search(r"sample|synthes|qualitative|comparison|visual|inpaint|attention|head", f.caption, re.I) else 0,
                -abs(f.aspect_ratio - 1.9),
            ),
            reverse=True,
        )[0]
        if qual_candidates
        else None
    )
    mark(qual_fig)

    main_tbl: TableAsset | None = None
    sec_tbl: TableAsset | None = None
    if bundle.tables:
        scored_tbls = sorted(
            bundle.tables,
            key=lambda t: (
                1 if bool(render_zero_baseline_chart_svg(t, accent=accent)) else 0,
                1 if re.search(r"compar|state.of.the.art|bleu|fid|imagenet|accuracy|speed", t.caption, re.I) else 0,
                t.match_score,
            ),
            reverse=True,
        )
        main_tbl = scored_tbls[0]
        if len(scored_tbls) > 1:
            rest_tbls = scored_tbls[1:]
            sec_tbl = sorted(
                rest_tbls,
                key=lambda t: (1 if len(t.headers) <= 6 and len(t.rows) <= 8 else 0, t.match_score),
                reverse=True,
            )[0]
    return hero_fig, concept_fig, exp_fig, qual_fig, main_tbl, sec_tbl


def _prettify_math_ascii(text: str) -> str:
    """Upgrade raw ASCII formula shorthand into crisp Unicode math typography for A0 print."""
    s = text
    s = s.replace("L_LDM", "ℒ_LDM").replace("x_recon", "x̂")
    s = s.replace("epsilon_theta", "ε_θ").replace("epsilon", "ε")
    s = s.replace("z_t,t", "zₜ, t").replace("||_2^2", "‖₂²").replace("||", "‖")
    s = s.replace("E[", "𝔼[").replace(" - ", " − ").replace("->", "→")
    return s


def _render_bullet_list(items: list[str], max_items: int, max_chars: int) -> str:
    """Render concise bold-lead bullets for poster zones."""
    lis: list[str] = []
    for raw in items[:max_items]:
        lead, body = strip_markdown_bold(raw)
        clipped = _prettify_math_ascii(truncate_sentence(body, max_chars))
        if lead and lead.casefold() != "evidence":
            lis.append(f"<li><strong>{escape(lead)}:</strong> {escape(clipped)}</li>")
        else:
            lis.append(f"<li>{escape(clipped)}</li>")
    return f'<ul class="zone-bullets">{"".join(lis)}</ul>' if lis else ""


def _render_process(bundle: MultimodalBundle, limit: int) -> str:
    """Wrap fallback diagram labels to the available width, including CJK text."""
    stages = [
        ("Research question", bundle.problem_statement),
        ("Approach", bundle.method_summary),
        ("Contribution", bundle.one_line_gist),
    ]
    steps = []
    seen = set()
    for label, text in stages:
        key = _text_fingerprint(text)
        if key and key not in seen:
            seen.add(key)
            description = escape(truncate_sentence(text, limit))
            steps.append(f'<div><strong>{label}</strong><p>{description}</p></div>')
    if not steps:
        return ""
    return '<div class="method-flow" aria-label="Method workflow diagram">' + "".join(steps) + "</div>"


def _text_fingerprint(text: str) -> str:
    """Create a normalized key to prevent repeating identical claims across poster zones."""
    _, plain = strip_markdown_bold(text)
    # Keep decimal points, signs and non-Latin characters in numerical claims.
    return " ".join(plain.casefold().split()).rstrip(".。")


def _poster_takeaways(bundle: MultimodalBundle) -> list[str]:
    """Keep background-only statistics out of the poster's conclusions."""
    candidates = bundle.takeaways + bundle.contributions
    if not bundle.source_dir or not candidates:
        return candidates
    try:
        sections = json.loads((bundle.source_dir / "narrative/sections.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return candidates
    if not isinstance(sections, list):
        return candidates
    background, findings = [], []
    abstract = ""
    for section in sections:
        if not isinstance(section, dict) or not isinstance(section.get("text"), str):
            continue
        kind = section.get("kind")
        if kind in ("intro", "background", "related_work"):
            background.append(_text_fingerprint(section["text"]))
        elif kind in ("abstract", "experiments", "results", "conclusion", "discussion"):
            findings.append(_text_fingerprint(section["text"]))
            if kind == "abstract":
                abstract = section["text"]
    if not background or not findings:
        return candidates

    selected = []
    for claim in candidates:
        key = _text_fingerprint(claim)
        if (len(key) >= 20 and re.search(r"\d", key)
                and any(key in text for text in background)
                and not any(key in text for text in findings)):
            continue
        selected.append(claim)
    # When a statistic was removed, prefer a complete, uncited comparison from
    # the abstract. Do not reconstruct missing numbers or splice sentences.
    if len(selected) < len(candidates) and abstract:
        for sentence in source_sentences(abstract):
            if (len(sentence) <= 165 and sentence.endswith(".")
                    and METRIC.search(sentence) and COMPARISON.search(sentence)
                    and not re.search(r"\[|et al\.|prior work|previous studies", sentence, re.I)):
                selected.insert(0, clean_pdf_text(sentence))
                break
    return selected


def _poster_caption(fig: FigureAsset, limit: int) -> str:
    """Separate figure numbers before shortening so 'Fig.' isn't treated as a sentence."""
    full = clean_pdf_text(fig.caption)
    match = re.match(r"^(?:Fig(?:ure)?\.?)\s*(\d+[a-z]?)\b[.\s:–-]*", full, re.I)
    if match:
        label = f"Fig. {match[1]}"
        description = truncate_sentence(full[match.end():], limit - len(label) - 2)
        body = f"{label}. {description}" if description else label
    else:
        body = truncate_sentence(fig.short_caption or full, limit)
    page = fig.source_id.replace("page_", "p. ").strip()
    return f"{body} ({page})" if page else body


def _render_kpi_cards(kpis: list[KPIItem]) -> str:
    """Only display reported metrics, including legitimate zero values."""
    items = [item for item in kpis if item.value.strip() and item.label.strip()][:3]
    if not items:
        return ""
    cards: list[str] = []
    for item in items:
        src_badge = f" · {escape(item.source_id)}" if item.source_id else ""
        cards.append(
            '<div class="kpi-card">'
            f'<div class="kpi-val">{escape(item.value)}</div>'
            f'<div class="kpi-lbl">{escape(truncate_sentence(item.label, 34))}{src_badge}</div>'
            f'<div class="kpi-ctx">{escape(truncate_sentence(item.context, 44))}</div>'
            "</div>"
        )
    return f'<div class="kpi-grid" style="--metric-count:{len(cards)}">{"".join(cards)}</div>'


def render_v22_poster(
    bundle: MultimodalBundle,
    program: "DesignProgram",
    *,
    html_dir: Path | None = None,
    tuning: PosterTuning | None = None,
    style_spec: Any = None,
) -> str:
    """Render structured A0-proportioned academic poster from MultimodalBundle + top-venue PosterStyleSpec."""
    cfg = tuning or PosterTuning()
    if getattr(style_spec, "layout_mode", "") == "results_focus":
        from zephylo.renderers.results_poster import render_results_poster

        return render_results_poster(bundle, program, html_dir, cfg, style_spec)
    accent = getattr(style_spec, "accent", None) or program.palette.accent
    banner_bg = getattr(style_spec, "banner_bg", "#0F172A")
    canvas_bg = getattr(style_spec, "canvas_bg", "#EEF2F7")
    surface_alt = getattr(style_spec, "surface_alt_bg", "#F8FAFC")
    border_tint = getattr(style_spec, "border_tint", "#CBD5E1")
    header_style = getattr(style_spec, "header_style", "immersive_band")
    layout_mode = getattr(style_spec, "layout_mode", "neurips_editorial")
    exemplar_label = (
        f"{style_spec.conference} {style_spec.year} ({style_spec.exemplar_id})"
        if style_spec and getattr(style_spec, "exemplar_id", "")
        else bundle.domain_tag
    )

    hero_fig, concept_fig, exp_fig, qual_fig, main_tbl, sec_tbl = _select_poster_exhibits(bundle, accent=accent)
    text_only = not bundle.figures and not bundle.tables
    used_claims: set[str] = set()

    def claim_once(text: str) -> bool:
        fp = _text_fingerprint(text)
        if not fp or fp in used_claims:
            return False
        used_claims.add(fp)
        return True

    if style_spec and getattr(style_spec, "col_weights", ""):
        col_weights = style_spec.col_weights
    else:
        col_weights = "0.90fr 1.28fr 1.00fr" if (hero_fig and hero_fig.aspect_ratio >= 1.15) else "0.92fr 1.22fr 1.02fr"

    # PDF header extraction can mistake journal history for author names.
    names = [name for name in bundle.authors
             if not re.match(r"^(received|revised|accepted|available online)\b", name.strip(), re.I)]
    authors_txt = ", ".join(names[:7]) + (" et al." if len(names) > 7 else "")
    aff_txt = " · ".join(bundle.affiliations[:2])
    meta_parts = [p for p in (authors_txt, aff_txt) if p]
    author_line = " — ".join(meta_parts) if meta_parts else ""
    repo_clean = re.sub(r"^https?://", "", bundle.code_url) if bundle.code_url else ""
    repo_pill = f'<span class="meta-pill code-pill">{escape(repo_clean)}</span>' if repo_clean else ""

    gist_line = truncate_sentence(bundle.one_line_gist, 185)
    claim_once(gist_line)
    title_px = 35 if len(bundle.title) <= 64 else (31 if len(bundle.title) <= 95 else 27)
    authors_html = f'<p class="banner-authors">{escape(author_line)}</p>' if author_line else ""
    metrics_html = _render_kpi_cards(bundle.kpis)
    domain_pill = f'<span class="meta-pill">{escape(bundle.domain_tag)}</span>' if style_spec else ""
    pills = f'<div class="banner-pills">{domain_pill}{repo_pill}</div>' if domain_pill or repo_pill else ""
    header_html = (
        '<header class="poster-banner" data-spatial="block">'
        '<div class="banner-left">'
        f"{pills}"
        f"<h1>{escape(bundle.title)}</h1>"
        f"{authors_html}"
        f'<p class="banner-gist">{escape(gist_line)}</p>'
        "</div>"
        + metrics_html
        + "</header>"
    )

    # === Column 0: Background & Research Significance + Formulation Exhibit ===
    thesis_text = truncate_sentence(bundle.core_thesis, cfg.bullet_chars + 35)
    if not claim_once(thesis_text):
        thesis_text = next((truncate_sentence(c, cfg.bullet_chars + 35)
                            for c in bundle.contributions if claim_once(c)), "")

    intro_beats = [b for b in bundle.beats if b.role in ("abstract", "overview", "intro", "problem")]
    prob_bullets: list[str] = []
    if bundle.problem_statement and claim_once(bundle.problem_statement):
        prob_bullets.append(f"**Significance:** {bundle.problem_statement}")
    for b in intro_beats[:2]:
        for bul in b.bullets[:2]:
            if len(prob_bullets) < 3 and claim_once(bul):
                prob_bullets.append(bul)
    for contrib in bundle.contributions:
        if len(prob_bullets) < 3 and claim_once(contrib):
            prob_bullets.append(f"**Contribution:** {contrib}")

    thesis_callout = (
        '<div class="thesis-box">'
        '<span class="thesis-label">CORE THESIS</span>'
        f"<p>{escape(thesis_text)}</p>"
        "</div>"
    ) if thesis_text else ""
    zone_0a = (
        '<section class="poster-zone" style="flex:0 0 auto" data-spatial="block">'
        '<div class="zone-head"><h2>Background &amp; Research Significance</h2></div>'
        + thesis_callout
        + _render_bullet_list(prob_bullets, 3, cfg.bullet_chars)
        + "</section>"
    ) if thesis_callout or prob_bullets else ""

    # Optional 5th figure for left Formulation column to eliminate remaining vertical void
    used_4 = {f.id for f in (hero_fig, concept_fig, exp_fig, qual_fig) if f is not None}
    used_4_nums = {_fig_number_key(f) for f in (hero_fig, concept_fig, exp_fig, qual_fig) if f is not None}
    extra_left_fig = next(
        (
            f for f in bundle.figures
            if f.id not in used_4 and _fig_number_key(f) not in used_4_nums and 0.9 <= f.aspect_ratio <= 3.8
        ),
        None,
    )

    if concept_fig is not None:
        c_href = bundle.asset_href(concept_fig, html_dir)
        fig_cls = "poster-fig compact-fig" if extra_left_fig is not None else "poster-fig"
        concept_visual = (
            f'<figure class="{fig_cls}">'
            f'<img class="side-img" src="{escape(c_href, quote=True)}" alt="{escape(concept_fig.short_caption, quote=True)}">'
            f"<figcaption>{escape(_poster_caption(concept_fig, 114))}</figcaption></figure>"
        )
        if extra_left_fig is not None:
            el_href = bundle.asset_href(extra_left_fig, html_dir)
            concept_visual += (
                '<figure class="poster-fig compact-fig">'
                f'<img class="side-img" src="{escape(el_href, quote=True)}" alt="{escape(extra_left_fig.short_caption, quote=True)}">'
                f"<figcaption>{escape(_poster_caption(extra_left_fig, 110))}</figcaption></figure>"
            )
    elif sec_tbl is not None:
        concept_visual = render_clean_table_html(sec_tbl, max_rows=5, max_cols=4)
    elif hero_fig is not None:
        concept_visual = _render_process(bundle, cfg.bullet_chars)
    else:
        concept_visual = ""

    method_beats = [b for b in bundle.beats if b.role == "method"]
    form_beats = intro_beats[1:] + method_beats
    form_bullets: list[str] = []
    for fb in form_beats:
        for bul in fb.bullets:
            if len(form_bullets) < 3 and claim_once(bul):
                form_bullets.append(bul)
    mech_candidates = [b.takeaway for b in method_beats if b.takeaway] + [bundle.method_summary]
    mech_note = next((m for m in mech_candidates if claim_once(m)), "")
    zone_0b = (
        '<section class="poster-zone visual-zone" style="flex:1 1 0" data-spatial="block">'
        '<div class="zone-head"><h2>Formulation &amp; Key Mechanism</h2></div>'
        + concept_visual
        + (_render_bullet_list(form_bullets, 3, cfg.bullet_chars) if form_bullets else "")
        + (f'<p class="zone-summary">{escape(truncate_sentence(mech_note, cfg.bullet_chars + 25))}</p>' if mech_note else "")
        + "</section>"
    ) if concept_visual or form_bullets or mech_note else ""

    # === Column 1: Core Method Architecture (Hero) + Quantitative Benchmark & Zero-Baseline Chart ===
    method_bullets: list[str] = []
    for mb in method_beats[:3]:
        for bul in mb.bullets[:2]:
            if len(method_bullets) < 3 and claim_once(bul):
                method_bullets.append(bul)
    for contrib in bundle.contributions:
        if len(method_bullets) < 3 and claim_once(contrib):
            method_bullets.append(f"**Design:** {contrib}")

    arch_lead_pool = [b.takeaway for b in method_beats[1:] if b.takeaway] + [bundle.method_summary] + bundle.contributions
    arch_lead = next((c for c in arch_lead_pool if claim_once(c)), method_beats[0].title if method_beats else bundle.method_summary)

    if hero_fig is not None:
        h_href = bundle.asset_href(hero_fig, html_dir)
        if hero_fig.aspect_ratio < 0.95:
            # Tall architecture figure (e.g., Transformer Fig. 1): side-by-side internal binary split with deduplicated mechanism lead
            hero_inner = (
                '<div class="hero-split-side">'
                '<figure class="poster-fig tall-fig">'
                f'<img class="hero-tall-img" src="{escape(h_href, quote=True)}" alt="{escape(hero_fig.short_caption, quote=True)}">'
                f"<figcaption>{escape(_poster_caption(hero_fig, 96))}</figcaption></figure>"
                '<div class="hero-side-copy">'
                f'<p class="zone-lead">{escape(truncate_sentence(arch_lead, cfg.bullet_chars + 20))}</p>'
                + _render_bullet_list(method_bullets, 3, cfg.bullet_chars)
                + "</div></div>"
            )
        else:
            hero_inner = (
                '<figure class="poster-fig">'
                f'<img class="hero-img" src="{escape(h_href, quote=True)}" alt="{escape(hero_fig.short_caption, quote=True)}">'
                f"<figcaption>{escape(_poster_caption(hero_fig, 120))}</figcaption></figure>"
                + _render_bullet_list(method_bullets, 2, cfg.bullet_chars)
            )
    else:
        hero_inner = _render_process(bundle, cfg.bullet_chars) + _render_bullet_list(method_bullets, 3, cfg.bullet_chars)

    zone_1a = (
        '<section class="poster-zone hero-zone" style="flex:1.08 1 0" data-spatial="block">'
        '<div class="zone-head"><h2>Core Architecture &amp; Method Overview</h2></div>'
        + hero_inner
        + "</section>"
    ) if hero_inner else ""

    data_parts: list[str] = []
    if main_tbl is not None:
        chart_svg = render_zero_baseline_chart_svg(main_tbl, accent=accent)
        # In CVPR visual-stage mode when we have a 4th qualitative showcase figure, pair the clean table with the real paper showcase figure!
        if qual_fig is not None and layout_mode == "cvpr_visual_stage":
            tbl_html = render_clean_table_html(main_tbl, max_rows=min(cfg.table_rows, 5), max_cols=6)
            q_href = bundle.asset_href(qual_fig, html_dir)
            data_parts.append(tbl_html)
            data_parts.append(
                '<figure class="poster-fig qual-fig">'
                f'<img class="qual-img" src="{escape(q_href, quote=True)}" alt="{escape(qual_fig.short_caption, quote=True)}">'
                f"<figcaption>{escape(_poster_caption(qual_fig, 112))}</figcaption></figure>"
            )
        else:
            tbl_rows_budget = min(cfg.table_rows, 4 if chart_svg else 5)
            tbl_html = render_clean_table_html(main_tbl, max_rows=tbl_rows_budget, max_cols=6)
            data_parts.append(tbl_html)
            if chart_svg:
                data_parts.append(chart_svg)
            elif qual_fig is not None:
                q_href = bundle.asset_href(qual_fig, html_dir)
                data_parts.append(
                    '<figure class="poster-fig qual-fig">'
                    f'<img class="qual-img" src="{escape(q_href, quote=True)}" alt="{escape(qual_fig.short_caption, quote=True)}">'
                    f"<figcaption>{escape(_poster_caption(qual_fig, 112))}</figcaption></figure>"
                )
    elif exp_fig is not None:
        e_href = bundle.asset_href(exp_fig, html_dir)
        data_parts.append(
            '<figure class="poster-fig">'
            f'<img class="side-img" src="{escape(e_href, quote=True)}" alt="{escape(exp_fig.short_caption, quote=True)}">'
            f"<figcaption>{escape(_poster_caption(exp_fig, 112))}</figcaption></figure>"
        )
    exp_beats = [b for b in bundle.beats if b.role in ("experiments", "results")]
    if not data_parts:
        # Preserve the actual result sentence and its conditions when no exhibit is available.
        findings = [b.takeaway for b in exp_beats] + [s for b in exp_beats for s in b.bullets]
        findings.sort(key=lambda s: not any(ch.isdigit() for ch in s))
        for finding in findings:
            lead, plain = strip_markdown_bold(finding)
            # The offline planner uses this placeholder when it has no takeaway.
            if plain.rstrip(".") == "The experiments test the proposed approach":
                continue
            ref = re.match(r"^(?:Fig(?:ure)?\.?|Table)\s*\d+[a-z]?\b", plain, re.I)
            if ref and re.fullmatch(
                r"\s*(?:(?:shows|illustrates|summarizes|presents)\s+the\s+[^\d]*)?[.:]?",
                plain[ref.end():], re.I,
            ):
                continue
            if claim_once(finding):
                prefix = f"<strong>{escape(lead)}:</strong> " if lead else ""
                data_parts.append(f'<p class="zone-summary">{prefix}{escape(plain)}</p>')
            if len(data_parts) == 3:
                break
    elif len(data_parts) == 1:
        exp_note = ""
        for beat in exp_beats:
            # Do not put commentary about a different exhibit below this one.
            refs = re.findall(r"\b(?:fig(?:ure)?\.?)\s*(\d+)\b", beat.takeaway, re.I)
            if refs and (main_tbl or not exp_fig or any(f"fig_{n}" != _fig_number_key(exp_fig) for n in refs)):
                continue
            if claim_once(beat.takeaway):
                exp_note = beat.takeaway
                break
        if exp_note:
            data_parts.append(f'<p class="zone-summary">{escape(truncate_sentence(exp_note, cfg.bullet_chars + 20))}</p>')

    zone_1b = (
        '<section class="poster-zone data-zone" style="flex:1 1 0" data-spatial="block">'
        '<div class="zone-head"><h2>Experimental Results</h2></div>'
        + "".join(data_parts)
        + "</section>"
    ) if data_parts else ""

    # === Column 2: Ablations / Scaling Plot + Scope Boundaries + Take-Home Messages ===
    col2_visual = ""
    # Without a table the experiment figure is already in the middle column.
    supporting_fig = exp_fig if main_tbl is not None else qual_fig
    if supporting_fig is not None:
        e_href = bundle.asset_href(supporting_fig, html_dir)
        col2_visual = (
            '<figure class="poster-fig">'
            f'<img class="side-img" src="{escape(e_href, quote=True)}" alt="{escape(supporting_fig.short_caption, quote=True)}">'
            f"<figcaption>{escape(_poster_caption(supporting_fig, 112))}</figcaption></figure>"
        )

    ablation_bullets: list[str] = []
    abl_beats = [b for b in bundle.beats if b.role == "ablation"]
    if main_tbl or exp_fig:
        abl_beats.extend(exp_beats[1:3] + exp_beats[:1])
    for eb in abl_beats:
        for bul in eb.bullets:
            if len(ablation_bullets) < 2 and claim_once(bul):
                ablation_bullets.append(bul)
    for lim in bundle.limitations:
        if len(ablation_bullets) < 4 and claim_once(lim):
            ablation_bullets.append(f"**Boundary:** {lim}")

    sec_tbl_html = ""
    if concept_fig is not None and sec_tbl is not None and sec_tbl.id != (main_tbl.id if main_tbl else ""):
        sec_tbl_html = render_clean_table_html(sec_tbl, max_rows=4, max_cols=4)

    # Compact figure class when paired with a secondary table so wide figures never get padded white voids
    if sec_tbl_html and col2_visual:
        col2_visual = col2_visual.replace('class="poster-fig"', 'class="poster-fig compact-fig"', 1)

    zone_2a = (
        '<section class="poster-zone visual-zone" style="flex:1 1 0" data-spatial="block">'
        '<div class="zone-head"><h2>Discussion</h2></div>'
        + col2_visual
        + sec_tbl_html
        + _render_bullet_list(ablation_bullets, 4, cfg.bullet_chars)
        + "</section>"
    ) if col2_visual or sec_tbl_html or ablation_bullets else ""

    takehome_pool = _poster_takeaways(bundle)
    takehomes: list[str] = []
    for cand_th in takehome_pool:
        if len(takehomes) < 3 and claim_once(cand_th):
            takehomes.append(cand_th)
    th_items: list[str] = []
    for idx, th in enumerate(takehomes[:3], start=1):
        th_items.append(
            '<div class="th-item">'
            f'<span class="th-idx">{idx}</span>'
            f"<p>{escape(truncate_sentence(th, cfg.bullet_chars + 20))}</p>"
            "</div>"
        )
    zone_2b = (
        '<section class="poster-zone takehome-zone" style="flex:0 0 auto" data-spatial="block">'
        '<div class="zone-head"><h2>Take-Home Messages</h2></div>'
        f'<div class="takehome-list">{"".join(th_items)}</div>'
        "</section>"
    ) if th_items else ""

    prov_pages = " · ".join(sid.replace("page_", "p. ") for sid in bundle.source_ids[:8])
    footer_html = (
        '<footer class="poster-footer" data-spatial="block">'
        + (f'<span>Grounded Evidence: {escape(prov_pages)}</span>' if prov_pages else "")
        + (f'<span>Zephylo v3 · Visual Grammar: {escape(exemplar_label)}</span>' if style_spec else "")
        + "</footer>"
    )

    is_ribbon = header_style == "solid_ribbon"
    zone_head_css = (
        """
        background-color: var(--accent);
        color: #FFFFFF;
        padding: 7px 12px;
        border-radius: 6px;
        border-bottom: 0;
        """
        if is_ribbon
        else """
        border-bottom: 2px solid var(--border-tint);
        padding-bottom: 6px;
        """
    )
    zone_h2_color = "#FFFFFF" if is_ribbon else "#0F172A"
    zone_tag_css = "background-color: #0F172A; color: #FFFFFF;" if is_ribbon else "background-color: var(--accent); color: #FFFFFF;"
    zone_card_border = (
        "border: 1px solid var(--border-tint); border-top: 0;"
        if is_ribbon
        else "border: 1px solid var(--border-tint); border-top: 4px solid var(--accent);"
    )

    columns = [zone_0a + zone_0b, zone_1a + zone_1b, zone_2a + zone_2b]
    if text_only or not columns[2]:
        columns = [zone_0a + zone_0b, zone_1a, zone_1b + zone_2a + zone_2b]
    if text_only:
        col_weights = "1fr 1fr 1.08fr"
    if not columns[2] and zone_0a and zone_0b:
        columns = [zone_0a, zone_0b, zone_1a + zone_1b]
    columns = [column for column in columns if column]
    if len(columns) < 3:
        col_weights = f"repeat({max(1, len(columns))}, minmax(0, 1fr))"
    columns_html = "".join(
        f'<div class="column" data-column="{i}">{column}</div>'
        for i, column in enumerate(columns)
    )
    css = f"""
    :root {{
      --p-body: {cfg.body_px * (1.43 if text_only else 1):.2f}px;
      --p-h2: {cfg.h2_px:.2f}px;
      --p-lh: {cfg.line_height:.3f};
      --p-pady: {cfg.card_pad_y:.1f}px;
      --p-padx: {cfg.card_pad_x:.1f}px;
      --p-gap: {cfg.grid_gap:.1f}px;
      --p-hero-h: {cfg.hero_img_h:.1f}px;
      --p-side-h: {cfg.side_img_h:.1f}px;
      --p-qual-h: {cfg.qual_img_h:.1f}px;
      --banner-bg: {banner_bg};
      --canvas-bg: {canvas_bg};
      --surface-alt: {surface_alt};
      --border-tint: {border_tint};
    }}
    .canvas {{
      width: 2000px;
      height: 1415px;
      padding: 22px 30px 18px;
      display: grid;
      grid-template-rows: auto 1fr auto;
      gap: 16px;
      background-color: var(--canvas-bg);
      color: #0F172A;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    }}
    header.poster-banner {{
      background-color: var(--banner-bg);
      background-image: linear-gradient(125deg, var(--banner-bg) 0%, #0F172A 135%);
      border-bottom: 4px solid var(--accent);
      border-radius: 12px;
      padding: 16px 24px;
      display: grid;
      grid-template-columns: {"1.30fr 1fr" if metrics_html else "1fr"};
      gap: 22px;
      align-items: center;
      color: #F8FAFC;
    }}
    .banner-left {{ display: flex; flex-direction: column; gap: 5px; min-width: 0; }}
    .banner-pills {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    .meta-pill {{
      background-color: #0F172A;
      border: 1px solid #475569;
      color: #FFFFFF;
      font-size: 14px;
      font-weight: 700;
      padding: 2px 10px;
      border-radius: 999px;
      letter-spacing: 0.04em;
    }}
    .code-pill {{ color: #BAE6FD; border-color: #38BDF8; }}
    header.poster-banner h1 {{
      font-size: {title_px if metrics_html else title_px + 8}px;
      line-height: 1.12;
      letter-spacing: -0.02em;
      color: #FFFFFF;
      margin: 0;
      overflow-wrap: anywhere;
    }}
    .banner-authors {{
      font-size: {15 if metrics_html else 18}px;
      line-height: 1.28;
      color: #E2E8F0;
      font-weight: 600;
      margin: 0;
    }}
    .banner-gist {{
      font-size: {15.5 if metrics_html else 19}px;
      line-height: 1.32;
      color: #FFFFFF;
      border-left: 3px solid #FDE68A;
      padding-left: 10px;
      margin: 2px 0 0;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(var(--metric-count), minmax(0, 1fr));
      gap: 12px;
      align-items: stretch;
    }}
    .kpi-card {{
      background-color: #FFFFFF;
      border: 1px solid var(--border-tint);
      border-top: 3px solid #FDE68A;
      border-radius: 10px;
      padding: 10px 13px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 2px;
      min-width: 0;
    }}
    .kpi-val {{
      overflow-wrap: anywhere;
      font-size: 28px;
      font-weight: 800;
      line-height: 1.08;
      color: var(--accent);
      letter-spacing: -0.02em;
    }}
    .kpi-lbl {{
      font-size: 14px;
      font-weight: 700;
      line-height: 1.22;
      color: #0F172A;
    }}
    .kpi-ctx {{
      font-size: 13.5px;
      line-height: 1.24;
      color: #475569;
    }}
    main {{
      counter-reset: section;
      display: grid;
      grid-template-columns: {col_weights};
      gap: var(--p-gap);
      min-height: 0;
      align-items: stretch;
    }}
    .column {{
      display: flex;
      flex-direction: column;
      gap: var(--p-gap);
      min-width: 0;
      min-height: 0;
    }}
    .column > .poster-zone:only-child {{ flex: 1 1 auto !important; }}
    .method-flow {{
      display: flex;
      flex-direction: column;
      flex: 1 1 auto;
      justify-content: center;
      gap: 26px;
      font-size: var(--p-body);
      overflow-wrap: anywhere;
    }}
    .method-flow > div {{
      position: relative;
      background: var(--surface-alt);
      border-left: 4px solid var(--accent);
      padding: 14px 18px;
    }}
    .method-flow strong {{ color: var(--accent); }}
    .method-flow p {{ margin-top: 6px; line-height: var(--p-lh); }}
    .method-flow > div + div::before {{
      content: "";
      position: absolute;
      top: -26px;
      left: 32px;
      height: 26px;
      border-left: 2px solid var(--accent);
    }}
    .poster-zone {{
      background-color: #FFFFFF;
      {zone_card_border}
      border-radius: 10px;
      padding: var(--p-pady) var(--p-padx);
      display: flex;
      flex-direction: column;
      justify-content: flex-start;
      gap: 9px;
      min-width: 0;
      min-height: 0;
    }}
    .thesis-box {{
      background-color: var(--surface-alt);
      border: 1px solid var(--border-tint);
      border-left: 4px solid var(--accent);
      border-radius: 8px;
      padding: 8px 12px;
      display: flex;
      flex-direction: column;
      gap: 3px;
    }}
    .thesis-label {{
      font-size: 13.5px;
      font-weight: 800;
      letter-spacing: 0.06em;
      color: var(--accent);
    }}
    .thesis-box p {{
      font-size: var(--p-body);
      line-height: var(--p-lh);
      color: #0F172A;
      margin: 0;
    }}
    .poster-zone.hero-zone {{
      background-color: #FFFFFF;
    }}
    .poster-zone.takehome-zone {{
      background-color: var(--surface-alt);
    }}
    .zone-head {{
      display: flex;
      align-items: center;
      gap: 9px;
      {zone_head_css}
    }}
    .zone-head::before {{
      counter-increment: section;
      content: counter(section, decimal-leading-zero);
      {zone_tag_css}
      font-size: 13.5px;
      font-weight: 800;
      padding: 2px 7px;
      border-radius: 5px;
    }}
    .poster-zone h2 {{
      font-size: var(--p-h2);
      line-height: 1.18;
      color: {zone_h2_color};
      margin: 0;
      letter-spacing: -0.01em;
    }}
    .zone-bullets {{
      margin: 0;
      padding-left: 19px;
      display: flex;
      flex-direction: column;
      justify-content: flex-start;
      flex: 0 0 auto;
      gap: 6px;
      font-size: var(--p-body);
      line-height: var(--p-lh);
      color: #1E293B;
    }}
    .zone-bullets li {{ overflow-wrap: anywhere; }}
    .zone-bullets strong {{ color: var(--accent); }}
    .zone-lead, .zone-summary {{
      font-size: var(--p-body);
      line-height: var(--p-lh);
      color: #1E293B;
      margin: 0;
    }}
    .zone-summary {{
      background-color: var(--surface-alt);
      border-left: 3px solid var(--accent);
      padding: 7px 11px;
      border-radius: 6px;
    }}
    .poster-fig {{
      margin: 0;
      background-color: #FFFFFF;
      border: 0;
      border-radius: 6px;
      padding: 2px 2px 4px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 4px;
      flex: 1 1 0;
      min-height: 0;
      overflow: hidden;
    }}
    .poster-fig.compact-fig {{
      flex: 1 1 0;
      min-height: min-content;
      overflow: visible;
    }}
    .poster-fig.compact-fig img.side-img {{
      height: 0;
      min-height: 64px;
      max-height: min(255px, var(--p-side-h));
    }}
    .poster-fig.compact-fig figcaption {{ flex: none; }}
    .poster-fig img.hero-img {{
      width: 100%;
      height: 100%;
      flex: 1 1 0;
      min-height: 0;
      max-height: var(--p-hero-h);
      object-fit: contain;
      background-color: #FFFFFF;
      border-radius: 4px;
    }}
    .poster-fig img.side-img {{
      width: 100%;
      height: 100%;
      flex: 1 1 0;
      min-height: 0;
      max-height: var(--p-side-h);
      object-fit: contain;
      background-color: #FFFFFF;
      border-radius: 4px;
    }}
    .poster-fig img.qual-img {{
      width: 100%;
      height: 100%;
      flex: 1 1 0;
      min-height: 0;
      max-height: var(--p-qual-h);
      object-fit: contain;
      background-color: #FFFFFF;
      border-radius: 4px;
    }}
    .hero-split-side {{
      display: grid;
      grid-template-columns: 0.96fr 1.04fr;
      gap: 14px;
      align-items: stretch;
      flex: 1 1 0;
      min-height: 0;
    }}
    .hero-split-side .tall-fig img.hero-tall-img {{
      width: 100%;
      flex: 1 1 0;
      min-height: 0;
      max-height: calc(var(--p-hero-h) + 85px);
      object-fit: contain;
      background-color: #FFFFFF;
    }}
    .hero-side-copy {{
      display: flex;
      flex-direction: column;
      justify-content: space-around;
      gap: 10px;
      min-width: 0;
    }}
    .poster-fig figcaption {{
      width: 100%;
      font-size: 13.5px;
      line-height: 1.24;
      color: #475569;
      padding: 2px 4px 0;
      text-align: center;
    }}
    .native-table-wrap {{
      width: 100%;
      background-color: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      padding: 8px 12px;
    }}
    .tbl-caption {{
      font-size: 14.5px;
      font-weight: 700;
      color: #1E293B;
      margin-bottom: 6px;
      line-height: 1.25;
    }}
    .academic-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 15px;
      background-color: #FFFFFF;
    }}
    .academic-table th {{
      border-top: 2px solid #0F172A;
      border-bottom: 1.5px solid #0F172A;
      padding: 4px 6px;
      text-align: left;
      color: #0F172A;
      font-weight: 700;
      font-size: 14.5px;
    }}
    .academic-table td {{
      padding: 4px 6px;
      color: #1E293B;
      border-bottom: 1px solid #E2E8F0;
      font-size: 14.5px;
    }}
    .academic-table tbody tr:last-child td {{ border-bottom: 2px solid #0F172A; }}
    .academic-table tr.best-row td,
    .academic-table th.best-col,
    .academic-table td.best-col {{
      background-color: #EFF6FF;
      color: #0F172A;
      font-weight: 700;
    }}
    .svg-chart-wrap {{
      width: 100%;
      flex: 1 1 0;
      min-height: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      background-color: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      padding: 6px 10px;
    }}
    .svg-chart-wrap svg {{
      width: 100%;
      height: 100%;
      max-height: 185px;
    }}
    .takehome-list {{
      display: flex;
      flex-direction: column;
      gap: 9px;
      flex: 1;
      justify-content: space-around;
    }}
    .th-item {{
      display: flex;
      align-items: flex-start;
      gap: 10px;
      background-color: #FFFFFF;
      border: 1px solid #E2E8F0;
      border-left: 4px solid var(--accent);
      border-radius: 8px;
      padding: 8px 12px;
    }}
    .th-idx {{
      min-width: 24px;
      height: 24px;
      border-radius: 6px;
      background-color: var(--accent);
      color: #FFFFFF;
      font-size: 14.5px;
      font-weight: 800;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .th-item p {{
      font-size: var(--p-body);
      line-height: var(--p-lh);
      color: #0F172A;
      margin: 0;
    }}
    footer.poster-footer {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-top: 1px solid #CBD5E1;
      padding-top: 6px;
      font-size: 14.5px;
      color: #334155;
      font-weight: 600;
    }}
    """

    if not style_spec and not metrics_html:
        css += """
        header.poster-banner { border-radius: 0; text-align: center; }
        header.poster-banner h1 { font-family: Georgia, "Times New Roman", serif; text-wrap: balance; }
        .banner-pills { justify-content: center; }
        .banner-gist { border: 0; padding: 0; text-wrap: balance; }
        .poster-zone { border-radius: 3px; }
        """
    if text_only:
        css += """
        .poster-zone { gap: 16px; padding: 24px 28px; }
        .poster-zone h2 { font-size: calc(var(--p-h2) * 1.22); }
        .zone-bullets { gap: 16px; padding-left: 26px; }
        .zone-summary, .th-item { padding: 16px 20px; }
        .method-flow > div { padding: 24px; }
        .data-zone { flex: 1 1 auto !important; }
        .data-zone .zone-summary:first-of-type { font-size: calc(var(--p-body) * 1.2); font-weight: 600; }
        """
    body = (
        '<div class="canvas" data-canvas="poster">'
        + header_html
        + f"<main>{columns_html}</main>"
        + footer_html
        + "</div>"
    )
    return document(bundle.title, program, css + A0_PRINT_CSS, body)


def render(
    plan: "NarrativePlan",
    program: "DesignProgram",
    *,
    run_dir: str | Path | None = None,
    html_dir: Path | None = None,
    tuning: PosterTuning | None = None,
) -> str:
    """Render validated narrative and design program as a structured A0 poster."""
    check_compatibility(plan, program)
    if run_dir is not None:
        bundle = load_multimodal_bundle(run_dir=run_dir, plan=plan)
        if bundle.has_v22:
            return render_v22_poster(bundle, program, html_dir=html_dir, tuning=tuning)
    return _render_legacy_poster(plan, program)


POSTER_GEOMETRY_JS = r"""() => {
  const W = 2000, H = 1415;
  const scrollW = document.documentElement.scrollWidth;
  const scrollH = document.documentElement.scrollHeight;
  const canvas = document.querySelector('[data-canvas="poster"]') || document.body;
  const cRect = canvas.getBoundingClientRect();
  const footer = document.querySelector('footer');
  const fRect = footer ? footer.getBoundingClientRect() : {top: H, bottom: H};
  const canvasBottomSlack = Math.max(0, H - fRect.bottom) / H;

  const cols = [...document.querySelectorAll('[data-column]')];
  const colSlacks = cols.map(col => {
    const zones = [...col.querySelectorAll('.poster-zone, .card')];
    let unused = 0;
    for (const z of zones) {
      const zRect = z.getBoundingClientRect();
      const kids = [...z.children];
      if (!kids.length) continue;
      const usedH = kids.reduce((acc, k) => acc + k.getBoundingClientRect().height, 0);
      const pad = 28 + Math.max(0, kids.length - 1) * 10;
      unused += Math.max(0, zRect.height - usedH - pad);
    }
    return unused / H;
  });
  const meanInnerSlack = colSlacks.length ? colSlacks.reduce((a, b) => a + b, 0) / colSlacks.length : 0;
  const bottomWhitespaceRatio = Math.max(canvasBottomSlack, meanInnerSlack);

  const bodyNodes = [...document.querySelectorAll('.zone-bullets li, .zone-lead, .zone-summary, .method-flow p, .th-item p, .card p')];
  const bodySizes = bodyNodes.map(el => parseFloat(getComputedStyle(el).fontSize)).filter(v => v > 0);
  const minBodyPx = bodySizes.length ? Math.min(...bodySizes) : 16;

  const allTextEls = [...document.body.querySelectorAll('*')].filter(el => {
    for (const n of el.childNodes) {
      if (n.nodeType === Node.TEXT_NODE && n.textContent.trim()) return true;
    }
    return false;
  });
  const allSizes = allTextEls.map(el => parseFloat(getComputedStyle(el).fontSize)).filter(v => v > 0);
  const minAnyPx = allSizes.length ? Math.min(...allSizes) : minBodyPx;

  const visualSelectors = '.kpi-grid, .poster-fig, .native-table-wrap, .svg-chart-wrap, .method-flow > div, .thesis-box, .takehome-list';
  const visualBoxes = [...document.querySelectorAll(visualSelectors)];
  const visualArea = visualBoxes.reduce((sum, el) => {
    const r = el.getBoundingClientRect();
    const w = Math.max(0, Math.min(W, r.right) - Math.max(0, r.left));
    const h = Math.max(0, Math.min(H, r.bottom) - Math.max(0, r.top));
    return sum + w * h;
  }, 0);

  return {
    scroll_width: scrollW,
    scroll_height: scrollH,
    canvas_width: Math.round(cRect.width),
    canvas_height: Math.round(cRect.height),
    overflow_x: scrollW > W + 1,
    overflow_y: scrollH > H + 1,
    canvas_bottom_slack: Number(canvasBottomSlack.toFixed(4)),
    mean_inner_slack: Number(meanInnerSlack.toFixed(4)),
    bottom_whitespace_ratio: Number(bottomWhitespaceRatio.toFixed(4)),
    min_body_font_px: Number(minBodyPx.toFixed(2)),
    min_any_font_px: Number(minAnyPx.toFixed(2)),
    visual_area_ratio: Number((visualArea / (W * H)).toFixed(4)),
  };
}"""


def inspect_poster_geometry(html_path: Path) -> dict[str, Any]:
    """Measure live A0-viewport poster geometry, A0 font point conversion, and SpatialEngine blockers."""
    spatial = SpatialEngine().check(html_path, Mode.POSTER)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": POSTER_WIDTH_PX, "height": POSTER_HEIGHT_PX})
            page.route(
                "**/*",
                lambda route: route.abort() if route.request.url.startswith(("http:", "https:")) else route.continue_(),
            )
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            page.evaluate("document.fonts.ready")
            metrics = page.evaluate(POSTER_GEOMETRY_JS)
        finally:
            browser.close()
    min_body_a0_pt = round(float(metrics["min_body_font_px"]) * PT_PER_CSS_PX, 2)
    min_any_a0_pt = round(float(metrics["min_any_font_px"]) * PT_PER_CSS_PX, 2)
    return {
        **metrics,
        "min_body_font_a0_pt": min_body_a0_pt,
        "min_any_font_a0_pt": min_any_a0_pt,
        "a0_font_gate_passed": min_body_a0_pt >= 24.0,
        "spatial_blockers": spatial.blockers,
        "violation_kinds": sorted({v.kind for v in spatial.violations}),
        "column_bottom_delta": round(
            next((v for k, v in spatial.measurements.items() if k.endswith(":column_bottom_delta")), 0.0), 2
        ),
        "footer_gap": round(
            next((v for k, v in spatial.measurements.items() if k.endswith(":footer_gap")), 0.0), 2
        ),
    }


def render_and_repair_poster(
    bundle: MultimodalBundle,
    program: "DesignProgram",
    out_poster_dir: str | Path,
    *,
    max_rounds: int = 3,
    export_assets: bool = True,
    style_spec: Any = None,
) -> dict[str, Any]:
    """Render v2.2 poster, run up to 3 closed-loop Playwright geometry repair rounds, and export 4K PNG / A0 PDF."""
    poster_dir = Path(out_poster_dir).resolve()
    poster_dir.mkdir(parents=True, exist_ok=True)
    html_path = poster_dir / "poster.html"
    trace_path = poster_dir / "poster_repair_trace.json"

    tuning = PosterTuning(
        hero_img_h=float(getattr(style_spec, "hero_fig_max_h", 385.0)),
        side_img_h=float(getattr(style_spec, "side_fig_max_h", 290.0)),
        qual_img_h=float(getattr(style_spec, "qual_fig_max_h", 260.0)),
    )
    html_path.write_text(
        render_v22_poster(bundle, program, html_dir=poster_dir, tuning=tuning, style_spec=style_spec),
        encoding="utf-8",
    )
    current_metrics = inspect_poster_geometry(html_path)
    best_tuning = PosterTuning(**asdict(tuning))
    best_metrics = dict(current_metrics)

    rounds_log: list[dict[str, Any]] = []

    for round_idx in range(1, max_rounds + 1):
        has_overflow = (
            current_metrics["spatial_blockers"] > 0
            or current_metrics["overflow_x"]
            or current_metrics["overflow_y"]
        )
        font_too_small = current_metrics["min_body_font_a0_pt"] < 24.0
        excess_whitespace = current_metrics["bottom_whitespace_ratio"] > 0.12
        low_visual_ratio = current_metrics["visual_area_ratio"] < 0.44

        if not (has_overflow or font_too_small or excess_whitespace or low_visual_ratio):
            break

        before_tuning = asdict(tuning)
        before_metrics = dict(current_metrics)
        candidate = PosterTuning(**asdict(tuning))

        if has_overflow:
            action = "shrink_to_resolve_overflow"
            candidate.hero_img_h = max(210.0, round(candidate.hero_img_h * 0.85, 1))
            candidate.side_img_h = max(160.0, round(candidate.side_img_h * 0.85, 1))
            candidate.qual_img_h = max(145.0, round(candidate.qual_img_h * 0.84, 1))
            candidate.card_pad_y = max(8.5, round(candidate.card_pad_y - 2.0, 1))
            candidate.grid_gap = max(11.0, round(candidate.grid_gap - 1.5, 1))
            candidate.line_height = max(1.24, round(candidate.line_height - 0.04, 3))
            candidate.body_px = max(15.2, round(candidate.body_px - 0.8, 2))
            candidate.h2_px = max(18.0, round(candidate.h2_px - 1.0, 2))
            candidate.bullet_chars = max(105, candidate.bullet_chars - 22)
            candidate.table_rows = max(4, candidate.table_rows - 1)
        elif font_too_small:
            action = "enforce_a0_24pt_minimum_font"
            candidate.body_px = max(15.5, round(candidate.body_px + 1.5, 2))
        elif excess_whitespace:
            action = "expand_visuals_and_typography_to_reduce_whitespace"
            candidate.hero_img_h = min(450.0, round(candidate.hero_img_h * 1.14, 1))
            candidate.side_img_h = min(350.0, round(candidate.side_img_h * 1.14, 1))
            candidate.qual_img_h = min(315.0, round(candidate.qual_img_h * 1.12, 1))
            candidate.body_px = min(18.0, round(candidate.body_px + 0.5, 2))
            candidate.line_height = min(1.42, round(candidate.line_height + 0.02, 3))
            candidate.card_pad_y = min(17.0, round(candidate.card_pad_y + 1.5, 1))
        else:
            action = "rebalance_visual_to_text_area"
            candidate.hero_img_h = min(455.0, round(candidate.hero_img_h * 1.15, 1))
            candidate.side_img_h = min(355.0, round(candidate.side_img_h * 1.15, 1))
            candidate.qual_img_h = min(320.0, round(candidate.qual_img_h * 1.12, 1))
            candidate.bullet_chars = max(125, candidate.bullet_chars - 15)

        html_path.write_text(
            render_v22_poster(bundle, program, html_dir=poster_dir, tuning=candidate, style_spec=style_spec),
            encoding="utf-8",
        )
        after_metrics = inspect_poster_geometry(html_path)

        improved_overflow = after_metrics["spatial_blockers"] <= before_metrics["spatial_blockers"]
        no_new_overflow = after_metrics["spatial_blockers"] == 0 and not after_metrics["overflow_x"] and not after_metrics["overflow_y"]
        accepted = (has_overflow and improved_overflow) or ((not has_overflow) and no_new_overflow)

        if accepted:
            tuning = candidate
            current_metrics = after_metrics
            best_tuning = PosterTuning(**asdict(candidate))
            best_metrics = dict(after_metrics)
        else:
            html_path.write_text(
                render_v22_poster(bundle, program, html_dir=poster_dir, tuning=best_tuning, style_spec=style_spec),
                encoding="utf-8",
            )
            current_metrics = dict(best_metrics)

        rounds_log.append(
            {
                "round": round_idx,
                "action": action,
                "accepted": accepted,
                "tuning_before": before_tuning,
                "tuning_after": asdict(tuning),
                "metrics_before": before_metrics,
                "metrics_after": after_metrics,
            }
        )
        if not accepted and not has_overflow:
            break

    trace_payload = {
        "paper_title": bundle.title,
        "converged": (
            best_metrics["spatial_blockers"] == 0
            and not best_metrics["overflow_x"]
            and not best_metrics["overflow_y"]
            and best_metrics["bottom_whitespace_ratio"] <= 0.12
            and best_metrics["min_body_font_a0_pt"] >= 24.0
        ),
        "rounds_executed": len(rounds_log),
        "final_tuning": asdict(best_tuning),
        "final_metrics": best_metrics,
        "rounds": rounds_log,
    }
    trace_path.write_text(json.dumps(trace_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if export_assets:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(
                    viewport={"width": POSTER_WIDTH_PX, "height": POSTER_HEIGHT_PX},
                    device_scale_factor=2,
                )
                page.route(
                    "**/*",
                    lambda route: route.abort() if route.request.url.startswith(("http:", "https:")) else route.continue_(),
                )
                page.goto(html_path.as_uri(), wait_until="load")
                page.evaluate("document.fonts.ready")
                page.screenshot(path=str(poster_dir / "poster_4k.png"))
                page.pdf(
                    path=str(poster_dir / "poster_A0.pdf"),
                    width="1189mm",
                    height="841mm",
                    print_background=True,
                    scale=1,
                    prefer_css_page_size=False,
                )
            finally:
                browser.close()

    return trace_payload
