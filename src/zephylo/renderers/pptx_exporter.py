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
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

from zephylo.contracts.blueprint import DeckBlueprint, SlideBlueprint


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
) -> "None":
    """Insert an image into a bounding box while preserving its exact aspect ratio."""
    if not img_path.is_file():
        return
    try:
        from PIL import Image

        with Image.open(img_path) as im:
            w_px, h_px = im.size
        ratio = w_px / max(1, h_px)
        if max_w / max(0.1, max_h) > ratio:
            draw_h = max_h
            draw_w = max_h * ratio
        else:
            draw_w = max_w
            draw_h = max_w / max(0.1, ratio)
        offset_x = left + (max_w - draw_w) / 2
        offset_y = top + (max_h - draw_h) / 2
        slide.shapes.add_picture(
            str(img_path),
            Inches(offset_x),
            Inches(offset_y),
            width=Inches(draw_w),
            height=Inches(draw_h),
        )
    except Exception:
        slide.shapes.add_picture(str(img_path), Inches(left), Inches(top), width=Inches(max_w))


def _add_bullets(
    slide: "Any",
    takeaway: "str",
    bullets: "list[str]",
    left: "float",
    top: "float",
    width: "float",
    height: "float",
    accent: "RGBColor",
) -> "None":
    """Add an editable native textbox with takeaway header and bullet points."""
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    first = True
    if takeaway:
        p = tf.paragraphs[0]
        p.text = takeaway
        p.font.size = Pt(16)
        p.font.bold = True
        p.font.color.rgb = accent
        p.space_after = Pt(10)
        first = False
    for bullet in bullets[:4]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = "• " + bullet
        p.font.size = Pt(14)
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
    headers = table_data.get("headers", [])[:6]
    rows = table_data.get("rows", [])[:5]
    if not headers or not rows:
        return
    shape = slide.shapes.add_table(
        len(rows) + 1, len(headers), Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tbl = shape.table
    for c_idx, head in enumerate(headers):
        cell = tbl.cell(0, c_idx)
        cell.text = str(head)[:40]
        cell.fill.solid()
        cell.fill.fore_color.rgb = accent
        for p in cell.text_frame.paragraphs:
            p.font.size = Pt(11)
            p.font.bold = True
            p.font.color.rgb = RGBColor(255, 255, 255)
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row[: len(headers)]):
            cell = tbl.cell(r_idx, c_idx)
            cell.text = str(val)[:40]
            for p in cell.text_frame.paragraphs:
                p.font.size = Pt(10.5)
                p.font.color.rgb = RGBColor(15, 23, 42)


def _add_visual_cards(
    slide: "Any",
    bp: "SlideBlueprint",
    left: "float",
    top: "float",
    width: "float",
    height: "float",
    accent: "RGBColor",
) -> "None":
    """Draw editable rounded-rectangle visual cards for programmatic visual elements."""
    items = bp.visual_items[:4] if bp.visual_items else [{"label": bp.archetype.title(), "sublabel": bp.takeaway[:80]}]
    count = len(items)
    gap = 0.2
    card_w = (width - gap * (count - 1)) / max(1, count)
    for idx, item in enumerate(items):
        x = left + idx * (card_w + gap)
        rect = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(top), Inches(card_w), Inches(height)
        )
        rect.fill.solid()
        rect.fill.fore_color.rgb = RGBColor(248, 250, 252)
        rect.line.color.rgb = accent if idx == count - 1 or item.get("tone") == "positive" else RGBColor(203, 213, 225)
        tf = rect.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = str(item.get("label", ""))[:36]
        p0.font.size = Pt(13)
        p0.font.bold = True
        p0.font.color.rgb = accent
        p1 = tf.add_paragraph()
        p1.text = str(item.get("sublabel", ""))[:85]
        p1.font.size = Pt(11)
        p1.font.color.rgb = RGBColor(51, 65, 85)


