"""Multi-slide HTML deck renderer supporting all 14 ArcDeck templates & 18 primitives."""

from html import escape
from zephylo.library.result_exhibits import QUANTITY, comparison_chart, comparison_svg, table_notes
from zephylo.narrative.talk_contract import BACKGROUND_LABEL
from zephylo.library.arcdeck_themes import ornaments, resolve_appearance
from zephylo.narrative.slide_quality import bullet_parts, visible_copy
import json
from pathlib import Path
from typing import Any

from zephylo.contracts.blueprint import DeckBlueprint, SlideBlueprint
from zephylo.contracts.design import Palette
from zephylo.library.slide_templates import DIALECTS, SLIDE_TEMPLATES
from zephylo.library.visual_primitives import (
    render_native_table, table_caption,
    render_visual_element,
)

DECK_CSS = """
*{box-sizing:border-box}
body{margin:0;background:var(--surface,#FFFFFF);color:#0F172A;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
.canvas{width:1280px;height:720px;padding:34px 52px 24px;display:grid;grid-template-rows:72px 1fr 28px;gap:12px;background:var(--surface,#FFFFFF)}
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
.tpl-t14 main{grid-template-columns:1fr 1fr;grid-template-rows:auto 1fr}.tpl-t14 .ve-box{grid-column:1/-1}
.tpl-t2 main{grid-template-columns:minmax(0,2fr) minmax(0,3fr)}
.tpl-t3 main{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}
.tpl-t4 main{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,3fr) minmax(0,2fr);gap:13px}
.top-exhibit{display:flex;min-height:0;flex-direction:column;align-items:stretch}
.top-exhibit>.img-pane,.top-exhibit>.result-chart{min-height:0;flex:1}
.top-exhibit>.result-chart{display:flex;flex-direction:column}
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
.tpl-t2 .img-pane img,.tpl-t3 .img-pane img,.tpl-t4 .img-pane img{width:100%;max-height:none;flex:1}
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
.academic-table td{padding:5px 8px;color:#334155}.academic-table tbody tr:last-child td{border-bottom:2px solid #0F172A}
.academic-table tr.best-row td{font-weight:700;color:var(--accent);background:#F8FAFC;border-bottom:2px solid #0F172A}
.svg-chart-wrap{width:100%;max-height:220px}
.result-chart{margin:0;padding:6px 16px;background:var(--arc-card,#fff);border-radius:12px}
.result-chart svg{width:100%;height:100%;min-height:0;flex:1;fill:var(--arc-ink,#10213a)}
[data-metric-emphasis]{color:var(--arc-accent,var(--accent));font-weight:750}
footer{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#475569;border-top:1px solid #E2E8F0;padding-top:6px}

.canvas{background:#f5f7fb;border-top:6px solid var(--accent);padding-top:24px;padding-bottom:22px}
.canvas.tpl-t19{background:linear-gradient(135deg,#f8faff,#edf1fb)}
header{border-bottom:1px solid #dbe2ee}
header h1{font-size:33px;line-height:1.12}
.text-pane{padding:12px 20px;background:#fff;border:1px solid #e1e7f0;border-radius:14px;align-self:start}
.takeaway{font-size:21px;color:#202e49;margin-bottom:13px}
.bullets{font-size:18px;gap:11px}.bullets strong{color:var(--accent)}
.tpl-t2 .img-pane,.tpl-t3 .img-pane{justify-content:flex-start;align-self:stretch}
figure.img-pane{margin:0;background:#fff;border:1px solid #e0e7f1;border-radius:12px;padding:10px}
.img-pane img{min-height:0;flex:0 1 auto}
.tpl-t2 .img-pane img,.tpl-t3 .img-pane img,.tpl-t4 .img-pane img{width:100%;max-height:none;flex:1}
.tpl-t5 .img-pane img,.tpl-t6 .img-pane img,.tpl-t7 .img-pane img,.tpl-t8 .img-pane img,.tpl-t10 .img-pane img{max-height:207px}
.tpl-t14 main{grid-template-rows:auto auto;align-content:start}
.tpl-t1 main{grid-template-rows:auto auto;align-content:start;gap:28px}
.ve-box{align-self:start}.ve-stat,.ve-card,.ve-step,.ve-pane{box-shadow:0 4px 13px #172c5414}
.ve-stat{padding:25px 24px;background:#eaf0fb;border:1px solid #d9e3f2;border-top:5px solid var(--accent);border-radius:12px}
.ve-stat strong{font-size:36px;line-height:1.12;color:#172d58}
.ve-stat span{font-size:18px;line-height:1.35}
.ve-card,.ve-pane,.ve-step{background:#fff;padding:19px}
.ve-card strong,.ve-pane strong,.ve-step strong{font-size:19px;color:#182f55}
.ve-box :is(small,span){font-size:18px}
.ve-grid{grid-template-columns:repeat(auto-fit,minmax(210px,1fr))}
.native-table-wrap{background:#fff;padding:9px 14px;border:1px solid #e1e7f0;border-radius:10px}
.tbl-caption{text-align:left;font-size:15px}
.academic-table tbody tr.best-row td{background:#edf2fc;color:#182e59}
"""


