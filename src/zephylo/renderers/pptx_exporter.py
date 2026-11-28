"""Native editable PowerPoint (.pptx) exporter from DeckBlueprint via python-pptx.

Produces a widescreen 16:9 (13.333 x 7.5 in) editable presentation containing:
- Native editable titles, takeaways, and bullet textboxes
- Aspect-preserving embedded 3x trimmed paper figures
- Native PowerPoint Table shapes for extracted paper tables
- Native rounded-rectangle programmatic visual cards (process_flow, comparison, stats_callout, etc.)
- Native PowerPoint Speaker Notes on every slide
"""

from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from zephylo.library.result_exhibits import QUANTITY, comparison_chart, table_notes
from zephylo.narrative.talk_contract import BACKGROUND_LABEL
from zephylo.library.arcdeck_themes import ASSETS, CATALOG, ornaments, resolve_appearance
from PIL import Image
from zephylo.narrative.slide_quality import bullet_parts, visible_copy
from zephylo.library.visual_primitives import table_caption

from zephylo.contracts.blueprint import DeckBlueprint, SlideBlueprint
from zephylo.library.visual_primitives import table_excerpt


def _rgb(hex_color: "str", fallback: "tuple[int, int, int]" = (67, 56, 202)) -> "RGBColor":
    """Convert a #RRGGBB hex string into a python-pptx RGBColor."""
    cleaned = hex_color.lstrip("#")
    if len(cleaned) != 6:
        return RGBColor(*fallback)
    try:
        return RGBColor(int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return RGBColor(*fallback)


def _add_picture_fit(
    slide: "Any", img_path: "Path", left: "float", top: "float", max_w: "float", max_h: "float"
) -> "Any":
    """Insert an image into a bounding box while preserving its exact aspect ratio."""
    with Image.open(img_path) as im:
        width, height = im.size
    scale = min(max_w / width, max_h / height)
    draw_w, draw_h = width * scale, height * scale
    return slide.shapes.add_picture(
        str(img_path),
        Inches(left + (max_w - draw_w) / 2),
        Inches(top + (max_h - draw_h) / 2),
        width=Inches(draw_w),
        height=Inches(draw_h),
    )



def _add_result_chart(slide, metrics, accent, bounds=(.65, 1.2, 12, 3.24)):
    data = CategoryChartData()
    data.categories = metrics["labels"]
    data.add_series(metrics["metric"], metrics["values"])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, *(Inches(v) for v in bounds), data).chart
    chart.has_legend = False
    chart.value_axis.minimum_scale = 0
    chart.category_axis.reverse_order = True
    chart.plots[0].has_data_labels = True
    chart.plots[0].data_labels.font.size = Pt(11)
    if all(value.endswith("%") for value in metrics["raw"]):
        chart.plots[0].data_labels.number_format = '0.##"%"'
    for point, own in zip(chart.series[0].points, metrics["own"]):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = accent if own else RGBColor(114, 131, 156)


def _add_bullets(
    slide: "Any",
    takeaway: "str",
    bullets: "list[str]",
    left: "float",
    top: "float",
    width: "float",
    height: "float",
    accent: "RGBColor",
    *,
    body_font: int | None = None,
) -> "None":
    """Add an editable native textbox with takeaway header and bullet points."""
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    if body_font:
        box.name = "LayoutComposer copy"
        tf.margin_left = tf.margin_right = Inches(16 / 96)
        tf.margin_top = Inches(14 / 96)
    first = True
    if takeaway:
        p = tf.paragraphs[0]
        p.text = takeaway
        p.font.size = Pt((body_font + 2) * .75 if body_font else 16)
        p.font.bold = True
        p.font.color.rgb = accent
        p.space_after = Pt(10)
        first = False
    for bullet in (bullets if body_font else bullets[:4]):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        anchor, speech = bullet_parts(bullet)
        p.add_run().text = "• "
        if anchor:
            lead = p.add_run()
            lead.text = anchor + " "
            lead.font.bold = True
            lead.font.color.rgb = accent
        p.add_run().text = speech
        p.font.size = Pt(body_font * .75 if body_font else 14)
        p.font.color.rgb = RGBColor(30, 41, 59)
        p.space_after = Pt(7)


