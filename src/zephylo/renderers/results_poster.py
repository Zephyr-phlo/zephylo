"""A wide results column with flanking methods and discussion, for A0 posters."""

from html import escape
import json
import re

from zephylo.renderers.common import document
from zephylo.renderers.multimodal_core import (
    clean_pdf_text, render_clean_table_html, strip_markdown_bold, truncate_sentence,
)


def _sections(bundle):
    """Read optional section context from either pipeline's run directory."""
    if not bundle.source_dir:
        return {}
    try:
        legacy = bundle.source_dir / "narrative/sections.json"
        path = bundle.source_dir / "extracted_v3.json"
        if path.is_file():
            paper = json.loads(path.read_text(encoding="utf8"))
            rows = paper.get("sections", []) if isinstance(paper, dict) else []
        else:
            rows = json.loads(legacy.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(rows, list):
        return {}
    sections = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("kind"), str):
            continue
        text = row.get("text") or " ".join(
            p["text"] for p in row.get("paragraphs", []) if isinstance(p, dict) and isinstance(p.get("text"), str))
        if isinstance(text, str):
            sections.setdefault(row["kind"], []).append(clean_pdf_text(text))
    return {kind: " ".join(parts) for kind, parts in sections.items()}


def _ranges(text):
    """Only map explicit ordered triples of percentage gains to three named series."""
    interval = r"(\d{1,3}(?:\.\d+)?)\s*[–-]\s*(\d{1,3}(?:\.\d+)?)%"
    name = r"([A-Za-z][A-Za-z0-9_.-]{0,17})"

    def triple(part):
        return rf"{part},\s*{part},?\s+and\s+{part}"

    pattern = rf"\b(?:increased|improved) by {triple(interval)} in {triple(name)}\b"
    for match in re.finditer(pattern, text, re.I):
        # Keep the scope narrow: don't infer ranges from separate point estimates.
        tail = text[match.end():]
        if not re.match(r"[^.!?]{0,125}\brespectively\b", tail, re.I):
            continue
        fields = match.groups()
        rows = [(fields[i + 6], fields[2*i], fields[2*i + 1]) for i in range(3)]
        if len({r[0] for r in rows}) == 3 and all(float(lo) < float(hi) for _, lo, hi in rows):
            return rows
    return []


def _range_plot(rows):
    """Scaled interval plot, with endpoints printed verbatim."""
    scale = max(100, max(float(r[2]) for r in rows))
    parts = []
    for i, (label, lo, hi) in enumerate(rows):
        x, y = (100 * float(v) / scale for v in (lo, hi))
        parts.append(
            f'<div class="interval"><b>{escape(label)}</b>'
            f'<span class="axis"><i style="left:{x:.3f}%;width:{y-x:.3f}%"></i></span>'
            f'<b>{lo}–{hi}%</b></div>'
        )
    return '<div class="svg-chart-wrap"><h3>Reported gain ranges</h3>' + "".join(parts) + "</div>"


def _select_figures(figures):
    """Reserve the broadest comparison for the center before filling supporting slots."""
    from zephylo.renderers.poster_html import _fig_number_key

    pool = {}
    for f in figures:
        pool.setdefault(_fig_number_key(f), f)

    def pick(pattern, roles=(), wide=False, optional=False):
        def rank(f):
            # A topic in the opening caption sentence is usually the subject,
            # while later sentences often describe secondary panels.
            subject = re.sub(r"^fig(?:ure)?\.?\s*\d+[a-z]?[.:]?\s*", "", f.caption, flags=re.I)
            score = int(bool(re.search(pattern, subject, re.I)))
            if re.search(pattern, subject.split(". ", 1)[0], re.I):
                score = 2
            return (score, f.role in roles,
                    min(f.aspect_ratio, 4) if wide else 0, f.match_score)
        if not pool:
            return None
        fig = max(pool.values(), key=rank)
        if optional and not any(rank(fig)[:2]):
            return None
        return pool.pop(_fig_number_key(fig))

    main = pick(r"performance comparison|comparison of .*methods|benchmark|quantitative|main results",
                ("experiments", "results"), wide=True)
    method = pick(r"architecture|framework|pipeline|schematic drawing of different|workflow", ("method",))
    detail = pick(r"patterns|qualitative|visualization|ablation", ("experiments", "ablation"))
    sample = pick(r"sample|fabricat|photograph|prototype|case study", optional=True)
    intro = pick(r"overview|schematic of|design domain|motivation", ("intro",))
    return intro, method, main, detail, sample