def _render_figure(path: "str", caption: "str", asset_prefix: "str" = "../") -> "str":
    """Render one bound paper figure with clean caption."""
    src = path if path.startswith(("http", "/", "..")) else asset_prefix + path
    cap = f"<figcaption>{escape(visible_copy(caption))}</figcaption>" if caption else ""
    return f'<figure class="img-pane" data-spatial="block"><img src="{escape(src, quote=True)}" alt="{escape(caption[:80], quote=True)}">{cap}</figure>'


def _styled_bullet(text):
    anchor, speech = bullet_parts(text)
    return (f"<strong>{escape(anchor)}</strong> " if anchor else "") + escape(speech)


def _render_text_pane(slide: "SlideBlueprint", bullets: "list[str] | None" = None) -> "str":
    """Render takeaway + bullets cleanly."""
    items = bullets if bullets is not None else slide.bullets
    takeaway = f'<p class="takeaway">{escape(slide.takeaway)}</p>' if slide.takeaway else ""
    if not items and not takeaway:
        return "<div></div>"
    ul = (
        '<ul class="bullets">'
        + "".join(f"<li>{_styled_bullet(b)}</li>" for b in (items if slide.layout_params else items[:4]))
        + "</ul>"
        if items
        else ""
    )
    return f'<div class="text-pane" data-spatial="block">{takeaway}{ul}</div>'


ARC_CSS = """
.canvas.arcdeck{position:relative;isolation:isolate;border:0;background:var(--arc-canvas);
color:var(--arc-ink);font-family:var(--arc-body),Arial,sans-serif}
.canvas.arcdeck.tpl-t19{background-color:var(--arc-canvas);background-image:linear-gradient(135deg,var(--arc-canvas),var(--arc-cover_end))}
.arcdeck .arc-ornaments{position:absolute;inset:0;z-index:-1;pointer-events:none}
.arcdeck .arc-ornament{position:absolute}
.arcdeck header{border-color:var(--arc-rule)}
.arcdeck header h1,.arcdeck .cover-box h1{font-family:var(--arc-head),Georgia,serif;color:var(--arc-ink)}
:where(.arcdeck) .cover-box h1{max-width:1040px;font-size:52px}
.arcdeck .takeaway,.arcdeck .bullets,.arcdeck .academic-table th,.arcdeck .academic-table td{color:var(--arc-ink)}
.arcdeck .cover-box p,.arcdeck footer,.arcdeck .tbl-caption{color:var(--arc-muted)}
.arcdeck .text-pane,.arcdeck .native-table-wrap{background:var(--arc-card);border-color:var(--arc-rule)}
.arcdeck .academic-table th,.arcdeck .academic-table tbody tr:last-child td{border-color:var(--arc-muted)}
.arcdeck .academic-table tbody tr.best-row td{background:var(--arc-table_highlight);color:var(--arc-ink)}
.arcdeck .ve-box strong,.arcdeck .ve-box small,.arcdeck .ve-stat span,.arcdeck .ve-num{color:var(--arc-primitive_ink)}
.arcdeck .ve-idx{background:var(--arc-primitive_ink);color:var(--arc-primitive_card)}
.arcdeck .ve-stat,.arcdeck .ve-step,.arcdeck .ve-card,.arcdeck .ve-pane,.arcdeck .ve-row,
.arcdeck .ve-tier,.arcdeck .ve-banner,.arcdeck .ve-equation{background:var(--arc-primitive_card);border-color:var(--arc-primitive_edge)}
.arcdeck[data-decoration="5"] .text-pane{background:var(--arc-card-glass);box-shadow:0 7px 22px #1820431a}
.arcdeck .eyebrow,.arcdeck .bullets strong{color:var(--arc-accent)}
"""