def _add_native_table(
    slide: "Any",
    table_data: "dict[str, Any]",
    left: "float",
    top: "float",
    width: "float",
    height: "float",
    accent: "RGBColor",
) -> "None":
    """Render an editable native PowerPoint Table shape."""
    headers, rows = table_excerpt(table_data)
    if not headers or not rows:
        return
    shape = slide.shapes.add_table(
        len(rows) + 1, len(headers), Inches(left), Inches(top), Inches(width), Inches(height)
    )
    table = shape.table
    table.first_row = False
    table.horz_banding = False
    for row_index, row in enumerate([headers, *rows]):
        for col_index, value in enumerate(row):
            cell = table.cell(row_index, col_index)
            cell.text = visible_copy(str(value))
            cell.fill.solid()
            featured = row[0].casefold().startswith(("ours", "proposed"))
            cell.fill.fore_color.rgb = RGBColor(235, 242, 254) if featured else RGBColor(255, 255, 255)
            props = cell._tc.get_or_add_tcPr()
            for edge in ("lnL", "lnR", "lnT", "lnB"):
                line = OxmlElement(f"a:{edge}")
                if (edge == "lnT" and row_index == 0) or (edge == "lnB" and row_index in (0, len(rows))):
                    line.set("w", "19050" if edge == "lnT" or row_index == len(rows) else "12700")
                    fill = OxmlElement("a:solidFill")
                    ink = OxmlElement("a:srgbClr")
                    ink.set("val", "0F172A")
                    fill.append(ink)
                    line.append(fill)
                else:
                    line.append(OxmlElement("a:noFill"))
                props.insert(len(props) - 1, line)
            for paragraph in cell.text_frame.paragraphs:
                paragraph.font.size = Pt(11 if row_index == 0 else 10.5)
                paragraph.font.bold = row_index == 0
                paragraph.font.color.rgb = RGBColor(15, 23, 42)


def _add_visual_cards(
    slide: "Any",
    bp: "SlideBlueprint",
    left: "float",
    top: "float",
    width: "float",
    height: "float",
    accent: "RGBColor",
    tokens=None,
) -> "None":
    """Draw editable rounded-rectangle visual cards for programmatic visual elements."""
    kind = bp.visual_element
    items = bp.visual_items[:1] if kind in ("banner_quote", "equation_highlight") else bp.visual_items[:4]
    count = len(items)
    gap = .16
    stacked = kind in ("hierarchy", "stacked_list", "pyramid", "funnel")
    process = kind in ("process_flow", "timeline", "cycle")
    matrix = kind in ("matrix", "radial") and count > 2
    for idx, item in enumerate(items):
        x, y = left, top
        w, h = width, height
        if stacked:
            h = (height - gap * (count - 1)) / count
            if kind in ("pyramid", "funnel"):
                level = idx if kind == "pyramid" else count - 1 - idx
                w = width * (.58 + .42 * level / max(1, count - 1))
                x += (width - w) / 2
            y += idx * (h + gap)
        elif matrix:
            w, h = (width - gap) / 2, (height - gap) / 2
            x += idx % 2 * (w + gap)
            y += idx // 2 * (h + gap)
        else:
            separator = .32 if process else gap
            w = (width - separator * (count - 1)) / count
            x += idx * (w + separator)
            if process and idx < count - 1:
                arrow = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x + w + .055),
                                               Inches(top + height / 2 - .09), Inches(.19), Inches(.18))
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = _rgb(tokens["primitive_edge"]) if tokens else accent
                arrow.line.fill.background()
        rect = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
        )
        rect.name = "ArcDeck primitive card"
        rect.fill.solid()
        rect.fill.fore_color.rgb = _rgb(tokens["primitive_card"]) if tokens else RGBColor(248, 250, 252)
        rect.line.color.rgb = _rgb(tokens["primitive_edge"]) if tokens else (
            accent if idx == count - 1 or item.get("tone") == "positive" else RGBColor(203, 213, 225)
        )
        tf = rect.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        metric = bp.visual_element == "stats_callout"
        p0.text = str(item.get("sublabel" if metric else "label", ""))
        p0.font.size = Pt(25 if metric else 12 if stacked or matrix else 17)
        p0.font.bold = True
        p0.font.color.rgb = _rgb(tokens["primitive_ink"]) if tokens else accent
        subtitle = str(item.get("label" if metric else "sublabel", ""))
        if stacked:
            p0.add_run().text = "   " + subtitle
            continue
        p1 = tf.add_paragraph()
        p1.text = subtitle
        p1.font.size = Pt(11 if matrix else 13)
        p1.font.color.rgb = _rgb(tokens["primitive_ink"]) if tokens else RGBColor(51, 65, 85)