def _sentences(text):
    """Skip citations, fragments and broken OCR numerals in supplemental copy."""
    return [s for s in re.split(r"(?<=[.!?])\s+(?:\d+\.\s+)?(?=[A-Z])", text)
            if 45 <= len(s) <= 180 and s.endswith(".")
            and not re.search(r"\[|et al\.|[0-9]\s+[0-9]|^Figure|^Table", s)]


def _range_highlight(rows, conclusion):
    # Only call out the largest interval when the conclusion confirms its
    # label and both endpoints. Never infer the metric from the numbers alone.
    if not rows:
        return ""
    label, lo, hi = max(rows, key=lambda r: float(r[2]))
    match = re.search(
        rf"Compared to ([^,.]{{1,35}}), (?:the )?([^.!?]{{1,80}}) of {re.escape(label)} is (?:increased|improved) by "
        rf"{re.escape(lo)}%\s*[−–-]\s*{re.escape(hi)}%", conclusion, re.I,
    )
    if not match:
        return ""
    return (f'<div class="thesis-box"><strong>{lo}–{hi}%</strong>'
            f'<p>increase in {escape(match[2])} for {escape(label)} compared with {escape(match[1])}.</p></div>')


def render_results_poster(bundle, program, html_dir, cfg, spec):
    from zephylo.renderers.poster_html import A0_PRINT_CSS, _poster_caption, _poster_takeaways, _text_fingerprint

    sections = _sections(bundle)
    results = sections.get("experiments") or sections.get("results", "")
    beats = [b for b in bundle.beats if b.role in ("experiments", "results", "ablation")]
    facts = [item for b in beats for item in (b.takeaway, *b.bullets)]
    conclusions = _poster_takeaways(bundle)
    closing = sections.get("conclusion", "")
    statements = _sentences(closing)
    findings = [s for s in statements if re.search(r"\b(best|lowest|highest|outperform\w*)\b", s, re.I)]
    ranges = _ranges(results or " ".join(facts))
    intro, method, main, detail, sample = _select_figures(bundle.figures)
    seen = set()

    def paragraph(candidates, limit=170):
        for raw in candidates:
            _, plain = strip_markdown_bold(raw)
            if not plain or re.match(r"^(?:fig(?:ure)?\.?|table)\s*\d", plain, re.I):
                continue
            if plain.rstrip(".") == "The experiments test the proposed approach":
                continue
            text = truncate_sentence(plain, min(limit, cfg.bullet_chars))
            key = _text_fingerprint(text)
            if key and key not in seen:
                seen.add(key)
                return f'<p class="zone-summary">{escape(text)}</p>'
        return ""

    def figure(fig, weight=1):
        if not fig:
            return ""
        cap = _poster_caption(fig, 105)
        # Avoid printing damaged PDF equations or half a subsequent panel label.
        cap = re.sub(r"\s+for \w(?: \w)? = [^()]*\d\s+\d[^()]*", ". ", cap)
        cap = re.sub(r"(?<=\.)\s+\(a\).*?(\s+\(p\. \d+\))?$", r"\1", cap)
        href = escape(bundle.asset_href(fig, html_dir), quote=True)
        return (f'<figure class="poster-fig" style="flex-grow:{weight}">'
                f'<img src="{href}" alt="{escape(cap)}"><figcaption>{escape(cap)}</figcaption></figure>')

    def block(heading, *parts):
        return f"<h2>{heading}</h2>" + "".join(parts) if any(parts) else ""

    def column(i, content):
        return f'<article class="poster-zone" data-column="{i}">{content}</article>'

    sparse = not bundle.figures and not bundle.tables
    background = _sentences(sections.get("intro", "")) if sparse else []
    left = block("Introduction", paragraph([bundle.problem_statement, bundle.one_line_gist]),
                 paragraph(background), figure(intro))
    left += block("Methods", paragraph([bundle.method_summary] + [
        b.takeaway for b in bundle.beats if b.role == "method"] + statements[:1]),
        paragraph(_sentences(sections.get("method", ""))) if sparse else "", figure(method, 1.12))

    table = next((t for t in bundle.tables if t.headers and t.rows), None)
    kpis = [k for k in bundle.kpis if k.label.strip() and k.value.strip()]
    quantitative = next((s for s in conclusions if re.search(r"\d\s*%", s)), "")
    highlight = _range_highlight(ranges, closing)
    if kpis:
        k = kpis[0]
        highlight = (f'<div class="thesis-box"><strong>{escape(k.value)}</strong>'
                     f'<p>{escape(k.label)} {escape(k.context)}</p></div>')
    elif not highlight and quantitative:
        note = paragraph([quantitative], 185)
        if note:
            highlight = f'<div class="thesis-box">{note}</div>'

    summary = ""
    if table:
        summary = render_clean_table_html(table, max_rows=min(4, cfg.table_rows), max_cols=5)
    elif ranges or len(kpis) > 1:
        if ranges:
            headings = ("Design", "Minimum gain", "Maximum gain")
            rows = [(label, lo + "%", hi + "%") for label, lo, hi in ranges]
        else:
            headings = ("Metric", "Value", "Context")
            rows = [(k.label, k.value, k.context) for k in kpis[:3]]
        summary = ('<div class="native-table-wrap"><table><thead><tr>'
                   + "".join(f"<th>{h}</th>" for h in headings) + "</tr></thead><tbody>"
                   + "".join("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
                             for row in rows) + "</tbody></table></div>")

    ordered = sorted(facts, key=lambda s: not bool(re.search(r"\d\s*(?:%|percent|points)", s, re.I)))
    evidence = paragraph(ordered) if not summary else ""
    if not main:
        if evidence:
            evidence = f'<div class="thesis-box">{evidence}</div>'
        observations = _sentences(results)
        evidence += paragraph(observations) + paragraph(observations)
        if not summary:
            steps = _sentences(sections.get("method", ""))
            points = [paragraph(steps) for _ in range(3)]
            if any(points):
                evidence += '<h2>Method details</h2><div class="method-flow">' + "".join(
                    f'<div>{point}</div>' for point in points if point) + "</div>"
    chart = _range_plot(ranges) if ranges else ""
    lower = figure(detail) + chart
    if detail and chart:
        lower = f'<div class="pair">{lower}</div>'
    if main and detail and not chart and max(main.aspect_ratio, detail.aspect_ratio) < 1.05:
        # Two portrait plots each get the full remaining height, with separate captions.
        plots = '<div class="pair">' + figure(main) + figure(detail) + "</div>"
        center = block("Results", summary, evidence, plots)
    else:
        center = block("Results", summary, evidence, figure(main, 1.1), lower)
    if not center:
        center = block("Key findings", paragraph(conclusions + [bundle.core_thesis, bundle.one_line_gist]))
    discussion = paragraph(findings + bundle.limitations + _sentences(results) + facts)
    # With no supporting exhibit, use the available space for a second scope condition.
    extra = paragraph(_sentences(results)) if sparse else ""
    if not sample and not sparse and cfg.body_px >= 17 and len(bundle.limitations) > 1:
        extra = paragraph(bundle.limitations)
    right = block("Discussion", highlight, discussion, extra)
    right += block("Supporting evidence", figure(sample))
    takeaways = findings + conclusions + statements + bundle.limitations
    third_point = not sample and not sparse and cfg.body_px >= 17 and len(conclusions) >= 3
    right += block("Conclusions", paragraph(takeaways), paragraph(takeaways),
                   paragraph(conclusions) if third_point else "")
    if not right:
        right = block("Summary", paragraph([bundle.one_line_gist, bundle.core_thesis] + bundle.contributions))

    authors = [a for a in bundle.authors if not re.match(r"^(received|revised|accepted|available online)\b", a, re.I)]
    author_line = f'<p class="authors">{escape(", ".join(authors[:8]))}</p>' if authors else ""
    aff = escape(" · ".join(bundle.affiliations[:2]))
    affiliation_line = f"<p>{aff}</p>" if aff else ""
    title = f'<header><h1>{escape(bundle.title)}</h1>{author_line}{affiliation_line}</header>'
    sources = {f.source_id for f in (intro, method, main, detail, sample, table) if f and f.source_id}
    pages = sorted({s.replace("page_", "p. ") for s in sources or bundle.source_ids[:8]},
                   key=lambda s: (len(s), s))
    footer = f'<footer><span>{escape(bundle.venue)}</span><span>{escape(" · ".join(pages))}</span></footer>'
    body = ('<div class="canvas" data-canvas="poster" data-template="results_focus">' + title
            + "<main>" + column(0, left) + column(1, center) + column(2, right) + "</main>" + footer + "</div>")
    css = f"""
    :root {{
      --cols:{spec.col_weights}; --navy:{spec.banner_ink}; --line:{spec.border_tint};
      --body:{cfg.body_px * (1.24 if bundle.figures else 1.44):.2f}px;
      --heading:{cfg.h2_px * 1.24:.2f}px; --gap:{cfg.grid_gap}px;
      --title:{max(31, min(52, 7400 / max(len(bundle.title), 1))) * cfg.h2_px / 22:.2f}px;
      --lh:{cfg.line_height:.2f}; --wash:{spec.surface_alt_bg}; --blue:{spec.accent};
    }}
    """
    return document(bundle.title, program, css + STYLE + A0_PRINT_CSS, body)


