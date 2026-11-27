"""Zephylo poster html: publishing components and layer interfaces."""

from typing import TYPE_CHECKING
from html import escape
from zephylo.renderers.common import card, document, heading, evidence_footer, check_compatibility

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan
    from zephylo.contracts.design import DesignProgram


def render(plan: "NarrativePlan", program: "DesignProgram") -> "str":
    """Render the validated narrative and design program as offline HTML."""
    check_compatibility(plan, program)
    columns = [[], [], []]
    loads = [0, 0, 0]
    for node in plan.nodes:
        target = min(range(3), key=lambda i: loads[i])
        columns[target].append(card(node))
        loads[target] += node.word_cost
    for column_index, column in enumerate(columns):
        if not column:
            column.append(
                '<section class="card" data-spatial="block"><h2>Source provenance</h2><p>'
                + escape(plan.sources[0].locator)
                + '</p><span class="cite">No additional claims selected for this column.</span></section>'
            )
    css = """.canvas{width:2000px;height:1415px;padding:42px 52px;display:grid;grid-template-rows:138px 1fr 54px;gap:28px;background:#FFFFFF}
    header{display:flex;flex-direction:column;justify-content:center;border-bottom:3px solid var(--accent);padding-bottom:14px}
    header h1{font-size:44px;line-height:1.15;margin:0;overflow-wrap:anywhere}
    main{display:grid;grid-template-columns:1.12fr 1fr 1fr;gap:28px;min-height:0}
    .column{display:flex;flex-direction:column;gap:22px;min-width:0}
    .column .card{flex:1;background:#FAFBFD;border:1px solid var(--rule);border-top:4px solid var(--accent);border-radius:12px;padding:22px 26px;display:flex;flex-direction:column;gap:10px;min-height:0}
    .card h2{font-size:28px;line-height:1.2;color:var(--accent);margin:0}
    .card p{font-size:22px;line-height:1.42;margin:0;color:var(--ink)}
    .card figure{margin:6px 0 0;display:flex;flex-direction:column;align-items:center;gap:6px;min-height:0}
    .card figure img{max-width:100%;max-height:320px;object-fit:contain;border-radius:8px;border:1px solid var(--rule);background:#FFFFFF}
    .card figcaption{font-size:15px;color:var(--muted)}
    footer{border-top:2px solid var(--rule);padding-top:12px;align-self:stretch;font-size:16px;color:var(--muted)}.cite{font-size:15px;color:var(--muted);margin-top:auto}"""
    body = (
        '<div class="canvas" data-canvas="poster">'
        + heading(plan)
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
