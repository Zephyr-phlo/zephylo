"""Multi-slide HTML deck renderer supporting all 14 ArcDeck templates & 18 primitives."""

from html import escape
import json
from pathlib import Path
from typing import Any

from zephylo.contracts.blueprint import DeckBlueprint, SlideBlueprint
from zephylo.contracts.design import Palette
from zephylo.library.slide_templates import DIALECTS, SLIDE_TEMPLATES
from zephylo.library.visual_primitives import (
    render_native_table,
    render_svg_bar_chart,
    render_visual_element,
)

DECK_CSS = """
*{box-sizing:border-box}
body{margin:0;background:var(--surface,#FFFFFF);color:#0F172A;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
.canvas{width:1280px;height:720px;padding:34px 52px 24px;display:grid;grid-template-rows:84px 1fr 28px;gap:20px;background:var(--surface,#FFFFFF)}
.canvas.tpl-t19{grid-template-rows:1fr 28px;align-items:center}
header{display:flex;flex-direction:column;justify-content:center;gap:4px;border-bottom:var(--header-rule,1px solid #E2E8F0);padding-bottom:10px}
.eyebrow{font-size:12px;font-weight:700;letter-spacing:0.14em;color:var(--accent);text-transform:uppercase}
header h1{font-size:28px;line-height:1.18;margin:0;color:#0F172A;letter-spacing:-0.02em;overflow-wrap:anywhere}
.cover-box{display:flex;flex-direction:column;justify-content:center;gap:18px;max-width:980px;padding:24px 0}
.cover-box h1{font-size:44px;line-height:1.12;margin:0;color:#0F172A;letter-spacing:-0.025em}
.cover-box p{font-size:21px;line-height:1.5;margin:0;color:#334155}
.cover-bar{width:84px;height:5px;background:var(--accent);border-radius:3px}
main{min-height:0;display:grid;gap:26px;align-items:stretch}
.tpl-t1 main{grid-template-columns:1fr;grid-template-rows:auto 1fr}
.tpl-t14 main{grid-template-columns:1fr 1fr}
.tpl-t2 main{grid-template-columns:0.86fr 1.14fr}
.tpl-t3 main{grid-template-columns:1.14fr 0.86fr}
.tpl-t4 main{grid-template-columns:1fr;grid-template-rows:1.18fr 0.82fr}
.tpl-t5 main,.tpl-t6 main,.tpl-t7 main,.tpl-t8 main{grid-template-columns:1fr 1fr;grid-template-rows:1.15fr 0.85fr}
.tpl-t11 main{grid-template-columns:0.9fr 1.1fr}
.tpl-t12 main{grid-template-columns:1.1fr 0.9fr}
.tpl-t10 main{grid-template-columns:1fr;grid-template-rows:auto 1fr}
.tpl-t9 main{grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr}
.takeaway{font-size:18px;font-weight:600;color:var(--accent);margin:0 0 10px;line-height:1.35}
.bullets{margin:0;padding-left:20px;display:flex;flex-direction:column;gap:10px;font-size:16.5px;line-height:1.45;color:#1E293B}
.bullets li{overflow-wrap:anywhere}
.text-pane{display:flex;flex-direction:column;justify-content:flex-start;min-width:0;min-height:0}
.img-pane{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;min-width:0;min-height:0}
.img-stack{display:flex;flex-direction:column;gap:14px;min-width:0;min-height:0}
.img-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(0,1fr));gap:16px;min-width:0;min-height:0}
.img-pane img,.img-stack img,.img-row img{max-width:100%;max-height:390px;object-fit:contain;border-radius:8px;background:#FFFFFF}
.tpl-t4 .img-pane img{max-height:310px}
.tpl-t5 .img-pane img,.tpl-t11 .img-stack img,.tpl-t12 .img-stack img{max-height:210px}
figcaption{font-size:13px;color:#475569;text-align:center;line-height:1.35}
.ve-box{width:100%;min-height:0}
.ve-banner,.ve-equation{background:var(--card-bg,#F8FAFC);border-left:4px solid var(--accent);border-radius:10px;padding:18px 22px;font-size:19px;color:#0F172A;line-height:1.45}
.ve-flow{display:flex;align-items:center;justify-content:space-between;gap:10px}
.ve-step{flex:1;background:var(--card-bg,#F8FAFC);border:1px solid var(--border,#E2E8F0);border-top:3px solid var(--accent);border-radius:10px;padding:14px 16px;display:flex;flex-direction:column;gap:6px}
.ve-num{font-size:12px;font-weight:700;color:var(--accent)}
.ve-step strong{font-size:16px;color:#0F172A}.ve-step small{font-size:13px;color:#475569;line-height:1.35}
.ve-arrow{font-size:20px;font-weight:700;color:var(--accent)}
.ve-compare{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.ve-pane{background:var(--card-bg,#F8FAFC);border:1px solid var(--border,#E2E8F0);border-radius:10px;padding:16px 20px;display:flex;flex-direction:column;gap:8px}
.ve-pane.tone-positive{border-top:4px solid var(--accent)}.ve-pane.tone-negative{border-top:4px solid #64748B}
.ve-pane strong{font-size:17px;color:#0F172A}.ve-pane small{font-size:14px;color:#334155;line-height:1.4}
.ve-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(0,1fr));gap:16px}
.ve-stat{background:var(--card-bg,#F8FAFC);border-top:4px solid var(--accent);border-radius:10px;padding:16px;display:flex;flex-direction:column;gap:4px}
.ve-stat strong{font-size:28px;color:var(--accent)}.ve-stat span{font-size:14px;color:#475569;font-weight:600}
.ve-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.ve-card{background:var(--card-bg,#F8FAFC);border:1px solid var(--border,#E2E8F0);border-left:4px solid var(--accent);border-radius:10px;padding:14px 16px;display:flex;flex-direction:column;gap:5px}
.ve-card strong{font-size:15px;color:#0F172A}.ve-card small{font-size:13px;color:#475569;line-height:1.38}
.ve-stack{display:flex;flex-direction:column;gap:10px}
.ve-row{display:flex;align-items:flex-start;gap:12px;background:var(--card-bg,#F8FAFC);border-radius:8px;padding:10px 14px}
.ve-idx{min-width:24px;height:24px;border-radius:6px;background:var(--accent);color:#FFFFFF;font-size:13px;font-weight:700;display:flex;align-items:center;justify-content:center}
.ve-row strong{display:block;font-size:15px;color:#0F172A}.ve-row small{font-size:13px;color:#475569}
.ve-tiers{display:flex;flex-direction:column;align-items:center;gap:10px}
.ve-tier{background:var(--card-bg,#F8FAFC);border-left:4px solid var(--accent);border-radius:8px;padding:10px 16px;display:flex;justify-content:space-between;gap:12px}
.ve-tier strong{font-size:14px;color:#0F172A}.ve-tier small{font-size:13px;color:#475569}
.native-table-wrap{width:100%;overflow:hidden}
.tbl-caption{font-size:13px;font-weight:600;color:#475569;margin-bottom:6px}
.academic-table{width:100%;border-collapse:collapse;font-size:14px}
.academic-table th{border-top:2px solid #0F172A;border-bottom:1.5px solid #0F172A;padding:7px 10px;text-align:left;color:#0F172A;font-weight:700}
.academic-table td{padding:7px 10px;border-bottom:1px solid #E2E8F0;color:#334155}
.academic-table tr.best-row td{font-weight:700;color:var(--accent);background:#F8FAFC;border-bottom:2px solid #0F172A}
.svg-chart-wrap{width:100%;max-height:220px}
footer{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#475569;border-top:1px solid #E2E8F0;padding-top:6px}
"""


