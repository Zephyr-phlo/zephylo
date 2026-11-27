"""Shared escaped HTML components and offline document styling."""

from typing import TYPE_CHECKING
from html import escape
from zephylo.contracts.design import DesignProgram
from zephylo.contracts.narrative import NarrativePlan
from zephylo.design.program_planner import check_compatibility

if TYPE_CHECKING:
    from zephylo.contracts.narrative import DiscourseNode

BASE_CSS = """
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:Arial,Helvetica,sans-serif}
h1,h2,p{margin:0}h1{font-size:44px;line-height:1.12;letter-spacing:-1.5px}h2{font-size:27px;line-height:1.15}
p{line-height:1.35}header{border-bottom:3px solid var(--accent)}
.card{border-top:2px solid var(--rule);padding:18px 0;min-width:0;overflow-wrap:anywhere}
.card h2{margin-bottom:12px}.cite{display:block;font-size:14px;color:var(--muted);margin-top:10px}
footer{font-size:14px;color:var(--muted)}svg{color:var(--accent)}
"""


def document(title: str, program: DesignProgram, css: str, body: str, script: str = "") -> str:
    """Assemble an offline HTML document using the shared visual foundation."""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'
        + escape(title)
        + "</title><style>"
        + program.palette.css_variables()
        + BASE_CSS
        + css
        + "</style></head><body>"
        + body
        + script
        + "</body></html>"
    )


def card(node: "DiscourseNode", tag: "str" = "section") -> "str":
    """Render one escaped discourse node as a semantic content block."""
    cites = ", ".join(sid.replace("page_", "p.") for sid in node.source_ids)
    return f'<{tag} class="card" data-spatial="block" data-node="{escape(node.id,quote=True)}"><h2>{escape(node.title)}</h2><p>{escape(node.text)}</p><span class="cite">{escape(cites)}</span></{tag}>'


def heading(plan: "NarrativePlan") -> "str":
    """Render the clean Swiss editorial masthead and escaped paper title."""
    return (
        '<header data-spatial="block"><div class="eyebrow">SCIENTIFIC RESEARCH BRIEF</div><h1>'
        + escape(plan.title)
        + "</h1></header>"
    )


def evidence_footer(plan: "NarrativePlan") -> "str":
    """Render concise, traceable source attribution in the footer."""
    parts = []
    for source in plan.sources[:8]:
        label = source.title if source.title and source.title != source.locator else source.id
        parts.append(f"{label} ({source.locator})" if source.locator != label else label)
    return '<footer data-spatial="block">Sources: ' + escape(" · ".join(parts)) + "</footer>"