def _paint_gradient(parent, start, end, opacity=100, angle=0):
    """Apply an editable DrawingML gradient."""
    for child in list(parent):
        if child.tag in (qn("a:solidFill"), qn("a:noFill"), qn("a:gradFill")):
            parent.remove(child)
    gradient = OxmlElement("a:gradFill")
    stops = OxmlElement("a:gsLst")
    for position, color in ((0, start), (100000, end)):
        stop = OxmlElement("a:gs")
        stop.set("pos", str(position))
        pigment = OxmlElement("a:srgbClr")
        pigment.set("val", color.upper())
        alpha = OxmlElement("a:alpha")
        alpha.set("val", str(opacity * 1000))
        pigment.append(alpha)
        stop.append(pigment)
        stops.append(stop)
    gradient.append(stops)
    line = OxmlElement("a:lin")
    line.set("ang", str(angle))
    line.set("scaled", "1")
    gradient.append(line)
    parent.insert(0, gradient)


def _arc_presentation(appearance):
    """Open the original master package and isolate inherited layout ornamentation."""
    asset = CATALOG["masters"][str(appearance.arcdeck_pptx_template)]
    prs = Presentation(ASSETS / asset["file"])
    for layout in prs.slide_layouts:
        layout._element.set("showMasterSp", "0")
        for shape in list(layout.shapes):
            if not shape.is_placeholder:
                shape._element.getparent().remove(shape._element)
    return prs


def _arc_chrome(slide, appearance, tokens, cover):
    """Draw native shapes using the same protected margin model as HTML."""
    for placeholder in list(slide.placeholders):
        placeholder._element.getparent().remove(placeholder._element)
    slide._element.set("showMasterSp", "0")
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = _rgb(tokens["canvas"])
    if cover:
        props = slide._element.cSld.bg.bgPr
        _paint_gradient(props, tokens["canvas"], tokens["cover_end"], angle=2700000)
    for o in ornaments(appearance.arcdeck_design, tokens, cover):
        shape = slide.shapes.add_shape(MSO_SHAPE.OVAL if o.shape == "ellipse" else MSO_SHAPE.RECTANGLE,
                                      Inches(o.x / 96), Inches(o.y / 96),
                                      Inches(o.width / 96), Inches(o.height / 96))
        shape.name = "ArcDeck perimeter ornament"
        if o.outline:
            shape.fill.background()
            shape.line.color.rgb = _rgb(o.color)
            shape.line.width = Pt(1.5)
            pigment = shape._element.xpath(".//a:ln/a:solidFill/a:srgbClr")[0]
            alpha = OxmlElement("a:alpha")
            alpha.set("val", str(o.opacity * 1000))
            pigment.append(alpha)
        else:
            shape.line.fill.background()
            _paint_gradient(shape._element.spPr, o.color, o.second or o.color, o.opacity)