def _render_figure(path: "str", caption: "str", asset_prefix: "str" = "../") -> "str":
    """Render one bound paper figure with clean caption."""
    src = path if path.startswith(("http", "/", "..")) else asset_prefix + path
    cap = f"<figcaption>{escape(caption[:130])}</figcaption>" if caption else ""
    return f'<figure class="img-pane" data-spatial="block"><img src="{escape(src, quote=True)}" alt="{escape(caption[:80], quote=True)}">{cap}</figure>'


def _render_text_pane(slide: "SlideBlueprint", bullets: "list[str] | None" = None) -> "str":
    """Render takeaway + bullets cleanly."""
    items = bullets if bullets is not None else slide.bullets
    takeaway = f'<p class="takeaway">{escape(slide.takeaway)}</p>' if slide.takeaway else ""
    ul = (
        '<ul class="bullets">'
        + "".join(f"<li>{escape(b)}</li>" for b in items[:4])
        + "</ul>"
        if items
        else ""
    )
    return f'<div class="text-pane" data-spatial="block">{takeaway}{ul}</div>'


def render_single_slide(
    slide: "SlideBlueprint",
    total_slides: "int",
    *,
    accent: "str" = "#4338CA",
    dialect_name: "str" = "apple_keynote",
    asset_prefix: "str" = "../",
) -> "str":
    """Render one SlideBlueprint using its exact ArcDeck template ID & ReDeck Dialect."""
    dialect = DIALECTS.get(dialect_name, DIALECTS["apple_keynote"])
    spec = SLIDE_TEMPLATES.get(slide.template_id, SLIDE_TEMPLATES["T1_TextOnly"])
    tpl = spec.template_id
    vars_css = (
        f":root{{--accent:{accent};--surface:{dialect['surface']};"
        f"--card-bg:{dialect['card_bg']};--border:{dialect['border']};"
        f"--header-rule:{dialect['header_rule']}}}"
    )
    sources_str = " · ".join(s.replace("page_", "p.") for s in slide.source_ids[:5]) or "Source grounded"
    footer = (
        f'<footer data-spatial="block"><span>Sources: {escape(sources_str)}</span>'
        f'<span>{slide.slide_number} / {total_slides} · {escape(tpl)}</span></footer>'
    )

    if tpl == "T19_TitleSection":
        body = (
            f'<div class="canvas {spec.css_class}" data-canvas="slide">'
            f'<div class="cover-box" data-spatial="block"><span class="eyebrow">ZEPHYLO v2.0 · SCIENTIFIC DECK</span>'
            f'<div class="cover-bar"></div><h1>{escape(slide.title)}</h1>'
            f'<p>{escape(slide.takeaway)}</p></div>{footer}</div>'
        )
    else:
        header = (
            f'<header data-spatial="block"><span class="eyebrow">{escape(slide.archetype)}</span>'
            f'<h1>{escape(slide.title)}</h1></header>'
        )
        figs = [
            _render_figure(
                path,
                slide.figure_captions[i] if i < len(slide.figure_captions) else "",
                asset_prefix=asset_prefix,
            )
            for i, path in enumerate(slide.figure_paths)
        ]
        table_html = render_native_table(slide.table_data) if slide.table_data else ""
        chart_html = render_svg_bar_chart(slide.table_data, accent=accent) if slide.table_data else ""
        ve_html = (
            render_visual_element(
                slide.visual_element or "callout_cards",
                slide.visual_items,
                takeaway=slide.takeaway,
            )
            if slide.visual_element
            else ""
        )

        if tpl == "T14_2Text":
            mid = max(1, len(slide.bullets) // 2)
            inner = _render_text_pane(slide, slide.bullets[:mid]) + _render_text_pane(
                slide.model_copy(update={"takeaway": ""}), slide.bullets[mid:]
            )
        elif tpl == "T2_ImageRight" and figs:
            inner = _render_text_pane(slide) + figs[0]
        elif tpl == "T3_ImageLeft" and figs:
            inner = figs[0] + _render_text_pane(slide)
        elif tpl == "T4_ImageTop":
            top = (table_html + chart_html) if table_html else (figs[0] if figs else ve_html)
            inner = f"<div>{top}</div>" + _render_text_pane(slide)
        elif tpl in ("T5_TwoImages2", "T6_2x2_TopImage"):
            top_imgs = "".join(figs[:2]) if figs else ve_html
            inner = f'<div class="img-row" style="grid-column:1/-1">{top_imgs}</div>' + (
                f'<div style="grid-column:1/-1">{_render_text_pane(slide)}</div>'
            )
        elif tpl in ("T11_ImageRight2", "T12_ImageLeft2"):
            stack = f'<div class="img-stack">{"".join(figs[:2])}</div>'
            inner = (_render_text_pane(slide) + stack) if tpl == "T11_ImageRight2" else (stack + _render_text_pane(slide))
        elif tpl == "T10_3Img_BottomTextTop":
            inner = _render_text_pane(slide) + f'<div class="img-row">{"".join(figs[:3])}</div>'
        elif tpl == "T9_4Img_2x2Grid":
            inner = "".join(figs[:4])
        else:
            inner = _render_text_pane(slide) + (ve_html or table_html or (figs[0] if figs else ""))

        body = (
            f'<div class="canvas {spec.css_class}" data-canvas="slide">'
            f"{header}<main>{inner}</main>{footer}</div>"
        )

    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(slide.title)}</title><style>{vars_css}{DECK_CSS}</style></head>"
        f"<body>{body}</body></html>"
    )


