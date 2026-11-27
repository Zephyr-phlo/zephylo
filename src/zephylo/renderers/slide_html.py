"""Zephylo slide html: publishing components and layer interfaces."""

from typing import TYPE_CHECKING
from zephylo.renderers.common import card, document, heading, evidence_footer, check_compatibility

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan
    from zephylo.contracts.design import DesignProgram


def render(plan: "NarrativePlan", program: "DesignProgram") -> "str":
    """Render the validated narrative and design program as offline HTML."""
    check_compatibility(plan, program)
    css = """.canvas{width:1280px;height:720px;padding:30px 44px;display:grid;grid-template-rows:88px 1fr 40px;gap:18px;background:#FFFFFF}
    header{display:flex;flex-direction:column;justify-content:center;border-bottom:2px solid var(--accent);padding-bottom:10px}
    header h1{font-size:32px;line-height:1.15;margin:0;overflow-wrap:anywhere}
    main{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px;align-content:start}
    .card{background:#FAFBFD;border:1px solid var(--rule);border-radius:12px;padding:16px 20px;display:flex;flex-direction:column;gap:8px}
    .card:first-child{grid-column:1/-1;background:#FFFFFF;border-left:4px solid var(--accent)}
    .card h2{font-size:22px;line-height:1.25;color:var(--accent);margin:0}
    .card p{font-size:19px;line-height:1.38;margin:0;color:var(--ink)}
    .card figure{margin:4px 0 0;display:flex;flex-direction:column;align-items:center;gap:4px}
    .card figure img{max-width:100%;max-height:200px;object-fit:contain;border-radius:8px;border:1px solid var(--rule);background:#FFFFFF}
    footer{align-self:end;font-size:14px;color:var(--muted);border-top:1px solid var(--rule);padding-top:8px}"""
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
