"""Zephylo web html: publishing components and layer interfaces."""

from typing import TYPE_CHECKING
from html import escape
from zephylo.renderers.common import (
    card,
    document,
    heading,
    evidence_footer,
    check_compatibility,
)

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan
    from zephylo.contracts.design import DesignProgram


def render(plan: "NarrativePlan", program: "DesignProgram") -> "str":
    """Render the validated narrative and design program as offline HTML."""
    check_compatibility(plan, program)
    parts = []
    reader_mode = program.priors.get("web_default_mode") == "reader"
    for node in plan.nodes:
        if node.role == "nucleus":
            parts.append(card(node))
        else:
            parts.append(
                (
                    '<details open class="card" data-spatial="block"><summary>'
                    if reader_mode
                    else '<details class="card" data-spatial="block"><summary>'
                )
                + escape(node.title)
                + "</summary><p>"
                + escape(node.text)
                + '</p><span class="cite">Evidence: '
                + escape(", ".join(node.source_ids))
                + "</span></details>"
            )
    css = """.canvas{width:100%;max-width:1100px;margin:auto;padding:32px}header{padding-bottom:24px}main{display:grid;gap:20px;margin:24px 0}.card p{font-size:18px}
    button{background:var(--accent);color:var(--paper);border:0;padding:12px 20px;font-size:18px;cursor:pointer;margin-top:20px}
    summary{font-size:24px;font-weight:bold;cursor:pointer}details[open] summary{margin-bottom:16px}
    @media(max-width:600px){.canvas{padding:20px}h1{font-size:32px}h2,summary{font-size:23px}footer{overflow-wrap:anywhere}}"""
    breakpoint = int(program.priors.get("mobile_breakpoint_px", 600))
    css = css.replace("max-width:600px", f"max-width:{breakpoint}px")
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
