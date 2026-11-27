"""Zephylo slide html: Apple Keynote minimalist 2-column editorial slide."""

from typing import TYPE_CHECKING
from zephylo.renderers.common import card, document, heading, evidence_footer, check_compatibility

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan
    from zephylo.contracts.design import DesignProgram


def render(plan: "NarrativePlan", program: "DesignProgram") -> "str":
    """Render the validated narrative and design program as a clean Keynote slide."""
    check_compatibility(plan, program)
    css = """.canvas{width:1280px;height:720px;padding:34px 54px 26px;display:grid;grid-template-rows:80px 1fr 30px;gap:22px;background:#FFFFFF}
    header{display:flex;flex-direction:column;justify-content:center;gap:4px;border-bottom:1px solid #E2E8F0;padding-bottom:10px}
    .eyebrow{font-size:12px;font-weight:700;letter-spacing:0.16em;color:var(--accent)}
    header h1{font-size:28px;line-height:1.16;margin:0;color:#0F172A;letter-spacing:-0.02em;overflow-wrap:anywhere}
    main{display:grid;grid-template-columns:1fr;gap:36px;min-height:0;align-items:start}
    main.split-layout{grid-template-columns:0.74fr 1.26fr}
    main:not(.split-layout) .slide-points{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-content:start}
    main.split-layout .slide-points{display:flex;flex-direction:column;justify-content:flex-start;gap:20px;min-width:0;min-height:0}
    .slide-points .card{background:#FFFFFF;border:0;border-top:1px solid #E5E7EB;padding:12px 0 0;display:flex;flex-direction:column;gap:5px;min-height:0}
    .slide-points .card:first-child{border-top:0;padding-top:0}
    main:not(.split-layout) .slide-points .card:first-child{grid-column:1/-1}
    .slide-points .card h2{font-size:18px;line-height:1.22;color:#0F172A;margin:0;letter-spacing:-0.01em}
    .slide-points .card:first-child h2{font-size:20px}
    .slide-points .card p{font-size:15.5px;line-height:1.45;margin:0;color:#334155}
    .slide-visual{background:#FFFFFF;border:0;padding:0;display:flex;flex-direction:column;justify-content:flex-start;align-items:stretch;gap:12px;min-width:0;min-height:0}
    .slide-kpi{background:#F8FAFC;border-left:4px solid var(--accent);border-radius:8px;padding:10px 18px;display:flex;align-items:baseline;gap:12px}
    .slide-kpi strong{font-size:28px;color:var(--accent);letter-spacing:-0.02em}
    .slide-kpi span{font-size:14px;color:#475569;font-weight:600}
    .slide-visual figure{margin:0;width:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;min-height:0}
    .slide-visual figure img{width:100%;max-height:430px;object-fit:contain;border-radius:8px;background:#FFFFFF}
    .slide-visual figcaption{font-size:13px;line-height:1.38;color:#475569;text-align:center;max-width:96%}
    .cite{font-size:12px;color:#475569;margin-top:2px}
    footer{align-self:end;font-size:12px;color:#475569;border-top:1px solid #E5E7EB;padding-top:6px}"""
    return document(
        plan.title,
        program,
        css,
        '<div class="canvas" data-canvas="slide">'
        + heading(plan)
        + '<main><div class="slide-points">'
        + "".join(card(node) for node in plan.nodes)
        + "</div><!--SLIDE_VISUAL--></main>"
        + evidence_footer(plan)
        + "</div>",
    )