def _arc_html(appearance, slide_number, cover):
    """Render the shared corner/edge ornaments behind the content grid."""
    tokens = resolve_appearance(appearance, slide_number, cover)
    styles = []
    for key, value in tokens.items():
        if key != "palette":
            value = f'"{value}"' if key.endswith("_font") else f"#{value}"
            styles.append(f"--arc-{key.removesuffix('_font')}:{value}")
    styles.extend((f"--accent:#{tokens['accent']}", f"--arc-card-glass:#{tokens['card']}EB"))
    shapes = []
    for o in ornaments(appearance.arcdeck_design, tokens, cover):
        color = f"#{o.color}"
        fill = f"linear-gradient(90deg,{color},#{o.second})" if o.second else color
        paint = f"border:2px solid {color}" if o.outline else f"background:{fill}"
        radius = "50%" if o.shape == "ellipse" else "0"
        shapes.append(
            f'<i class="arc-ornament" style="left:{o.x}px;top:{o.y}px;width:{o.width}px;'
            f'height:{o.height}px;opacity:{o.opacity/100};border-radius:{radius};{paint}"></i>'
        )
    metrics = f'data-decoration="{appearance.arcdeck_design}" data-master="{appearance.arcdeck_pptx_template}" data-arc-palette="{tokens["palette"]}"'
    return ":root{" + ";".join(styles) + "}", metrics, '<div class="arc-ornaments" aria-hidden="true">' + "".join(shapes) + '</div>'



COMPOSER_CSS = """
.canvas.composed{position:relative;border-top:0}
.canvas.composed:not(.arcdeck){box-shadow:inset 0 6px var(--accent)}
.canvas.composed main{position:static;display:block;min-height:0}
.composed header{height:85px;margin-top:-4px;padding:0 0 5px;justify-content:flex-start;gap:4px}
.composed header .eyebrow{line-height:11px}
.composed header h1{font-size:var(--composer-title);line-height:1.06}
.composed-slot{position:absolute;left:var(--lx);top:var(--ly);width:var(--lw);height:var(--lh);pointer-events:auto;min-width:0;min-height:0}
.composed .text-pane{width:100%;min-height:0;padding:14px 16px}
.composed .text-pane .bullets{font-size:var(--body-font);gap:9px;line-height:1.24}
.composed .text-pane .takeaway{font-size:calc(var(--body-font) + 2px);margin:0 0 11px;line-height:1.21}
.composed .img-pane,.composed .result-chart{height:100%;min-height:0;display:flex;flex-direction:column;justify-content:flex-start}
.composed .img-pane img,.composed .result-chart svg{height:0;flex:1;width:100%;min-height:0;max-height:none;object-fit:contain}
.composed .native-table-wrap{height:100%;display:flex;flex-direction:column;justify-content:center}
.composed .academic-table th,.composed .academic-table td{padding:4px 8px}
.composer-node{display:flex;flex-direction:column;justify-content:center;gap:8px;padding:12px 16px;border-radius:12px;
color:var(--arc-primitive_ink,#172943);background:var(--arc-primitive_card,#f1f5fb);
border:1px solid var(--arc-primitive_edge,#bdcee3);border-top:4px solid var(--arc-accent,var(--accent))}
.composer-node[data-tone=negative]{border-top-color:#7b8798}
.composer-node strong{font-size:21px;line-height:1.12}
.composer-node span{font-size:18px;line-height:1.17}
.composer-node em{font-size:1.12em;font-style:normal;font-weight:750;color:var(--arc-primitive_ink,#124367)}
.composer-arrow{color:var(--arc-accent,var(--accent));font-weight:700;text-align:center;font-size:20px;line-height:14px}
.composed footer{grid-row:3}
"""