def export_deck_pptx(
    deck: "DeckBlueprint",
    out_pptx: "Path",
    *,
    assets_root: "Path",
    accent_hex: "str" = "#4338CA",
) -> "Path":
    """Export a validated DeckBlueprint to a native editable 16:9 .pptx file."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    accent = _rgb(accent_hex)
    total = len(deck.slides)

    for bp in deck.slides:
        slide = prs.slides.add_slide(blank)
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
            # Header title + crisp divider line
            hbox = slide.shapes.add_textbox(Inches(0.65), Inches(0.35), Inches(12.0), Inches(0.85))
            hbox.text_frame.word_wrap = True
            hp = hbox.text_frame.paragraphs[0]
            hp.text = bp.title
            hp.font.size = Pt(24)
            hp.font.bold = True
            hp.font.color.rgb = RGBColor(15, 23, 42)
            rule = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(1.22), Inches(12.0), Inches(0.03)
            )
            rule.fill.solid()
            rule.fill.fore_color.rgb = accent
            rule.line.fill.background()

            fig_files = [assets_root / rel for rel in bp.figure_paths]
            tpl = bp.template_id
            if tpl == "T2_ImageRight" and fig_files:
                _add_bullets(slide, bp.takeaway, bp.bullets, 0.65, 1.45, 5.5, 5.1, accent)
                _add_picture_fit(slide, fig_files[0], 6.45, 1.45, 6.2, 5.1)
            elif tpl == "T3_ImageLeft" and fig_files:
                _add_picture_fit(slide, fig_files[0], 0.65, 1.45, 6.2, 5.1)
                _add_bullets(slide, bp.takeaway, bp.bullets, 7.1, 1.45, 5.55, 5.1, accent)
            elif tpl == "T4_ImageTop":
                if bp.table_data:
                    _add_native_table(slide, bp.table_data, 0.65, 1.45, 12.0, 2.7, accent)
                elif fig_files:
                    _add_picture_fit(slide, fig_files[0], 0.65, 1.45, 12.0, 3.0)
                _add_bullets(slide, bp.takeaway, bp.bullets, 0.65, 4.65, 12.0, 2.0, accent)
            elif tpl in ("T5_TwoImages2", "T6_2x2_TopImage") and fig_files:
                _add_picture_fit(slide, fig_files[0], 0.65, 1.45, 5.8, 3.0)
                if len(fig_files) > 1:
                    _add_picture_fit(slide, fig_files[1], 6.85, 1.45, 5.8, 3.0)
                _add_bullets(slide, bp.takeaway, bp.bullets, 0.65, 4.65, 12.0, 2.0, accent)
            elif tpl == "T14_2Text":
                mid = max(1, len(bp.bullets) // 2)
                _add_bullets(slide, bp.takeaway, bp.bullets[:mid], 0.65, 1.45, 5.75, 3.1, accent)
                _add_bullets(slide, "", bp.bullets[mid:], 6.85, 1.45, 5.8, 3.1, accent)
                _add_visual_cards(slide, bp, 0.65, 4.8, 12.0, 1.85, accent)
            else:
                _add_bullets(slide, bp.takeaway, bp.bullets, 0.65, 1.45, 12.0, 2.85, accent)
                if bp.table_data:
                    _add_native_table(slide, bp.table_data, 0.65, 4.45, 12.0, 2.2, accent)
                elif fig_files:
                    _add_picture_fit(slide, fig_files[0], 0.65, 4.45, 12.0, 2.2)
                else:
                    _add_visual_cards(slide, bp, 0.65, 4.55, 12.0, 2.1, accent)

        # Crisp footer + native editable Speaker Notes
        fbox = slide.shapes.add_textbox(Inches(0.65), Inches(6.92), Inches(12.0), Inches(0.35))
        fp = fbox.text_frame.paragraphs[0]
        src_txt = " · ".join(s.replace("page_", "p.") for s in bp.source_ids[:5])
        fp.text = f"Sources: {src_txt}    |    {bp.slide_number} / {total} · {bp.template_id}"
        fp.font.size = Pt(10)
        fp.font.color.rgb = RGBColor(100, 116, 139)

        if bp.speaker_notes:
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = bp.speaker_notes

    out_path = Path(out_pptx)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path
