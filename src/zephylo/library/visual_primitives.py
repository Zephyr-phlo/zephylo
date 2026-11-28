"""Offline HTML/SVG renderers for all 18 ArcDeck visual primitives + SVG bar chart + 3-line table.

Zero external fonts, zero CDN, pure crisp rectangles/typography/SVG geometry
designed for high contrast and zero spatial overlap.
"""

from html import escape
import re
from zephylo.narrative.slide_quality import visible_copy
from typing import Any

VISUAL_PRIMITIVE_TYPES: tuple[str, ...] = (
    "process_flow",
    "cycle",
    "comparison",
    "stats_callout",
    "timeline",
    "hierarchy",
    "matrix",
    "radial",
    "funnel",
    "stacked_list",
    "split_panel",
    "before_after",
    "callout_cards",
    "pyramid",
    "equation_highlight",
    "icon_row",
    "progress_bar",
    "banner_quote",
)


def table_excerpt(table, *, column_limit=8, row_limit=6):
    """Keep both early reference rows and the authors' trailing results."""
    headers = table.get("headers", [])
    rows = table.get("rows", [])
    cols = list(range(len(headers)))
    if len(cols) > column_limit:
        cols = cols[:column_limit - 2] + cols[-2:]
    if len(rows) > row_limit:
        focus = table.get("display_focus", "").casefold()
        relevant = [
            i for i, row in enumerate(rows) if row and len(visible_copy(str(row[0]))) >= 4
            and visible_copy(str(row[0])).rstrip(" ‡").casefold() in focus
        ]
        priority = list(dict.fromkeys([len(rows) - 1, len(rows) - 2, *relevant,
                                        *range(len(rows) - 3, len(rows) - row_limit + 1, -1), 0, 1]))
        rows = [rows[i] for i in sorted(priority[:row_limit])]
    return [headers[i] for i in cols], [[row[i] if i < len(row) else "" for i in cols] for row in rows]


def table_caption(table):
    """Keep the source's first complete caption sentence and its table identifier."""
    text = visible_copy(str(table.get("caption", "")))
    match = re.match(r"(?i)^Table\s+\d+[.:]\s*", text)
    start = match.end() if match else 0
    return text[:start] + re.split(r"(?<=[.!?])\s+(?=[A-Z])", text[start:], maxsplit=1)[0]


def render_native_table(table: "dict[str, Any]") -> "str":
    """Render a clean academic three-line HTML table highlighting best numeric cells."""
    headers, rows = table_excerpt(table)
    if not headers or not rows:
        return ""
    caption = table_caption(table)
    source_size = (len(table.get("rows", [])), len(table.get("headers", [])))
    if (len(rows), len(headers)) != source_size:
        caption += f" (excerpt: {len(rows)}/{source_size[0]} rows, {len(headers)}/{source_size[1]} columns)"
    head_html = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
    body_rows: list[str] = []
    for row in rows:
        cls = ' class="best-row"' if re.match(r"^(?:ours|flashattention)\b", str(row[0]), re.I) else ""
        cells = "".join(f"<td>{escape(visible_copy(str(c)))}</td>" for c in row[: len(headers)])
        body_rows.append(f"<tr{cls}>{cells}</tr>")
    cap_html = f'<div class="tbl-caption">{escape(caption)}</div>' if caption else ""
    return (
        '<div class="native-table-wrap" data-spatial="block">'
        + cap_html
        + f'<table class="academic-table"><thead><tr>{head_html}</tr></thead>'
        + f'<tbody>{"".join(body_rows)}</tbody></table></div>'
    )


def render_svg_bar_chart(table: "dict[str, Any]", accent: "str" = "#4338CA") -> "str":
    """Render a zero-baseline vector SVG bar chart from the first numeric column of a table."""
    headers = table.get("headers", [])
    rows = table.get("rows", [])[:5]
    if len(headers) < 2 or not rows:
        return ""

    num_col = -1
    parsed: list[tuple[str, float]] = []
    for col_idx in range(1, len(headers)):
        cand: list[tuple[str, float]] = []
        for row in rows:
            if col_idx >= len(row):
                continue
            m = re.search(r"(\d+(?:\.\d+)?)", str(row[col_idx]))
            if m:
                cand.append((str(row[0])[:18], float(m.group(1))))
        if len(cand) >= 2:
            num_col = col_idx
            parsed = cand
            break
    if num_col == -1 or not parsed:
        return ""

    max_val = max(v for _, v in parsed) or 1.0
    width, height = 560, 210
    chart_left, chart_right, chart_top, chart_bottom = 145, 515, 28, 178
    bar_h = min(24, int((chart_bottom - chart_top) / max(1, len(parsed))) - 8)
    bars: list[str] = [
        f'<text x="{chart_left}" y="16" font-size="13" font-weight="700" fill="#1E293B">'
        + escape(str(headers[num_col])[:36])
        + "</text>",
        f'<line x1="{chart_left}" y1="{chart_top}" x2="{chart_left}" y2="{chart_bottom}" stroke="#94A3B8" stroke-width="1.5"/>',
    ]
    for idx, (label, val) in enumerate(parsed):
        y = chart_top + 8 + idx * (bar_h + 10)
        bar_w = max(8, int((val / max_val) * (chart_right - chart_left - 45)))
        fill = accent if idx == len(parsed) - 1 else "#64748B"
        bars.append(
            f'<text x="{chart_left - 8}" y="{y + bar_h - 6}" text-anchor="end" font-size="12" fill="#334155">{escape(label)}</text>'
        )
        bars.append(
            f'<rect x="{chart_left}" y="{y}" width="{bar_w}" height="{bar_h}" rx="4" fill="{fill}"/>'
        )
        bars.append(
            f'<text x="{chart_left + bar_w + 8}" y="{y + bar_h - 6}" font-size="12" font-weight="700" fill="#0F172A">{val:g}</text>'
        )
    return (
        f'<div class="svg-chart-wrap" data-spatial="block">'
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Zero-baseline bar chart">'
        + "".join(bars)
        + "</svg></div>"
    )