def _layout_slot(box, html, class_name="", attributes=""):
    x, y, w, h = box
    style = f"--lx:{x:.3f}px;--ly:{y:.3f}px;--lw:{w:.3f}px;--lh:{h:.3f}px"
    return f'<div class="composed-slot {class_name}" style="{style}" {attributes}>{html}</div>'


def _composed_inner(slide, figures, table_html):
    from zephylo.library.layout_composer import node_segments

    params = slide.layout_params
    text = _render_text_pane(slide)
    result = [_layout_slot(params.text_box, text, "composer-copy")]
    assets = [table_html] if table_html else figures
    for box, content, source in zip(params.asset_boxes, assets, slide.layout_assets):
        result.append(_layout_slot(box, content, "composer-exhibit",
                                   f'data-exhibit-id="{escape(source["identity"], quote=True)}"'))
    for box, item in zip(params.node_boxes, slide.visual_items):
        label = escape(item["label"])
        detail = "".join(f'<em>{escape(part)}</em>' if marked else escape(part)
                         for part, marked in node_segments(slide.visual_element, item["sublabel"]))
        tone = item.get("tone") if item.get("tone") in ("positive", "negative") else "neutral"
        result.append(_layout_slot(box, f"<strong>{label}</strong><span>{detail}</span>", "composer-node",
                                   f'data-tone="{tone}" data-layout-node data-spatial="block"'))
    result.extend(_layout_slot(box, "↓" if box[3] > box[2] else "→", "composer-arrow",
                               'aria-hidden="true"') for box in params.connectors)
    return "".join(result)