def render_deck(
    deck: "DeckBlueprint",
    out_dir: "Path",
    *,
    palette: "Palette | None" = None,
) -> "dict[str, Any]":
    """Render all slides in a DeckBlueprint plus an interactive index.html viewer."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    accent = palette.accent if palette else "#4338CA"
    slide_files: list[str] = []
    total = len(deck.slides)

    for slide in deck.slides:
        filename = f"slide_{slide.slide_number:02d}.html"
        html = render_single_slide(
            slide,
            total,
            accent=accent,
            dialect_name=deck.intent.dialect,
            asset_prefix="../",
        )
        (out / filename).write_text(html, encoding="utf-8")
        slide_files.append(filename)

    manifest = [
        {
            "number": s.slide_number,
            "file": f"slide_{s.slide_number:02d}.html",
            "title": s.title,
            "template_id": s.template_id,
            "speaker_notes": s.speaker_notes,
        }
        for s in deck.slides
    ]
    index_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{escape(deck.title)} — Zephylo Deck</title>
<style>
body{{margin:0;background:#F5F5F7;font-family:-apple-system,BlinkMacSystemFont,sans-serif;display:flex;flex-direction:column;height:100vh}}
.bar{{display:flex;align-items:center;justify-content:space-between;padding:10px 20px;background:#FFFFFF;border-bottom:1px solid #E5E5EA;font-size:13px}}
.bar button{{border:1px solid #D2D2D7;background:#FFFFFF;border-radius:999px;padding:6px 14px;cursor:pointer;font-size:12px}}
.stage{{flex:1;display:flex;align-items:center;justify-content:center;padding:16px;min-height:0}}
iframe{{width:1280px;height:720px;max-width:100%;max-height:100%;border:1px solid #E5E5EA;border-radius:12px;background:#FFFFFF;box-shadow:0 12px 32px rgba(0,0,0,0.06)}}
.notes{{padding:12px 24px;background:#FFFFFF;border-top:1px solid #E5E5EA;font-size:13px;color:#334155;line-height:1.5}}
</style></head><body>
<div class="bar"><strong>{escape(deck.title)}</strong><div><button id="prev">← Prev</button> <span id="counter"></span> <button id="next">Next →</button></div></div>
<div class="stage"><iframe id="frame" title="Slide"></iframe></div>
<div class="notes" id="notes"></div>
<script>
const slides={json.dumps(manifest, ensure_ascii=False)};
let idx=0;
function show(n){{idx=Math.max(0,Math.min(slides.length-1,n));document.getElementById('frame').src=slides[idx].file;document.getElementById('counter').textContent=`${{idx+1}} / ${{slides.length}} · ${{slides[idx].template_id}}`;document.getElementById('notes').textContent='Speaker Notes: '+(slides[idx].speaker_notes||'');}}
document.getElementById('prev').onclick=()=>show(idx-1);
document.getElementById('next').onclick=()=>show(idx+1);
document.onkeydown=e=>{{if(e.key==='ArrowLeft')show(idx-1);if(e.key==='ArrowRight')show(idx+1);}};
show(0);
</script></body></html>"""
    (out / "index.html").write_text(index_html, encoding="utf-8")
    (out / "deck_blueprint.json").write_text(deck.model_dump_json(indent=2), encoding="utf-8")
    return {"index": str(out / "index.html"), "slides": slide_files, "count": total}
