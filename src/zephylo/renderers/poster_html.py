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
    css = """.canvas{width:2000px;height:1415px;padding:48px 56px;display:grid;grid-template-rows:150px 1fr 62px;gap:32px}
    header h1{font-size:64px}main{display:grid;grid-template-columns:1.12fr 1fr 1fr;gap:36px;min-height:0}
    .column{display:flex;flex-direction:column;min-width:0}.column .card{flex:1}.card h2{font-size:34px}.card p{font-size:24px}
    footer{border-top:2px solid var(--rule);padding-top:14px;align-self:stretch;font-size:18px}.cite{font-size:16px}"""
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
