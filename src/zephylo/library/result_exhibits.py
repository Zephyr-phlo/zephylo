"""Shared render data for honest, editable main-result comparisons."""

from html import escape
import re

from zephylo.narrative.slide_quality import visible_issues, words

QUANTITY = re.compile(r"(?<!\w)\d+(?:\.\d+)?\s*(?:%|[×x](?!\w)|ms\b|s\b|GB\b|points?\b)|(?<!\w)\d+\.\d+(?!\w)", re.I)
NUMBER_CELL = re.compile(r"(\d+(?:\.\d+)?)\s*(%|ms|s|GB|×)?", re.I)
OWN_ROW = re.compile(r"\bours\b|\bproposed (?:method|model|approach)\b|^proposed$", re.I)


def comparison_chart(table):
    """Chart only complete, scalar, same-unit comparisons with identified author rows."""
    if not table:
        return None
    headers, rows = table.get("headers", []), table.get("rows", [])
    if not 2 <= len(rows) <= 8 or not all(row and row[0] for row in rows):
        return None
    labels = [row[0].strip() for row in rows]
    own = [bool(OWN_ROW.search(label)) for label in labels]
    if len(set(labels)) != len(labels) or not any(own) or all(own):
        return None
    focus = set(words(table.get("display_focus", "")))
    allowed = []
    for index, metric in enumerate(headers[1:], start=1):
        if not metric or not all(len(row) > index for row in rows):
            continue
        values = [NUMBER_CELL.fullmatch(row[index].strip()) for row in rows]
        if not all(values) or len({value[2] for value in values}) != 1:
            continue
        scalars = [float(value[1]) for value in values]
        if max(scalars) <= 0:
            continue
        allowed.append((len(set(words(metric)) & focus), metric, scalars, [row[index].strip() for row in rows]))
    if not allowed:
        return None
    _, metric, scalars, raw = max(allowed, key=lambda item: item[0])
    return {"metric": metric, "labels": labels, "values": scalars, "raw": raw, "own": own}



def quantitative_title(title, takeaway, table):
    if QUANTITY.search(title):
        return title
    candidate = takeaway.rstrip(".")
    if QUANTITY.search(candidate) and len(candidate) <= 110 and not visible_issues(candidate, "", []):
        return candidate
    chart = comparison_chart(table)
    if chart:
        author, baseline = chart["own"].index(True), chart["own"].index(False)
        candidate = (f'{chart["labels"][author]} records {chart["raw"][author]} vs '
                     f'{chart["raw"][baseline]} for {chart["labels"][baseline]} on {chart["metric"]}')
        if len(candidate) <= 110 and not visible_issues(candidate, "", []):
            return candidate
    return title


def table_notes(table):
    rows = [table["headers"], *table["rows"]]
    return "\n".join([table.get("caption", "Comparison table"), *[" | ".join(row) for row in rows]])


def comparison_svg(chart, caption):
    row_height = 34
    height = 53 + len(chart["labels"]) * row_height
    bar_start = 350
    bar_span = 640
    maximum = max(chart["values"])
    marks = [f'<text x="{bar_start}" y="19" font-size="17" font-weight="700">{escape(chart["metric"])}</text>',
             f'<path d="M{bar_start} 30V{height - 16}" stroke="#64748b"/>',
             f'<text x="{bar_start}" y="{height - 2}" font-size="14">0</text>']
    for idx, (label, value, raw, own) in enumerate(zip(chart["labels"], chart["values"], chart["raw"], chart["own"])):
        top = 33 + idx * row_height
        bar = bar_span * value / maximum
        color = "var(--arc-accent,var(--accent))" if own else "#72839c"
        marks += [
            f'<text x="{bar_start - 10}" y="{top + 16}" text-anchor="end" font-size="16">{escape(label)}</text>',
            f'<rect class="{"author-bar" if own else "baseline-bar"}" x="{bar_start}" y="{top}" width="{bar:.3f}" height="20" fill="{color}"/>',
            f'<text x="{bar_start + bar + 10:.3f}" y="{top + 16}" font-size="16">{escape(raw)}</text>',
        ]
    return (
        '<figure class="result-chart" data-result-chart data-spatial="block">'
        f'<svg viewBox="0 0 1150 {height}" role="img" aria-label="Result comparison with zero baseline">'
        + "".join(marks) + f"</svg><figcaption>{escape(caption)}</figcaption></figure>"
    )
