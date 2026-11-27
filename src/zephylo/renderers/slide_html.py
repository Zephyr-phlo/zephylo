"""Zephylo slide html: publishing components and layer interfaces."""

from typing import TYPE_CHECKING
from zephylo.renderers.common import card, document, heading, evidence_footer, check_compatibility

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan
    from zephylo.contracts.design import DesignProgram


def render(plan: "NarrativePlan", program: "DesignProgram") -> "str":
    """Render the validated narrative and design program as offline HTML."""
    check_compatibility(plan, program)
    css = """.canvas{width:1280px;height:720px;padding:32px 48px;display:grid;grid-template-rows:104px 1fr 44px;gap:16px}
    main{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;align-content:start}
    .card{padding:12px 0}.card:first-child{grid-column:1/-1}.card h2{font-size:24px}.card p{font-size:22px;line-height:1.25}header h1{font-size:40px}footer{align-self:end}"""
    return document(
        plan.title,
        program,
        css,
        '<div class="canvas" data-canvas="slide">'
        + heading(plan)
        + "<main>"
        + "".join(card(node) for node in plan.nodes)
        + "</main>"
        + evidence_footer(plan)
        + "</div>",
    )
