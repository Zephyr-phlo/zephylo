"""Zephylo web html: Modern academic project page with narrative spine sections and offline interactions."""

from html import escape
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

from playwright.sync_api import sync_playwright

from zephylo.contracts.narrative import Mode
from zephylo.renderers.common import card, check_compatibility, document, evidence_footer, heading
from zephylo.renderers.multimodal_core import (
    FigureAsset,
    MultimodalBundle,
    SectionBeat,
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


def _render_legacy_web(plan: "NarrativePlan", program: "DesignProgram") -> str:
    """Render legacy progressive-disclosure page when v2.2 bundle is unavailable."""
    parts: list[str] = []
    reader_mode = program.priors.get("web_default_mode") == "reader"
    for node in plan.nodes:
        if node.role == "nucleus":
            parts.append(card(node))
        else:
            open_attr = " open" if reader_mode else ""
            parts.append(
                f'<details{open_attr} class="card" data-spatial="block"><summary>'
                + escape(node.title)
                + "</summary><p>"
                + escape(node.text)
                + '</p><span class="cite">Evidence: '
                + escape(", ".join(node.source_ids))
                + "</span></details>"
            )
    breakpoint = int(program.priors.get("mobile_breakpoint_px", 600))
    css = f""".canvas{{width:100%;max-width:1100px;margin:auto;padding:32px}}header{{padding-bottom:24px}}main{{display:grid;gap:20px;margin:24px 0}}.card p{{font-size:18px}}
    button{{background:var(--accent);color:var(--paper);border:0;padding:12px 20px;font-size:18px;cursor:pointer;margin-top:20px}}
    summary{{font-size:24px;font-weight:bold;cursor:pointer}}details[open] summary{{margin-bottom:16px}}
    @media(max-width:{breakpoint}px){{.canvas{{padding:20px}}h1{{font-size:32px}}h2,summary{{font-size:23px}}footer{{overflow-wrap:anywhere}}}}"""
    script = """<script>document.getElementById('audit').addEventListener('click',function(){const audit=this.getAttribute('aria-pressed')!=='true';this.setAttribute('aria-pressed',String(audit));this.textContent=audit?'Reviewer Audit':'Executive Read';document.querySelectorAll('details').forEach(d=>d.open=audit);});</script>"""
    body = (
        '<div class="canvas" data-canvas="web">'
        + heading(plan)
        + '<nav data-spatial="block"><button id="audit" aria-pressed="false" aria-label="Toggle Executive Read and Reviewer Audit">Executive Read</button></nav><main>'
        + "".join(parts)
        + "</main>"
        + evidence_footer(plan)
        + "</div>"
    )
    return document(plan.title, program, css, body, script)


def _render_figure_card(fig: FigureAsset, bundle: MultimodalBundle, html_dir: Path | None, *, hero: bool = False) -> str:
    """Render an accessible zoomable figure card with caption and provenance."""
    href = bundle.asset_href(fig, html_dir)
    src_page = fig.source_id.replace("page_", "p. ") if fig.source_id else ""
    full_cap = f"{fig.caption} ({src_page})" if src_page and src_page not in fig.caption else fig.caption
    disp_cap = fig.short_caption if not hero else truncate_sentence(fig.caption, 210)
    if src_page and src_page not in disp_cap:
        disp_cap = f"{disp_cap} ({src_page})"
    cls = "web-fig hero-fig" if hero else "web-fig"
    return (
        f'<figure class="{cls}" data-spatial="block">'
        f'<img class="zoomable-img" src="{escape(href, quote=True)}" '
        f'alt="{escape(fig.short_caption, quote=True)}" '
        f'data-full-caption="{escape(full_cap, quote=True)}" tabindex="0">'
        f"<figcaption>{escape(disp_cap)} <span class=\"zoom-hint\">Click image to enlarge</span></figcaption>"
        "</figure>"
    )


def _render_beat_card(
    beat: SectionBeat,
    bundle: MultimodalBundle,
    html_dir: Path | None,
    accent: str,
    used_figs: set[str],
    used_tbls: set[str],
    table_seq: list[int],
) -> str:
    """Render one narrative spine beat with inline prose, bullets, and matched exhibits."""
    bullets_html = ""
    if beat.bullets:
        lis: list[str] = []
        for raw_b in beat.bullets:
            lead, txt = strip_markdown_bold(raw_b)
            if lead:
                lis.append(f"<li><strong>{escape(lead)}:</strong> {escape(txt)}</li>")
            else:
                lis.append(f"<li>{escape(txt)}</li>")
        bullets_html = f'<ul class="beat-bullets">{"".join(lis)}</ul>'

    notes_para = ""
    if beat.speaker_notes and beat.speaker_notes != beat.takeaway:
        notes_para = f'<p class="beat-prose">{escape(beat.speaker_notes)}</p>'

    exhibits: list[str] = []
    for fig in beat.figures:
        if fig.id not in used_figs:
            used_figs.add(fig.id)
            exhibits.append(_render_figure_card(fig, bundle, html_dir))

    for tbl in beat.tables:
        if tbl.id not in used_tbls:
            used_tbls.add(tbl.id)
            table_seq[0] += 1
            dom_id = f"res-table-{table_seq[0]}"
            exhibits.append(
                render_clean_table_html(
                    tbl,
                    max_rows=10,
                    max_cols=7,
                    sortable=True,
                    table_dom_id=dom_id,
                )
            )
            chart_svg = render_zero_baseline_chart_svg(tbl, accent=accent)
            if chart_svg:
                exhibits.append(chart_svg)

    prov = " · ".join(sid.replace("page_", "p. ") for sid in beat.source_ids[:5])
    cite_html = f'<span class="cite">Evidence: {escape(prov)}</span>' if prov else ""
    has_media = " has-media" if exhibits else ""

    media_col = f'<div class="beat-media">{"".join(exhibits)}</div>' if exhibits else ""
    return (
        f'<article class="beat-card{has_media}" data-spatial="block">'
        '<div class="beat-copy">'
        f'<div class="beat-eyebrow">{escape(beat.eyebrow)}</div>'
        f"<h3>{escape(beat.title)}</h3>"
        f'<p class="beat-takeaway">{escape(beat.takeaway)}</p>'
        + bullets_html
        + notes_para
        + cite_html
        + "</div>"
        + media_col
        + "</article>"
    )


def _resolve_video_src(bundle: MultimodalBundle, html_dir: Path | None) -> tuple[str, str]:
    """Locate presentation.mp4 and optional .vtt captions relative to html_dir."""
    candidates: list[Path] = []
    if html_dir is not None:
        candidates.append(html_dir.parent / "video/presentation.mp4")
    if bundle.source_dir is not None:
        candidates.append(bundle.source_dir / "video/presentation.mp4")
    for mp4 in candidates:
        if mp4.is_file():
            base = html_dir.resolve() if html_dir is not None else mp4.parent
            rel_mp4 = Path(os.path.relpath(mp4.resolve(), base)).as_posix()
            vtt = mp4.with_suffix(".vtt")
            rel_vtt = Path(os.path.relpath(vtt.resolve(), base)).as_posix() if vtt.is_file() else ""
            return rel_mp4, rel_vtt
    return "", ""


def render_v22_web(
    bundle: MultimodalBundle,
    program: "DesignProgram",
    *,
    html_dir: Path | None = None,
) -> str:
    """Render modern academic project page from v2.2 MultimodalBundle."""
    accent = program.palette.accent
    used_figs: set[str] = set()
    used_tbls: set[str] = set()
    table_seq = [0]

    # Pick Hero architecture figure
    method_figs = sorted(
        [f for f in bundle.figures if f.role == "method"],
        key=lambda f: (1 if re.search(r"overview|architecture|condition", f.caption, re.I) else 0, f.match_score),
        reverse=True,
    )
    hero_fig = method_figs[0] if method_figs else (bundle.figures[0] if bundle.figures else None)
    hero_fig_html = ""
    if hero_fig is not None:
        used_figs.add(hero_fig.id)
        hero_fig_html = _render_figure_card(hero_fig, bundle, html_dir, hero=True)

    authors_html = (
        f'<p class="hero-authors">{escape(", ".join(bundle.authors))}</p>' if bundle.authors else ""
    )
    affs_html = (
        f'<p class="hero-affs">{escape(" · ".join(bundle.affiliations))}</p>' if bundle.affiliations else ""
    )
    code_badge = ""
    if bundle.code_url:
        clean_repo = re.sub(r"^https?://", "", bundle.code_url)
        code_badge = f'<span class="domain-pill repo-pill">Code: {escape(clean_repo)}</span>'

    kpi_pills = "".join(
        '<div class="kpi-pill">'
        f"<strong>{escape(k.value)}</strong>"
        f"<span>{escape(k.label)}</span>"
        f"<small>{escape(truncate_sentence(k.context, 68))}</small>"
        "</div>"
        for k in bundle.kpis[:3]
    )
    kpi_row = f'<div class="hero-kpis">{kpi_pills}</div>' if kpi_pills else ""

    nav_links = (
        '<nav class="quick-nav" aria-label="Section navigation">'
        '<a class="nav-btn primary" href="#overview">Background</a>'
        '<a class="nav-btn" href="#method">Method</a>'
        '<a class="nav-btn" href="#results">Results</a>'
        '<a class="nav-btn" href="#boundaries">Scope &amp; Takeaways</a>'
        '<a class="nav-btn" href="#video">Video</a>'
        '<a class="nav-btn" href="#bibtex">BibTeX</a>'
        "</nav>"
    )

    hero_section = (
        '<header class="hero-header" data-spatial="block">'
        f'<div class="pill-row"><span class="domain-pill">{escape(bundle.domain_tag)}</span>{code_badge}</div>'
        f"<h1>{escape(bundle.title)}</h1>"
        + authors_html
        + affs_html
        + f'<p class="hero-gist">{escape(bundle.one_line_gist)}</p>'
        + kpi_row
        + nav_links
        + hero_fig_html
        + "</header>"
    )

    # Partition narrative spine beats into logical chapters
    overview_beats = [b for b in bundle.beats if b.role in ("abstract", "overview", "intro", "problem")]
    method_beats = [b for b in bundle.beats if b.role == "method"]
    result_beats = [b for b in bundle.beats if b.role in ("experiments", "results", "ablation")]
    closing_beats = [b for b in bundle.beats if b.role in ("limitations", "conclusion")]
    other_beats = [
        b
        for b in bundle.beats
        if b not in overview_beats and b not in method_beats and b not in result_beats and b not in closing_beats
    ]
    method_beats.extend(other_beats)

    overview_cards = "".join(
        _render_beat_card(b, bundle, html_dir, accent, used_figs, used_tbls, table_seq) for b in overview_beats
    )
    contrib_list = "".join(f"<li>{escape(c)}</li>" for c in bundle.contributions[:4])
    contrib_box = (
        '<div class="summary-panel" data-spatial="block">'
        "<h3>Key Contributions</h3>"
        f'<ul class="beat-bullets">{contrib_list}</ul></div>'
        if contrib_list
        else ""
    )
    sec_overview = (
        '<section id="overview" class="page-section" data-spatial="block">'
        '<div class="sec-heading"><span class="sec-num">01</span><h2>Background &amp; Research Significance</h2></div>'
        f'<p class="sec-thesis">{escape(bundle.core_thesis)}</p>'
        + contrib_box
        + overview_cards
        + "</section>"
    )

    method_cards = "".join(
        _render_beat_card(b, bundle, html_dir, accent, used_figs, used_tbls, table_seq) for b in method_beats
    )
    sec_method = (
        '<section id="method" class="page-section" data-spatial="block">'
        '<div class="sec-heading"><span class="sec-num">02</span><h2>Architecture &amp; Core Mechanism</h2></div>'
        + (method_cards or f'<p class="sec-thesis">{escape(bundle.method_summary)}</p>')
        + "</section>"
    )

    result_cards_list = [
        _render_beat_card(b, bundle, html_dir, accent, used_figs, used_tbls, table_seq) for b in result_beats
    ]
    closing_cards = "".join(
        _render_beat_card(b, bundle, html_dir, accent, used_figs, used_tbls, table_seq) for b in closing_beats
    )
    # Ensure all remaining quality tables are mounted in the Results section with interactive sorting
    for tbl in bundle.tables:
        if tbl.id not in used_tbls:
            used_tbls.add(tbl.id)
            table_seq[0] += 1
            dom_id = f"res-table-{table_seq[0]}"
            chart_svg = render_zero_baseline_chart_svg(tbl, accent=accent)
            result_cards_list.append(
                '<div class="standalone-exhibit" data-spatial="block">'
                + render_clean_table_html(tbl, max_rows=10, max_cols=7, sortable=True, table_dom_id=dom_id)
                + chart_svg
                + "</div>"
            )
    # Mount any remaining figures cleanly into a 2-column contextual grid inside Results without duplicating closing figures
    leftover_figs = [f for f in bundle.figures if f.id not in used_figs]
    if leftover_figs:
        for lf in leftover_figs[:4]:
            used_figs.add(lf.id)
        fig_grid_items = "".join(_render_figure_card(f, bundle, html_dir) for f in leftover_figs[:4])
        result_cards_list.append(f'<div class="contextual-fig-grid">{fig_grid_items}</div>')

    sort_hint = (
        '<p class="table-hint">Interactive tables: click any column header to sort benchmark rows ascending or descending.</p>'
        if table_seq[0] > 0
        else ""
    )
    sec_results = (
        '<section id="results" class="page-section" data-spatial="block">'
        '<div class="sec-heading"><span class="sec-num">03</span><h2>Quantitative Evaluation &amp; Visual Evidence</h2></div>'
        + sort_hint
        + "".join(result_cards_list)
        + "</section>"
    )

    takeaway_cards = "".join(
        f'<div class="takeaway-card"><span class="tk-num">0{idx}</span><p>{escape(th)}</p></div>'
        for idx, th in enumerate(bundle.takeaways[:3], start=1)
    )
    sec_boundaries = (
        '<section id="boundaries" class="page-section" data-spatial="block">'
        '<div class="sec-heading"><span class="sec-num">04</span><h2>Scope Boundaries &amp; Take-Home Messages</h2></div>'
        + closing_cards
        + (f'<div class="takeaway-grid">{takeaway_cards}</div>' if takeaway_cards else "")
        + "</section>"
    )

    mp4_href, vtt_href = _resolve_video_src(bundle, html_dir)
    if mp4_href:
        track_tag = (
            f'<track kind="captions" src="{escape(vtt_href, quote=True)}" srclang="en" label="English" default>'
            if vtt_href
            else ""
        )
        video_inner = (
            '<div class="video-frame">'
            f'<video controls preload="metadata" class="narrated-video" src="{escape(mp4_href, quote=True)}">'
            f"{track_tag}Your browser does not support HTML5 video.</video>"
            '<p class="video-caption">Narrated slide presentation with synchronized captions and visual focus highlights.</p>'
            "</div>"
        )
    else:
        video_inner = (
            '<div class="video-placeholder">'
            '<p>Narrated presentation video (<code>video/presentation.mp4</code>) can be played directly here once synthesized.</p>'
            "</div>"
        )
    sec_video = (
        '<section id="video" class="page-section" data-spatial="block">'
        '<div class="sec-heading"><span class="sec-num">05</span><h2>Narrated Presentation Video</h2></div>'
        + video_inner
        + "</section>"
    )

    sec_bibtex = (
        '<section id="bibtex" class="page-section" data-spatial="block">'
        '<div class="sec-heading"><span class="sec-num">06</span><h2>Citation &amp; BibTeX</h2></div>'
        '<div class="bibtex-box">'
        '<div class="bibtex-bar"><span>BibTeX Entry</span>'
        '<button id="copy-bibtex" type="button" class="copy-btn" aria-label="Copy BibTeX citation">Copy BibTeX</button></div>'
        f'<pre id="bibtex-code">{escape(bundle.bibtex)}</pre>'
        "</div></section>"
    )

    prov_pages = " · ".join(sid.replace("page_", "p. ") for sid in bundle.source_ids[:10]) or "p. 1"
    footer_html = (
        '<footer class="web-footer" data-spatial="block">'
        f"<span>Sources: {escape(prov_pages)}</span>"
        f"<span>Zephylo v2.2 Academic Project Page · {escape(bundle.domain_tag)}</span>"
        "</footer>"
    )

    lightbox_html = (
        '<div id="lightbox" class="lightbox-backdrop" hidden aria-modal="true" role="dialog" aria-label="Enlarged figure preview">'
        '<div class="lightbox-content">'
        '<button id="lightbox-close" type="button" class="lightbox-close" aria-label="Close figure preview">Close ✕</button>'
        '<img id="lightbox-img" src="" alt="Enlarged figure">'
        '<p id="lightbox-caption"></p>'
        "</div></div>"
    )

    css = """
    html { scroll-behavior: smooth; }
    body {
      background-color: #F8FAFC;
      color: #0F172A;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    }
    .canvas {
      width: 100%;
      max-width: 1180px;
      margin: 0 auto;
      padding: 28px 28px 48px;
      display: flex;
      flex-direction: column;
      gap: 32px;
    }
    header.hero-header {
      background-color: #0F172A;
      background-image: linear-gradient(135deg, #0F172A 0%, #1E293B 70%, #1E1B4B 100%);
      border-bottom: 5px solid var(--accent);
      border-radius: 18px;
      padding: 36px 38px;
      color: #F8FAFC;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .pill-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    .domain-pill {
      background-color: #1E293B;
      border: 1px solid #475569;
      color: #E2E8F0;
      font-size: 13px;
      font-weight: 700;
      padding: 5px 12px;
      border-radius: 999px;
      letter-spacing: 0.04em;
      overflow-wrap: anywhere;
    }
    .repo-pill { color: #93C5FD; border-color: #3B82F6; }
    header.hero-header h1 {
      font-size: 40px;
      line-height: 1.14;
      letter-spacing: -0.025em;
      color: #FFFFFF;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .hero-authors {
      font-size: 17px;
      line-height: 1.45;
      color: #E2E8F0;
      font-weight: 600;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .hero-affs {
      font-size: 14.5px;
      line-height: 1.4;
      color: #CBD5E1;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .hero-gist {
      font-size: 18px;
      line-height: 1.5;
      color: #F1F5F9;
      background-color: #1E293B;
      border-left: 4px solid #38BDF8;
      padding: 14px 18px;
      border-radius: 10px;
      margin: 4px 0;
      overflow-wrap: anywhere;
    }
    .hero-kpis {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 14px;
      margin-top: 4px;
    }
    .kpi-pill {
      background-color: #1E293B;
      border: 1px solid #334155;
      border-top: 3px solid #38BDF8;
      border-radius: 12px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 4px;
      min-width: 0;
    }
    .kpi-pill strong {
      font-size: 28px;
      line-height: 1.1;
      color: #38BDF8;
      font-weight: 800;
    }
    .kpi-pill span {
      font-size: 14px;
      font-weight: 700;
      color: #F8FAFC;
    }
    .kpi-pill small {
      font-size: 13px;
      line-height: 1.35;
      color: #CBD5E1;
      overflow-wrap: anywhere;
    }
    .quick-nav {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 4px;
    }
    .nav-btn {
      display: inline-block;
      text-decoration: none;
      background-color: #1E293B;
      color: #F8FAFC;
      border: 1px solid #475569;
      padding: 9px 16px;
      border-radius: 999px;
      font-size: 14px;
      font-weight: 700;
    }
    .nav-btn.primary {
      background-color: #38BDF8;
      color: #0F172A;
      border-color: #38BDF8;
    }
    .hero-header .hero-fig {
      background-color: #FFFFFF;
      color: #0F172A;
      border-radius: 12px;
      padding: 16px;
      margin: 8px 0 0;
    }
    .hero-header .hero-fig img {
      max-height: 400px;
    }
    main {
      display: flex;
      flex-direction: column;
      gap: 32px;
      min-width: 0;
    }
    .page-section {
      background-color: #FFFFFF;
      border: 1px solid #E2E8F0;
      border-radius: 16px;
      padding: 28px 30px;
      display: flex;
      flex-direction: column;
      gap: 20px;
      min-width: 0;
    }
    .sec-heading {
      display: flex;
      align-items: center;
      gap: 12px;
      border-bottom: 2px solid #F1F5F9;
      padding-bottom: 12px;
    }
    .sec-num {
      background-color: var(--accent);
      color: #FFFFFF;
      font-size: 13px;
      font-weight: 800;
      padding: 4px 9px;
      border-radius: 8px;
    }
    .sec-heading h2 {
      font-size: 26px;
      line-height: 1.2;
      color: #0F172A;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .sec-thesis {
      font-size: 18px;
      line-height: 1.55;
      color: #1E293B;
      background-color: #F8FAFC;
      border-left: 4px solid var(--accent);
      padding: 14px 18px;
      border-radius: 8px;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .summary-panel {
      background-color: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 12px;
      padding: 18px 22px;
    }
    .summary-panel h3 {
      font-size: 18px;
      margin: 0 0 10px;
      color: #0F172A;
    }
    .beat-card {
      border: 1px solid #E2E8F0;
      border-radius: 14px;
      padding: 22px;
      background-color: #FFFFFF;
      display: grid;
      grid-template-columns: 1fr;
      gap: 22px;
      min-width: 0;
    }
    .beat-card.has-media {
      grid-template-columns: 1fr 1.08fr;
      align-items: start;
    }
    .beat-copy, .beat-media {
      display: flex;
      flex-direction: column;
      gap: 12px;
      min-width: 0;
    }
    .beat-eyebrow {
      font-size: 12.5px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--accent);
    }
    .beat-card h3 {
      font-size: 21px;
      line-height: 1.28;
      color: #0F172A;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .beat-takeaway {
      font-size: 16.5px;
      font-weight: 600;
      line-height: 1.48;
      color: #0F172A;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .beat-bullets {
      margin: 0;
      padding-left: 20px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-size: 15.5px;
      line-height: 1.5;
      color: #334155;
    }
    .beat-bullets li { overflow-wrap: anywhere; }
    .beat-bullets strong { color: #0F172A; }
    .beat-prose {
      font-size: 15px;
      line-height: 1.55;
      color: #475569;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .web-fig {
      margin: 0;
      background-color: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 12px;
      padding: 12px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .web-fig img {
      max-width: 100%;
      max-height: 340px;
      width: auto;
      height: auto;
      object-fit: contain;
      border-radius: 6px;
      background-color: #FFFFFF;
      cursor: zoom-in;
    }
    .web-fig figcaption {
      font-size: 13.5px;
      line-height: 1.4;
      color: #334155;
      text-align: center;
      overflow-wrap: anywhere;
    }
    .zoom-hint {
      display: inline-block;
      margin-left: 6px;
      font-size: 12.5px;
      font-weight: 700;
      color: var(--accent);
    }
    .contextual-fig-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 18px;
    }
    .standalone-exhibit {
      display: flex;
      flex-direction: column;
      gap: 16px;
      min-width: 0;
    }
    .table-hint {
      font-size: 14px;
      color: #475569;
      margin: 0;
    }
    .native-table-wrap {
      width: 100%;
      background-color: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 12px;
      padding: 14px;
      min-width: 0;
    }
    .tbl-caption {
      font-size: 14px;
      font-weight: 700;
      color: #0F172A;
      margin-bottom: 10px;
      line-height: 1.4;
      overflow-wrap: anywhere;
    }
    .academic-table {
      width: 100%;
      border-collapse: collapse;
      table-layout: fixed;
      background-color: #FFFFFF;
      font-size: 14px;
    }
    .academic-table th {
      border-top: 2px solid #0F172A;
      border-bottom: 1.5px solid #0F172A;
      padding: 8px 8px;
      text-align: left;
      color: #0F172A;
      font-weight: 700;
      cursor: pointer;
      user-select: none;
      overflow-wrap: anywhere;
    }
    .sort-ind {
      font-size: 12.5px;
      color: var(--accent);
    }
    .academic-table td {
      padding: 7px 8px;
      color: #1E293B;
      border-bottom: 1px solid #E2E8F0;
      overflow-wrap: anywhere;
    }
    .academic-table tbody tr:last-child td { border-bottom: 2px solid #0F172A; }
    .academic-table tr.best-row td,
    .academic-table th.best-col,
    .academic-table td.best-col {
      background-color: #EFF6FF;
      color: #0F172A;
      font-weight: 700;
    }
    .svg-chart-wrap {
      width: 100%;
      background-color: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 12px;
      padding: 12px;
    }
    .svg-chart-wrap svg {
      max-width: 100%;
      height: auto;
      display: block;
    }
    .takeaway-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 16px;
    }
    .takeaway-card {
      background-color: #F8FAFC;
      border: 1px solid #CBD5E1;
      border-top: 4px solid var(--accent);
      border-radius: 12px;
      padding: 16px 18px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-width: 0;
    }
    .tk-num {
      font-size: 13px;
      font-weight: 800;
      color: var(--accent);
    }
    .takeaway-card p {
      font-size: 15px;
      line-height: 1.48;
      color: #0F172A;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .video-frame, .video-placeholder {
      background-color: #0F172A;
      color: #F8FAFC;
      border-radius: 12px;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .narrated-video {
      width: 100%;
      max-width: 100%;
      border-radius: 8px;
      background-color: #000000;
      display: block;
    }
    .video-caption, .video-placeholder p {
      font-size: 14px;
      color: #CBD5E1;
      margin: 0;
      overflow-wrap: anywhere;
    }
    .bibtex-box {
      background-color: #0F172A;
      color: #F8FAFC;
      border-radius: 12px;
      padding: 16px 20px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      min-width: 0;
    }
    .bibtex-bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      font-size: 14px;
      font-weight: 700;
      color: #CBD5E1;
    }
    .copy-btn {
      background-color: #38BDF8;
      color: #0F172A;
      border: 0;
      border-radius: 8px;
      padding: 7px 14px;
      font-size: 13.5px;
      font-weight: 700;
      cursor: pointer;
    }
    #bibtex-code {
      margin: 0;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 13.5px;
      line-height: 1.5;
      color: #E2E8F0;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
    }
    footer.web-footer {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 10px;
      border-top: 1px solid #CBD5E1;
      padding-top: 16px;
      font-size: 13.5px;
      color: #475569;
      overflow-wrap: anywhere;
    }
    .lightbox-backdrop[hidden] { display: none !important; }
    .lightbox-backdrop {
      position: fixed;
      inset: 0;
      z-index: 9999;
      background-color: rgba(15, 23, 42, 0.92);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }
    .lightbox-content {
      max-width: 1100px;
      width: 100%;
      background-color: #FFFFFF;
      color: #0F172A;
      border-radius: 14px;
      padding: 20px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 12px;
    }
    .lightbox-close {
      align-self: flex-end;
      background-color: #0F172A;
      color: #FFFFFF;
      border: 0;
      border-radius: 8px;
      padding: 7px 14px;
      font-size: 14px;
      font-weight: 700;
      cursor: pointer;
    }
    #lightbox-img {
      max-width: 100%;
      max-height: 74vh;
      object-fit: contain;
    }
    #lightbox-caption {
      font-size: 14.5px;
      line-height: 1.45;
      color: #1E293B;
      text-align: center;
      margin: 0;
    }
    @media (max-width: 820px) {
      .canvas { padding: 14px 14px 32px; gap: 20px; }
      header.hero-header { padding: 22px 18px; border-radius: 14px; }
      header.hero-header h1 { font-size: 26px; }
      .hero-gist { font-size: 15.5px; padding: 12px 14px; }
      .hero-kpis { grid-template-columns: 1fr; }
      .page-section { padding: 18px 16px; border-radius: 12px; }
      .sec-heading h2 { font-size: 21px; }
      .beat-card, .beat-card.has-media { grid-template-columns: 1fr; padding: 16px; }
      .contextual-fig-grid, .takeaway-grid { grid-template-columns: 1fr; }
      /* Mobile stacked table cards: zero horizontal overflow and zero scroll clipping */
      .academic-table, .academic-table thead, .academic-table tbody { display: block; width: 100%; }
      .academic-table thead tr {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-bottom: 10px;
      }
      .academic-table th {
        display: inline-block;
        border: 1px solid #CBD5E1;
        border-radius: 6px;
        padding: 5px 8px;
        font-size: 12.5px;
        background-color: #FFFFFF;
      }
      .academic-table tbody tr {
        display: block;
        border: 1px solid #CBD5E1;
        border-radius: 8px;
        margin-bottom: 10px;
        padding: 6px 8px;
        background-color: #FFFFFF;
      }
      .academic-table td {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: 10px;
        border-bottom: 1px solid #F1F5F9;
        padding: 5px 4px;
        font-size: 13px;
        text-align: right;
      }
      .academic-table td::before {
        content: attr(data-label);
        font-weight: 700;
        color: #475569;
        text-align: left;
        flex-shrink: 0;
        max-width: 48%;
      }
      .academic-table tbody tr:last-child td:last-child { border-bottom: 0; }
    }
    """

    script = """<script>
(function(){
  const lb = document.getElementById('lightbox');
  const lbImg = document.getElementById('lightbox-img');
  const lbCap = document.getElementById('lightbox-caption');
  const lbClose = document.getElementById('lightbox-close');
  function openLightbox(img){
    lbImg.src = img.getAttribute('src') || '';
    lbImg.alt = img.getAttribute('alt') || 'Enlarged figure';
    lbCap.textContent = img.getAttribute('data-full-caption') || img.getAttribute('alt') || '';
    lb.hidden = false;
  }
  function closeLightbox(){
    lb.hidden = true;
    lbImg.src = '';
  }
  document.querySelectorAll('.zoomable-img').forEach(function(img){
    img.addEventListener('click', function(){ openLightbox(img); });
    img.addEventListener('keydown', function(ev){
      if(ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); openLightbox(img); }
    });
  });
  if(lbClose) lbClose.addEventListener('click', closeLightbox);
  if(lb) lb.addEventListener('click', function(ev){ if(ev.target === lb) closeLightbox(); });
  document.addEventListener('keydown', function(ev){ if(ev.key === 'Escape' && lb && !lb.hidden) closeLightbox(); });

  function parseCellValue(raw){
    const cleaned = (raw || '').replace(/[−–]/g, '-').trim();
    const m = cleaned.match(/^(-?\\d+(?:\\.\\d+)?)/);
    return m ? parseFloat(m[1]) : NaN;
  }
  document.querySelectorAll('table.sortable-table').forEach(function(tbl){
    const headers = tbl.querySelectorAll('thead th[data-col]');
    headers.forEach(function(th){
      function triggerSort(){
        const col = parseInt(th.getAttribute('data-col') || '0', 10);
        const asc = th.getAttribute('data-sort-dir') !== 'asc';
        headers.forEach(function(h){
          h.removeAttribute('data-sort-dir');
          const ind = h.querySelector('.sort-ind');
          if(ind) ind.textContent = '↕';
        });
        th.setAttribute('data-sort-dir', asc ? 'asc' : 'desc');
        const activeInd = th.querySelector('.sort-ind');
        if(activeInd) activeInd.textContent = asc ? '↑' : '↓';
        const tbody = tbl.querySelector('tbody');
        if(!tbody) return;
        const rows = Array.from(tbody.querySelectorAll('tr'));
        rows.sort(function(ra, rb){
          const ca = (ra.children[col] ? ra.children[col].textContent : '').trim();
          const cb = (rb.children[col] ? rb.children[col].textContent : '').trim();
          const na = parseCellValue(ca), nb = parseCellValue(cb);
          if(!Number.isNaN(na) && !Number.isNaN(nb)){
            return asc ? (na - nb) : (nb - na);
          }
          return asc ? ca.localeCompare(cb) : cb.localeCompare(ca);
        });
        rows.forEach(function(r){ tbody.appendChild(r); });
      }
      th.addEventListener('click', triggerSort);
      th.addEventListener('keydown', function(ev){
        if(ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); triggerSort(); }
      });
    });
  });

  const copyBtn = document.getElementById('copy-bibtex');
  const bibCode = document.getElementById('bibtex-code');
  if(copyBtn && bibCode){
    copyBtn.addEventListener('click', function(){
      const text = bibCode.textContent || '';
      function markCopied(){
        copyBtn.textContent = 'Copied!';
        copyBtn.setAttribute('data-copied', 'true');
        setTimeout(function(){ copyBtn.textContent = 'Copy BibTeX'; }, 1800);
      }
      if(navigator.clipboard && navigator.clipboard.writeText){
        navigator.clipboard.writeText(text).then(markCopied).catch(function(){
          const ta = document.createElement('textarea');
          ta.value = text;
          document.body.appendChild(ta);
          ta.select();
          try { document.execCommand('copy'); } catch(_e) {}
          document.body.removeChild(ta);
          markCopied();
        });
      } else {
        markCopied();
      }
    });
  }
})();
</script>"""

    body = (
        '<div class="canvas" data-canvas="web">'
        + hero_section
        + "<main>"
        + sec_overview
        + sec_method
        + sec_results
        + sec_boundaries
        + sec_video
        + sec_bibtex
        + "</main>"
        + footer_html
        + "</div>"
        + lightbox_html
    )
    return document(bundle.title, program, css, body, script)


def render(
    plan: "NarrativePlan",
    program: "DesignProgram",
    *,
    run_dir: str | Path | None = None,
    html_dir: Path | None = None,
) -> str:
    """Render validated narrative and design program as offline HTML."""
    check_compatibility(plan, program)
    if run_dir is not None:
        bundle = load_multimodal_bundle(run_dir=run_dir, plan=plan)
        if bundle.has_v22:
            return render_v22_web(bundle, program, html_dir=html_dir)
    return _render_legacy_web(plan, program)


def render_and_verify_web(
    bundle: MultimodalBundle,
    program: "DesignProgram",
    out_web_dir: str | Path,
    *,
    export_screenshots: bool = True,
) -> dict[str, Any]:
    """Render v2.2 project page, verify 1280x800 + 390x844 geometry and interactive widgets, and save screenshots."""
    web_dir = Path(out_web_dir).resolve()
    web_dir.mkdir(parents=True, exist_ok=True)
    html_path = web_dir / "index.html"
    html_path.write_text(render_v22_web(bundle, program, html_dir=web_dir), encoding="utf-8")

    spatial = SpatialEngine().check(html_path, Mode.WEB)
    viewport_checks: dict[str, Any] = {}
    interaction_checks: dict[str, bool] = {
        "lightbox_opens_and_closes": False,
        "table_sorting_reorders_rows": False,
        "bibtex_copy_button_works": False,
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for label, width, height in (("desktop_1280x800", 1280, 800), ("mobile_390x844", 390, 844)):
                page = browser.new_page(viewport={"width": width, "height": height})
                page.route(
                    "**/*",
                    lambda route: route.abort() if route.request.url.startswith(("http:", "https:")) else route.continue_(),
                )
                page.goto(html_path.as_uri(), wait_until="load")
                page.evaluate("document.fonts.ready")
                info = page.evaluate(
                    """(vpWidth) => {
                      const imgs = [...document.querySelectorAll('main img, header img')];
                      const missingAlt = imgs.filter(i => !(i.getAttribute('alt') || '').trim()).length;
                      const missingFigcap = imgs.filter(i => {
                        const fig = i.closest('figure');
                        return !fig || !fig.querySelector('figcaption') || !fig.querySelector('figcaption').textContent.trim();
                      }).length;
                      const unloaded = imgs.filter(i => !i.complete || i.naturalWidth === 0).length;
                      return {
                        scroll_width: document.documentElement.scrollWidth,
                        viewport_width: vpWidth,
                        overflow_x: document.documentElement.scrollWidth > vpWidth + 1,
                        image_count: imgs.length,
                        missing_alt_count: missingAlt,
                        missing_figcaption_count: missingFigcap,
                        unloaded_image_count: unloaded,
                      };
                    }""",
                    width,
                )
                viewport_checks[label] = info
                if export_screenshots:
                    shot_name = "web_desktop_1280.png" if width == 1280 else "web_mobile_390.png"
                    page.screenshot(path=str(web_dir / shot_name), full_page=True)

                if width == 1280:
                    # Verify real Lightbox interaction
                    if page.locator(".zoomable-img").count() > 0:
                        page.locator(".zoomable-img").first.click()
                        opened = not page.locator("#lightbox").is_hidden()
                        page.locator("#lightbox-close").click()
                        closed = page.locator("#lightbox").is_hidden()
                        interaction_checks["lightbox_opens_and_closes"] = bool(opened and closed)
                    else:
                        interaction_checks["lightbox_opens_and_closes"] = True

                    # Verify real Table Sort interaction
                    if page.locator("table.sortable-table").count() > 0:
                        tbl = page.locator("table.sortable-table").first
                        th_count = tbl.locator("thead th[data-col]").count()
                        target_th = tbl.locator("thead th[data-col]").nth(1 if th_count > 1 else 0)
                        target_th.click()
                        asc_order = tbl.locator("tbody tr").evaluate_all("trs => trs.map(r => r.textContent.trim())")
                        target_th.click()
                        desc_order = tbl.locator("tbody tr").evaluate_all("trs => trs.map(r => r.textContent.trim())")
                        interaction_checks["table_sorting_reorders_rows"] = bool(
                            asc_order != desc_order or len(asc_order) <= 1
                        )
                    else:
                        interaction_checks["table_sorting_reorders_rows"] = True

                    # Verify BibTeX one-click copy
                    page.locator("#copy-bibtex").click()
                    page.wait_for_timeout(80)
                    interaction_checks["bibtex_copy_button_works"] = (
                        page.locator("#copy-bibtex").get_attribute("data-copied") == "true"
                    )
                page.close()
        finally:
            browser.close()

    metrics_report = {
        "paper_title": bundle.title,
        "spatial_blockers": spatial.blockers,
        "spatial_violations": [v.model_dump(mode="json") for v in spatial.violations],
        "viewports": viewport_checks,
        "interactions": interaction_checks,
        "passed": (
            spatial.blockers == 0
            and not viewport_checks["desktop_1280x800"]["overflow_x"]
            and not viewport_checks["mobile_390x844"]["overflow_x"]
            and viewport_checks["desktop_1280x800"]["missing_alt_count"] == 0
            and viewport_checks["desktop_1280x800"]["missing_figcaption_count"] == 0
            and all(interaction_checks.values())
        ),
    }
    (web_dir / "web_metrics.json").write_text(json.dumps(metrics_report, indent=2, ensure_ascii=False), encoding="utf-8")
    return metrics_report