def render_single_slide(
    slide: "SlideBlueprint",
    total_slides: "int",
    *,
    accent: "str" = "#4338CA",
    dialect_name: "str" = "apple_keynote",
    asset_prefix: "str" = "../",
    appearance=None,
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
    style_class, style_data, decorations = "", "", ""
    if appearance:
        arc_vars, style_data, decorations = _arc_html(appearance, slide.slide_number, tpl == "T19_TitleSection")
        vars_css += arc_vars
        style_class = " arcdeck"
    if slide.layout_params:
        from zephylo.library.layout_composer import title_font_px

        style_class += " composed"
        vars_css += (f":root{{--body-font:{slide.layout_params.body_font}px"
                     f";--composer-title:{title_font_px(slide.title):.2f}px}}")
    sources_str = " · ".join(s.replace("page_", "p.") for s in slide.source_ids[:5]) or "Source grounded"
    footer = (
        f'<footer data-spatial="block"><span>Sources: {escape(sources_str)}</span>'
        f'<span>{slide.slide_number} / {total_slides}</span></footer>'
    )

    if tpl == "T19_TitleSection":
        body = (
            f'<div class="canvas {spec.css_class}{style_class}" data-canvas="slide" {style_data}>{decorations}'
            f'<div class="cover-box" data-spatial="block"><span class="eyebrow">RESEARCH PRESENTATION</span>'
            f'<div class="cover-bar"></div><h1>{escape(slide.title)}</h1>'
            f'<p>{escape(slide.takeaway)}</p></div>{footer}</div>'
        )
    else:
        result_page = slide.archetype in ("results", "ablation")
        title_html = escape(slide.title)
        if result_page:
            title_html = QUANTITY.sub(lambda match: f'<span data-metric-emphasis>{match[0]}</span>', title_html)
        eyebrow = ("TAKE-HOME MESSAGES" if slide.slide_number == total_slides and slide.archetype in ("conclusion", "limitations")
                   else BACKGROUND_LABEL.upper() if slide.archetype == "problem" else slide.archetype)
        header = (
            f'<header data-spatial="block"><span class="eyebrow">{escape(eyebrow)}</span>'
            f'<h1>{title_html}</h1></header>'
        )
        figs = [
            _render_figure(
                path,
                slide.figure_captions[i] if i < len(slide.figure_captions) else "",
                asset_prefix=asset_prefix,
            )
            for i, path in enumerate(slide.figure_paths)
        ]
        chart = comparison_chart(slide.table_data) if result_page else None
        table_html = comparison_svg(chart, table_caption(slide.table_data)) if chart else (
            render_native_table(slide.table_data) if slide.table_data else ""
        )
        ve_html = (
            render_visual_element(
                slide.visual_element or "callout_cards",
                slide.visual_items,
                takeaway=slide.takeaway,
            )
            if slide.visual_element and not slide.layout_params
            else ""
        )

        if slide.layout_params:
            inner = _composed_inner(slide, figs, table_html)
        elif tpl == "T14_2Text":
            mid = max(1, len(slide.bullets) // 2)
            inner = _render_text_pane(slide, slide.bullets[:mid]) + _render_text_pane(
                slide.model_copy(update={"takeaway": ""}), slide.bullets[mid:]
            ) + ve_html
        elif tpl == "T2_ImageRight" and figs:
            inner = _render_text_pane(slide) + figs[0]
        elif tpl == "T3_ImageLeft" and figs:
            inner = figs[0] + _render_text_pane(slide)
        elif tpl == "T4_ImageTop":
            top = table_html if table_html else (figs[0] if figs else ve_html)
            inner = f'<div class="top-exhibit">{top}</div>' + _render_text_pane(slide)
        elif tpl in ("T5_TwoImages2", "T6_2x2_TopImage", "T7_2x2_BottomImage"):
            graphic = '<div class="img-row" style="grid-column:1/-1">' + "".join(figs[:2]) + '</div>'
            if tpl == "T5_TwoImages2":
                text = '<div style="grid-column:1/-1">' + _render_text_pane(slide) + '</div>'
            else:
                text = _render_text_pane(slide, slide.bullets[:1]) + _render_text_pane(
                    slide.model_copy(update={"takeaway": ""}), slide.bullets[1:]
                )
            inner = text + graphic if tpl == "T7_2x2_BottomImage" else graphic + text
        elif tpl == "T8_2x2_AltTextImg":
            first = _render_text_pane(slide, slide.bullets[:1])
            other = _render_text_pane(slide.model_copy(update={"takeaway": ""}), slide.bullets[1:])
            inner = first + (figs[0] if figs else "") + (figs[1] if len(figs) > 1 else "") + other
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
            f'<div class="canvas {spec.css_class}{style_class}" data-canvas="slide" {style_data}>{decorations}'
            f"{header}<main>{inner}</main>{footer}</div>"
        )

    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(slide.title)}</title><style>{vars_css}{DECK_CSS}{ARC_CSS if appearance else ""}{COMPOSER_CSS if slide.layout_params else ""}</style></head>"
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
            appearance=deck.intent.appearance,
        )
        (out / filename).write_text(html, encoding="utf-8")
        slide_files.append(filename)

    manifest = [
        {
            "number": s.slide_number,
            "file": f"slide_{s.slide_number:02d}.html",
            "title": s.title,
            "template_id": s.template_id,
            "speaker_notes": s.speaker_notes + (
                "\n\nReference table\n" + table_notes(s.table_data)
                if s.archetype in ("results", "ablation") and comparison_chart(s.table_data) else ""
            ),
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
