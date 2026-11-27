"""Zephylo poster html: Swiss Editorial 3-column academic poster with KPI strip."""

import re
from typing import TYPE_CHECKING
from html import escape
from zephylo.renderers.common import card, document, heading, evidence_footer, check_compatibility

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan
    from zephylo.contracts.design import DesignProgram


def _extract_kpis(plan: "NarrativePlan") -> "list[tuple[str, str]]":
    """Extract up to 3 distinct, grounded quantitative highlights across nodes."""
    kpis: list[tuple[str, str]] = []
    seen_labels: set[str] = set()
    delta_pat = re.compile(
        r"(?:from\s+)?(\d+(?:\.\d+)?)\s*(?:GB|ms|%|×|x)?\s*(?:to|→|-)\s*(\d+(?:\.\d+)?\s*(?:GB|ms|%|×|x|TB/s|GFLOPs))\b",
        re.I,
    )
    single_pat = re.compile(
        r"\b(\d+(?:\.\d+)?\s*(?:%|×|x|GB|ms|TB/s|GFLOPs))\b"
    )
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


def render(plan: "NarrativePlan", program: "DesignProgram") -> "str":
    """Render the validated narrative and design program as a Swiss Editorial poster."""
    check_compatibility(plan, program)
    columns: list[list[str]] = [[], [], []]
    loads = [0, 0, 0]
    for node in plan.nodes:
        target = min(range(3), key=lambda i: loads[i])
        columns[target].append(card(node))
        loads[target] += node.word_cost
    for column_index, column in enumerate(columns):
        if not column:
            column.append(
                '<section class="card" data-spatial="block"><h2>Source Provenance</h2><p>'
                + escape(plan.sources[0].locator)
                + '</p><span class="cite">Verified excerpt</span></section>'
            )
    kpis = _extract_kpis(plan)
    kpi_html = (
        '<section class="kpi-strip" data-spatial="block">'
        + "".join(
            '<div class="kpi-item"><strong>'
            + escape(val)
            + "</strong><span>"
            + escape(label)
            + "</span></div>"
            for val, label in kpis
        )
        + "</section>"
        if kpis
        else ""
    )
    rows_css = "108px 92px 1fr 40px" if kpis else "114px 1fr 40px"
    css = f""".canvas{{width:2000px;height:1415px;padding:40px 56px 32px;display:grid;grid-template-rows:{rows_css};gap:22px;background:#FFFFFF}}
    header{{display:flex;flex-direction:column;justify-content:center;gap:4px;border-bottom:3px solid var(--accent);padding-bottom:10px}}
    .eyebrow{{font-size:13px;font-weight:700;letter-spacing:0.16em;color:var(--accent)}}
    header h1{{font-size:40px;line-height:1.12;margin:0;color:#0F172A;letter-spacing:-0.02em;overflow-wrap:anywhere}}
    .kpi-strip{{display:grid;grid-template-columns:repeat({max(1, len(kpis))},minmax(0,1fr));gap:22px;align-items:stretch}}
    .kpi-item{{background:#F8FAFC;border-left:4px solid var(--accent);border-radius:6px;padding:12px 20px;display:flex;flex-direction:column;justify-content:center;gap:3px}}
    .kpi-item strong{{font-size:38px;line-height:1.05;color:var(--accent);letter-spacing:-0.02em}}
    .kpi-item span{{font-size:16px;color:#475569;font-weight:600}}
    main{{display:grid;grid-template-columns:0.92fr 1.36fr 1.06fr;gap:32px;min-height:0;align-items:stretch}}
    .column{{display:flex;flex-direction:column;gap:18px;min-width:0}}
    .column .card{{flex:1;background:#FFFFFF;border:0;border-top:1px solid #CBD5E1;padding:14px 0 4px;display:flex;flex-direction:column;gap:8px;min-height:0}}
    .card.fig-hero{{flex:1.75;background:#FFFFFF;border:0;border-top:3px solid var(--accent);padding:14px 0 6px}}
    .card.fig-secondary{{flex:1.35;background:#FFFFFF;border:0;border-top:1px solid #CBD5E1;padding:14px 0 6px}}
    .card h2{{font-size:26px;line-height:1.2;color:#0F172A;margin:0;letter-spacing:-0.01em}}
    .card.fig-hero h2{{color:var(--accent);font-size:28px}}
    .card p{{font-size:21px;line-height:1.46;margin:0;color:#334155}}
    .card figure{{margin:2px 0 0;flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;min-height:0}}
    .card figure img{{width:100%;max-height:540px;object-fit:contain;border-radius:6px;background:#FFFFFF}}
    .card.fig-secondary figure img{{max-height:400px}}
    .card figcaption{{font-size:14px;line-height:1.35;color:#475569;text-align:center}}
    footer{{border-top:1px solid #E2E8F0;padding-top:8px;align-self:stretch;font-size:13px;color:#475569}}.cite{{font-size:13px;color:#475569;margin-top:4px}}"""
    body = (
        '<div class="canvas" data-canvas="poster">'
        + heading(plan)
        + kpi_html
        + "<main>"
        + "".join(
            '<div class="column" data-column="' + str(column_index) + '">' + "".join(col) + "</div>"
            for column_index, col in enumerate(columns)
        )
        + "</main>"
        + evidence_footer(plan)
        + "</div>"
    )
    return document(plan.title, program, css, body)