def _arc_text_style(slide, tokens, first_content, cover):
    """Apply the catalog's text roles to native text and table cells."""
    content = list(slide.shapes)[first_content:]
    for shape in content:
        if shape.has_table:
            for row in shape.table.rows:
                for cell in row.cells:
                    featured = str(cell.fill.fore_color.rgb) != "FFFFFF"
                    cell.fill.fore_color.rgb = _rgb(tokens["table_highlight"] if featured else tokens["card"])
                    for paragraph in cell.text_frame.paragraphs:
                        paragraph.font.name = tokens["body_font"]
                        paragraph.font.color.rgb = _rgb(tokens["ink"])
                    for edge in cell._tc.xpath("./a:tcPr/a:lnT/a:solidFill/a:srgbClr | ./a:tcPr/a:lnB/a:solidFill/a:srgbClr"):
                        edge.set("val", tokens["muted"])
        if not shape.has_text_frame:
            continue
        primitive = shape.name.startswith("ArcDeck primitive")
        for paragraph in shape.text_frame.paragraphs:
            large = shape.name == "LayoutComposer title" or (paragraph.font.size is not None and paragraph.font.size.pt >= 24)
            paragraph.font.name = tokens["head_font"] if large and not primitive else tokens["body_font"]
            if primitive:
                continue
            paragraph.font.color.rgb = _rgb(tokens["muted"] if (cover and not large) or
                                            (paragraph.font.size is not None and paragraph.font.size.pt <= 11)
                                            else tokens["ink"])
            for run in paragraph.runs:
                run.font.name = paragraph.font.name


def _add_composed_body(slide, blueprint, images, chart, accent, tokens, place_picture):
    from zephylo.library.layout_composer import node_segments

    params = blueprint.layout_params

    def inches(box):
        return tuple(value / 96 for value in box)

    _add_bullets(slide, blueprint.takeaway, blueprint.bullets, *inches(params.text_box), accent,
                 body_font=params.body_font)
    if blueprint.table_data and params.asset_boxes:
        x, y, w, h = inches(params.asset_boxes[0])
        caption = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(.34))
        paragraph = caption.text_frame.paragraphs[0]
        paragraph.text = table_caption(blueprint.table_data)
        paragraph.font.size = Pt(11)
        if chart:
            _add_result_chart(slide, chart, accent, (x, y + .34, w, h - .34))
        else:
            _add_native_table(slide, blueprint.table_data, x, y + .34, w, h - .34, accent)
    else:
        for image, box in zip(images, params.asset_boxes):
            place_picture(image, *inches(box))

    ink = _rgb(tokens["primitive_ink"]) if tokens else RGBColor(23, 41, 67)
    fill = _rgb(tokens["primitive_card"]) if tokens else RGBColor(241, 245, 251)
    for item, box in zip(blueprint.visual_items, params.node_boxes):
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, *(Inches(v) for v in inches(box)))
        shape.name = "ArcDeck primitive · LayoutComposer node"
        shape.adjustments[0] = .12
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
        shape.line.color.rgb = RGBColor(123, 135, 152) if item.get("tone") == "negative" else accent
        frame = shape.text_frame
        frame.word_wrap = True
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        frame.margin_left = frame.margin_right = Inches(16 / 96)
        for index, key in enumerate(("label", "sublabel")):
            paragraph = frame.paragraphs[0] if not index else frame.add_paragraph()
            if index:
                for part, marked in node_segments(blueprint.visual_element, item[key]):
                    run = paragraph.add_run()
                    run.text = part
                    run.font.bold = marked
                    if marked:
                        run.font.size = Pt(15.1)
            else:
                paragraph.text = item[key]
            paragraph.font.size = Pt(13.5 if index else 15.75)
            paragraph.font.bold = not index
            paragraph.alignment = PP_ALIGN.LEFT
            paragraph.font.color.rgb = ink
            if not index:
                paragraph.space_after = Pt(6)
    for box in params.connectors:
        x, y, w, h = box
        vertical = h > w
        shape_type = MSO_SHAPE.DOWN_ARROW if vertical else MSO_SHAPE.RIGHT_ARROW
        arrow = slide.shapes.add_shape(shape_type, Inches(x / 96), Inches(y / 96), Inches(w / 96), Inches(h / 96))
        arrow.name = "LayoutComposer connector"
        arrow.fill.solid()
        arrow.fill.fore_color.rgb = accent
        arrow.line.fill.background()