STYLE = """
.canvas{width:2000px;height:1415px;display:grid;grid-template-rows:auto 1fr 30px;gap:19px;
  padding:0 44px 20px;background:linear-gradient(#d7e7f6,white 230px);background-color:white;
  border-top:12px solid var(--navy);color:#142f49;overflow-wrap:anywhere}
header{text-align:center;border:0;padding-top:19px}
h1{font:bold var(--title)/1.06 Georgia,serif;color:var(--navy);text-wrap:balance;letter-spacing:-1px}
header p{font:italic 21px/1.2 Georgia,serif;margin-top:6px;text-wrap:balance}
header .authors{font:bold 26px/1.2 Arial,sans-serif;margin-top:13px}
main{display:grid;grid-template-columns:var(--cols);gap:25px;min-height:0}
article{display:flex;flex-direction:column;min-width:0;min-height:0;gap:var(--gap);
  padding:22px 24px;border:2px solid var(--line);border-radius:34px}
article>h2:not(:first-child){margin-top:auto}
article:not(:has(figure))>p:not(:last-child){margin-bottom:auto}
article:nth-child(2){border:3px solid var(--blue);padding:22px 28px}
h2{display:flex;align-items:center;gap:14px;letter-spacing:1.4px;text-transform:uppercase;
  font:bold var(--heading)/1.1 Georgia,serif;text-align:center;color:var(--navy)}
h2:before,h2:after{content:"";height:2px;flex:1;background:#95b2cd}
p{font-size:var(--body);line-height:var(--lh)}
figure,.pair{display:flex;flex:1 1 0;min-height:0;min-width:0;margin:0;gap:10px}
figure{flex-direction:column}
figure img{width:100%;flex:1 1 0;min-height:0;object-fit:contain}
figcaption,.tbl-caption{font-size:19px;line-height:1.25;color:#345064}
figcaption{min-height:min-content}
.pair{gap:20px;align-items:stretch;border-top:1px solid #9fb9cd;padding-top:14px}
.thesis-box{padding:18px 20px;background:var(--wash);border-left:6px solid #007970;color:#005b58}
.thesis-box strong{display:block;font:bold 44px/1.05 Georgia,serif;margin-bottom:10px}
.thesis-box p{font-weight:bold}
.method-flow{display:grid;gap:25px}
.method-flow>div{position:relative;background:#eff5fc;padding:24px;border-left:5px solid var(--blue)}
.method-flow>div+div:before{content:"";position:absolute;top:-25px;left:32px;height:25px;border-left:3px solid var(--blue)}
table{width:100%;font-size:21px;text-align:center;border-collapse:collapse;table-layout:fixed}
th{background:var(--blue);color:white}th,td{padding:9px 6px}td{border-bottom:1px solid #c1d5e1}
tr:nth-child(even){background:#eff5fc}tbody tr:last-child{background:var(--wash);font-weight:bold;color:#005b58}
.tbl-caption{margin-bottom:9px}
.svg-chart-wrap{flex:1;align-self:center;font-size:19px}
h3{font:bold 25px Georgia,serif;margin:0 0 20px;text-align:center}
.interval{display:grid;grid-template-columns:1fr 1.5fr 1fr;align-items:center;gap:10px;padding:16px 0;color:#165681}
.interval:last-child{color:#006a61}
.axis{position:relative;height:2px;background:#d3e0e9}
.axis i{position:absolute;top:-3px;height:8px;border-radius:5px;background:currentColor}
footer{display:flex;justify-content:space-between;align-items:center;gap:20px;color:#345064;font-size:18px}
"""