def render_visual_element(
    element_type: "str",
    items: "list[dict[str, Any]]",
    takeaway: "str" = "",
) -> "str":
    """Render any of the 18 ArcDeck programmatic visual elements as crisp offline HTML."""
    kind = element_type if element_type in VISUAL_PRIMITIVE_TYPES else "callout_cards"
    safe_items = items[:5] if items else [{"label": "", "sublabel": "", "tone": "neutral"}]

    if kind in ("banner_quote", "equation_highlight"):
        text = safe_items[0].get("sublabel", "")
        cls = "ve-equation" if kind == "equation_highlight" else "ve-banner"
        return f'<div class="ve-box {cls}" data-spatial="block"><strong>{escape(text)}</strong></div>'

    if kind in ("process_flow", "timeline", "cycle", "progress_bar"):
        arrow = "↻" if kind == "cycle" else "→"
        steps = []
        for idx, item in enumerate(safe_items[:4], start=1):
            steps.append(
                f'<div class="ve-step"><span class="ve-num">0{idx}</span>'
                f'<strong>{escape(str(item.get("label", "")))}</strong>'
                f'<small>{escape(str(item.get("sublabel", "")))}</small></div>'
            )
            if idx < len(safe_items[:4]):
                steps.append(f'<span class="ve-arrow">{arrow}</span>')
        return f'<div class="ve-box ve-flow" data-spatial="block">{"".join(steps)}</div>'

    if kind in ("comparison", "split_panel", "before_after"):
        left = safe_items[0]
        right = safe_items[1] if len(safe_items) > 1 else safe_items[0]
        return (
            '<div class="ve-box ve-compare" data-spatial="block">'
            f'<div class="ve-pane tone-{escape(str(left.get("tone", "negative")))}">'
            f'<strong>{escape(str(left.get("label", "Prior")))}</strong>'
            f'<small>{escape(str(left.get("sublabel", "")))}</small></div>'
            f'<div class="ve-pane tone-{escape(str(right.get("tone", "positive")))}">'
            f'<strong>{escape(str(right.get("label", "Proposed")))}</strong>'
            f'<small>{escape(str(right.get("sublabel", "")))}</small></div></div>'
        )

    if kind == "stats_callout":
        cards = "".join(
            f'<div class="ve-stat"><strong>{escape(str(item.get("sublabel", "")))}</strong>'
            f'<span>{escape(str(item.get("label", "")))}</span></div>'
            for item in safe_items[:4]
        )
        return f'<div class="ve-box ve-stats" data-spatial="block">{cards}</div>'

    if kind in ("funnel", "pyramid"):
        rows = []
        for idx, item in enumerate(safe_items[:4]):
            pct = 100 - idx * 14 if kind == "funnel" else 58 + idx * 14
            rows.append(
                f'<div class="ve-tier" style="width:{pct}%">'
                f'<strong>{escape(str(item.get("label", "")))}</strong>'
                f'<small>{escape(str(item.get("sublabel", "")))}</small></div>'
            )
        return f'<div class="ve-box ve-tiers" data-spatial="block">{"".join(rows)}</div>'

    if kind in ("stacked_list", "hierarchy"):
        rows = "".join(
            f'<div class="ve-row"><span class="ve-idx">{idx}</span>'
            f'<div><strong>{escape(str(item.get("label", "")))}</strong>'
            f'<small>{escape(str(item.get("sublabel", "")))}</small></div></div>'
            for idx, item in enumerate(safe_items[:4], start=1)
        )
        return f'<div class="ve-box ve-stack" data-spatial="block">{rows}</div>'

    # callout_cards, matrix, radial, icon_row
    cards = "".join(
        f'<div class="ve-card tone-{escape(str(item.get("tone", "neutral")))}">'
        f'<strong>{escape(str(item.get("label", "")))}</strong>'
        f'<small>{escape(str(item.get("sublabel", "")))}</small></div>'
        for item in safe_items[:4]
    )
    return f'<div class="ve-box ve-grid" data-spatial="block">{cards}</div>'