def export_deck_pptx(
    deck: "DeckBlueprint",
    out_pptx: "Path",
    *,
    assets_root: "Path",
    accent_hex: "str" = "#4338CA",
    pptx_template: int | None = None,
) -> "Path":
    """Export a validated DeckBlueprint to a native editable 16:9 .pptx file."""
    appearance = deck.intent.appearance
    if pptx_template is not None:
        from zephylo.contracts.blueprint import ArcDeckAppearance

        choices = appearance.model_dump() if appearance else {}
        appearance = ArcDeckAppearance.model_validate(choices | {"arcdeck_pptx_template": pptx_template})
    prs = _arc_presentation(appearance) if appearance else Presentation()
    prs.slide_width = Inches(40 / 3)
    prs.slide_height = Inches(7.5)
    layouts = {layout.name: layout for layout in prs.slide_layouts}
    blank = layouts["Blank"]
    accent = _rgb(accent_hex)
    total = len(deck.slides)

    for bp in deck.slides:
        cover = bp.template_id == "T19_TitleSection"
        tokens = resolve_appearance(appearance, bp.slide_number, cover) if appearance else None
        layout_name = "Title Slide" if cover else bp.template_id
        slide = prs.slides.add_slide(layouts[layout_name] if appearance else blank)
        if tokens:
            _arc_chrome(slide, appearance, tokens, cover)
            accent = _rgb(tokens["accent"])
        else:
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = RGBColor(246, 248, 252)
            topbar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(.06))
            topbar.fill.solid()
            topbar.fill.fore_color.rgb = accent
            topbar.line.fill.background()
        first_content = len(slide.shapes)
        result_page = bp.archetype in ("results", "ablation")
        chart = comparison_chart(bp.table_data) if result_page else None
        if bp.template_id == "T19_TitleSection":
            bar = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(2.2), Inches(1.1), Inches(0.08)
            )
            bar.fill.solid()
            bar.fill.fore_color.rgb = accent
            bar.line.fill.background()
            tbox = slide.shapes.add_textbox(Inches(0.8), Inches(2.45), Inches(11.7), Inches(1.8))
            tbox.text_frame.word_wrap = True
            p = tbox.text_frame.paragraphs[0]
            p.text = bp.title
            p.font.size = Pt(34)
            p.font.bold = True
            p.font.color.rgb = RGBColor(15, 23, 42)
            if bp.takeaway:
                p2 = tbox.text_frame.add_paragraph()
                p2.text = bp.takeaway
                p2.font.size = Pt(17)
                p2.font.color.rgb = RGBColor(71, 85, 105)
                p2.space_before = Pt(14)
        else:
            closing = bp.slide_number == total and bp.archetype in ("conclusion", "limitations")
            composed = bp.layout_params is not None
            if composed or bp.archetype == "problem" or closing:
                brow = slide.shapes.add_textbox(Inches(52/96 if composed else .65), Inches(20/96 if composed else .15),
                                                Inches(1176/96 if composed else 12), Inches(.2))
                brow.text_frame.margin_top = 0
                if composed:
                    brow.text_frame.margin_left = 0
                paragraph = brow.text_frame.paragraphs[0]
                paragraph.text = ("TAKE-HOME MESSAGES" if closing else BACKGROUND_LABEL.upper()
                                  if bp.archetype == "problem" else bp.archetype.upper())
                paragraph.font.size = Pt(10)
                paragraph.font.bold = True
                paragraph.font.color.rgb = accent
            # Header title + crisp divider line
            title_bounds = (52/96, 30/96, 1176/96, 72/96) if composed else (.65, .35, 12, .73)
            hbox = slide.shapes.add_textbox(*(Inches(value) for value in title_bounds))
            if composed:
                from zephylo.library.layout_composer import title_font_px

                hbox.name = "LayoutComposer title"
                hbox.text_frame.margin_left = hbox.text_frame.margin_right = hbox.text_frame.margin_top = 0
            hbox.text_frame.word_wrap = True
            hp = hbox.text_frame.paragraphs[0]
            cursor = 0
            for match in QUANTITY.finditer(bp.title) if result_page else ():
                hp.add_run().text = bp.title[cursor:match.start()]
                run = hp.add_run()
                run.text = match[0]
                run.font.bold = True
                run.font.color.rgb = accent
                cursor = match.end()
            hp.add_run().text = bp.title[cursor:]
            hp.font.size = Pt(title_font_px(bp.title) * .75 if composed else 24)
            if composed:
                hp.line_spacing = Pt(hp.font.size.pt * 1.06)
                hp.space_before = hp.space_after = Pt(0)
            hp.font.bold = True
            hp.font.color.rgb = RGBColor(15, 23, 42)
            rule_bounds = (52/96, 104/96, 1176/96, 1.6/96) if composed else (.65, 1.12, 12, .03)
            rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(value) for value in rule_bounds))
            if composed:
                rule.name = "LayoutComposer header divider"
            rule.fill.solid()
            rule.fill.fore_color.rgb = accent
            rule.line.fill.background()

            fig_files = [assets_root / rel for rel in bp.figure_paths]
            captions = dict(zip(fig_files, bp.figure_captions))

            def place_picture(image, left, top, width, height):
                """Preserve the figure and its editable caption in the same slot."""
                caption = visible_copy(captions.get(image, ""))
                extra = .48 if caption and (tokens or bp.layout_params) else 0
                picture = _add_picture_fit(slide, image, left, top, width, height - extra)
                if extra:
                    box = slide.shapes.add_textbox(Inches(left), picture.top + picture.height + Inches(.02),
                                                   Inches(width), Inches(extra))
                    box.text_frame.word_wrap = True
                    paragraph = box.text_frame.paragraphs[0]
                    paragraph.text = caption
                    paragraph.font.size = Pt(10)
                    paragraph.font.color.rgb = _rgb(tokens["muted"]) if tokens else RGBColor(49, 66, 95)

            tpl = bp.template_id
            if bp.layout_params:
                _add_composed_body(slide, bp, fig_files, chart, accent, tokens, place_picture)
            elif tpl == "T2_ImageRight" and fig_files:
                _add_bullets(slide, bp.takeaway, bp.bullets, .65, 1.25, 4.68, 5.4, accent)
                place_picture(fig_files[0], 5.63, 1.25, 7.02, 5.4)
            elif tpl == "T3_ImageLeft" and fig_files:
                place_picture(fig_files[0], .65, 1.25, 7.02, 5.4)
                _add_bullets(slide, bp.takeaway, bp.bullets, 7.97, 1.25, 4.68, 5.4, accent)
            elif tpl == "T4_ImageTop":
                text_top = 4.65
                if chart:
                    _add_result_chart(slide, chart, accent)
                    text_top = 4.57
                elif bp.table_data:
                    caption = slide.shapes.add_textbox(Inches(.65), Inches(1.25), Inches(12), Inches(.43))
                    caption.text_frame.word_wrap = True
                    paragraph = caption.text_frame.paragraphs[0]
                    paragraph.text = table_caption(bp.table_data)
                    paragraph.font.size = Pt(11)
                    paragraph.font.color.rgb = RGBColor(49, 66, 95)
                    rows = table_excerpt(bp.table_data)[1]
                    table_height = min(2.69, .37 * (len(rows) + 1))
                    _add_native_table(slide, bp.table_data, .65, 1.8, 12, table_height, accent)
                    text_top = 4.65
                elif fig_files:
                    place_picture(fig_files[0], 0.65, 1.25, 12.0, 3.24)
                _add_bullets(slide, bp.takeaway, bp.bullets, .65, text_top, 12, 6.65 - text_top, accent)
            elif tpl == "T7_2x2_BottomImage" and fig_files:
                _add_bullets(slide, bp.takeaway, bp.bullets[:1], .65, 1.25, 5.75, 2.25, accent)
                _add_bullets(slide, "", bp.bullets[1:], 6.85, 1.25, 5.8, 2.25, accent)
                for idx, image in enumerate(fig_files[:2]):
                    place_picture(image, .65 + idx * 6.2, 3.8, 5.8, 2.8)
            elif tpl == "T8_2x2_AltTextImg" and fig_files:
                _add_bullets(slide, bp.takeaway, bp.bullets[:1], .65, 1.25, 5.75, 2.4, accent)
                place_picture(fig_files[0], 6.85, 1.25, 5.8, 2.4)
                if len(fig_files) > 1:
                    place_picture(fig_files[1], .65, 4.0, 5.8, 2.55)
                _add_bullets(slide, "", bp.bullets[1:], 6.85, 4.0, 5.75, 2.55, accent)
            elif tpl in ("T5_TwoImages2", "T6_2x2_TopImage", "T7_2x2_BottomImage", "T8_2x2_AltTextImg") and fig_files:
                place_picture(fig_files[0], 0.65, 1.25, 5.8, 3.0)
                if len(fig_files) > 1:
                    place_picture(fig_files[1], 6.85, 1.25, 5.8, 3.0)
                if tpl == "T6_2x2_TopImage":
                    _add_bullets(slide, bp.takeaway, bp.bullets[:1], .65, 4.65, 5.75, 2.0, accent)
                    _add_bullets(slide, "", bp.bullets[1:], 6.85, 4.65, 5.8, 2.0, accent)
                else:
                    _add_bullets(slide, bp.takeaway, bp.bullets, .65, 4.65, 12, 2.0, accent)
            elif tpl in ("T11_ImageRight2", "T12_ImageLeft2") and fig_files:
                picture_x, text_x = (6.6, 0.65) if tpl == "T11_ImageRight2" else (0.65, 6.6)
                _add_bullets(slide, bp.takeaway, bp.bullets, text_x, 1.25, 5.8, 5.1, accent)
                for index, image in enumerate(fig_files):
                    place_picture(image, picture_x, 1.25 + 2.6 * index, 6.05, 2.45)
            elif tpl == "T10_3Img_BottomTextTop" and fig_files:
                _add_bullets(slide, bp.takeaway, bp.bullets, 0.65, 1.25, 12, 2.5, accent)
                for index, image in enumerate(fig_files):
                    place_picture(image, 0.65 + 4.05 * index, 4.0, 3.85, 2.65)
            elif tpl == "T9_4Img_2x2Grid" and fig_files:
                for index, image in enumerate(fig_files):
                    place_picture(image, 0.65 + 6.1 * (index % 2),
                                     1.25 + 2.6 * (index // 2), 5.8, 2.45)
            elif tpl == "T14_2Text":
                mid = max(1, len(bp.bullets) // 2)
                _add_bullets(slide, bp.takeaway, bp.bullets[:mid], 0.65, 1.25, 5.75, 3.1, accent)
                _add_bullets(slide, "", bp.bullets[mid:], 6.85, 1.25, 5.8, 3.1, accent)
                _add_visual_cards(slide, bp, 0.65, 4.8, 12.0, 1.85, accent, tokens)
            else:
                _add_bullets(slide, bp.takeaway, bp.bullets, 0.65, 1.25, 12.0, 2.85, accent)
                if bp.table_data:
                    _add_native_table(slide, bp.table_data, 0.65, 4.45, 12.0, 2.2, accent)
                elif fig_files:
                    place_picture(fig_files[0], 0.65, 4.45, 12.0, 2.2)
                else:
                    _add_visual_cards(slide, bp, 0.65, 4.55, 12.0, 2.1, accent, tokens)

        # Crisp footer + native editable Speaker Notes
        fbox = slide.shapes.add_textbox(Inches(0.65), Inches(6.92), Inches(12.0), Inches(0.35))
        fp = fbox.text_frame.paragraphs[0]
        src_txt = " · ".join(s.replace("page_", "p.") for s in bp.source_ids[:5])
        fp.text = f"Sources: {src_txt}    |    {bp.slide_number} / {total}"
        if not tokens:
            fp.text += f" · {bp.template_id}"
        fp.font.size = Pt(10)
        fp.font.color.rgb = RGBColor(100, 116, 139)

        if tokens:
            _arc_text_style(slide, tokens, first_content, cover)

        if bp.speaker_notes:
            notes_slide = slide.notes_slide
            caption = bp.table_data.get("caption", "") if bp.table_data else ""
            evidence = [label for label in [caption, *bp.figure_captions] if label]
            if chart:
                evidence.append("Reference table\n" + table_notes(bp.table_data))
            notes_slide.notes_text_frame.text = "\n\n".join([bp.speaker_notes, *evidence])

    out_path = Path(out_pptx)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path
