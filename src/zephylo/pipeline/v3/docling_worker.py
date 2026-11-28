#!/usr/bin/env python3
"""ArcDeck-faithful Docling PDF extraction worker.

Runs inside the local Docling Python environment to produce:
  - markdown_full.md (raw Docling Markdown)
  - markdown.md      (body Markdown with References & Appendix stripped)
  - references.json  (numbered + author-year citation dicts)
  - images.json      (postprocessed figures with bbox crops & aspect ratios)
  - tables.json      (postprocessed table images + structured markdown/rows)
  - figures/image_*.png, figures/table_*.png
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import TableItem
from docling_core.types.doc.document import BoundingBox
from PIL import Image

IMAGE_SCALE_RATIO_MIN = 50
IMAGE_SCALE_RATIO_MAX = 40
TABLE_SCALE_RATIO_MIN = 100
TABLE_SCALE_RATIO_MAX = 80

REF_START_RE = re.compile(r"^#+\s*(?:\d+\.?\s*)?References\b", re.I)
STOP_AFTER_BODY_RE = re.compile(
    r"^#+\s*(?:\d+\.?\s*)?(?:References|Bibliography|Appendix|Acknowledgments?|Acknowledgements?|Supplementary\s+Material)\b",
    re.I,
)
TABLE_CAPTION_RE = re.compile(r"^\s*(?:Table|Tab\.)\s*(\d+)", re.I)
FIG_CAPTION_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s*(\d+)", re.I)


def strip_references_and_appendix(md_text: str) -> tuple[str, str]:
    """Split Docling Markdown into (clean_body_md, references_md), matching ArcDeck A1."""
    lines = md_text.splitlines()
    body_end = len(lines)
    ref_start = None
    ref_end = len(lines)

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if ref_start is None and REF_START_RE.match(stripped):
            ref_start = idx
            body_end = min(body_end, idx)
            continue
        if ref_start is None and STOP_AFTER_BODY_RE.match(stripped):
            body_end = min(body_end, idx)
        elif ref_start is not None and idx > ref_start + 3 and stripped.startswith("#"):
            if re.match(r"^#+\s*(?:Appendix|Supplementary|Acknowledgments?|Acknowledgements?)", stripped, re.I):
                ref_end = idx
                break

    body = "\n".join(lines[:body_end]).strip()
    body = re.sub(r"<!--[\s\S]*?-->", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    refs = "\n".join(lines[ref_start:ref_end]).strip() if ref_start is not None else ""
    return body, refs


def parse_references(ref_md: str) -> dict[str, dict[str, str]]:
    """Build ArcDeck-style numbered + author-year references.json dictionary."""
    if not ref_md.strip():
        return {"numbered": {}, "citations": {}}
    lines = [ln.strip() for ln in ref_md.splitlines() if ln.strip() and not REF_START_RE.match(ln.strip())]
    flat = re.sub(r"\s+", " ", " ".join(lines)).strip()

    numbered: dict[str, str] = {}
    ref_list: list[str] = []
    num_pat = re.compile(r"(?:^|\s)[-*]?\s*\[(\d+)\]\s+")
    if num_pat.search(flat):
        parts = num_pat.split(flat)
        for i in range(1, len(parts) - 1, 2):
            num_str = parts[i]
            text = parts[i + 1].strip()
            if text:
                numbered[num_str] = text
                ref_list.append(text)
    else:
        for idx, ln in enumerate(lines, start=1):
            cleaned = re.sub(r"^[-*]\s*", "", ln).strip()
            if len(cleaned) >= 15:
                numbered[str(idx)] = cleaned
                ref_list.append(cleaned)

    citations: dict[str, str] = {}
    for ref in ref_list:
        ym = re.search(r"\b(19|20)\d{2}\b", ref)
        if not ym:
            continue
        year = ym.group(0)
        head = ref[: ym.start()].strip().rstrip(".,;:")
        first = head.split(",")[0].strip().split()
        if not first:
            continue
        lastname = first[-1]
        if "," in head or " and " in head.lower():
            for key in (f"{lastname} et al., {year}", f"{lastname} et al. {year}"):
                citations.setdefault(key, ref)
        else:
            citations.setdefault(f"{lastname}, {year}", ref)
    return {"numbered": numbered, "citations": citations}


def _extract_num(caption: str, pattern: re.Pattern[str], fallback: int) -> int:
    m = pattern.match(caption or "")
    return int(m.group(1)) if m else fallback


def extract_with_docling(pdf_path: Path, out_dir: Path, scale: float = 4.0) -> dict[str, Any]:
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    pipeline_options = PdfPipelineOptions(
        generate_page_images=True,
        generate_picture_images=True,
        generate_table_images=True,
        images_scale=scale,
    )
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
    )
    conv_res = converter.convert(str(pdf_path))
    doc = conv_res.document

    md_full = doc.export_to_markdown()
    md_body, ref_md = strip_references_and_appendix(md_full)
    (out_dir / "markdown_full.md").write_text(md_full, encoding="utf-8")
    (out_dir / "markdown.md").write_text(md_body, encoding="utf-8")

    references = parse_references(ref_md)
    (out_dir / "references.json").write_text(
        json.dumps(references, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 1) Extract raw pictures via Docling bbox crop (ArcDeck extract_docling.py exact method)
    raw_images: list[dict[str, Any]] = []
    raw_tables: list[dict[str, Any]] = []

    for i, picture in enumerate(doc.pictures, start=1):
        if not picture.prov:
            continue
        page_no = picture.prov[0].page_no
        page = doc.pages.get(page_no)
        if page is None or page.image is None or page.image.pil_image is None:
            continue
        full_img = page.image.pil_image
        page_w_pt, page_h_pt = page.size.width, page.size.height
        px_scale = full_img.width / max(1.0, page_w_pt)

        bbox = picture.prov[0].bbox
        pad = 2.0
        padded = BoundingBox(
            l=max(0.0, bbox.l - pad),
            r=min(page_w_pt, bbox.r + pad),
            b=max(0.0, bbox.b - pad),
            t=min(page_h_pt, bbox.t + pad),
            coord_origin=bbox.coord_origin,
        )
        tl = padded.to_top_left_origin(page_height=page_h_pt)
        l, t, r, b = tl.scaled(scale=px_scale).as_tuple()
        l, t = max(0, int(l)), max(0, int(t))
        r, b = min(full_img.width, int(r)), min(full_img.height, int(b))
        if r - l < 100 or b - t < 100:
            continue  # ArcDeck postprocess: skip tiny artifacts < 100px

        cropped = full_img.crop((l, t, r, b))
        caption = " ".join((picture.caption_text(doc) or "").split())
        tmp_path = fig_dir / f"raw_pic_{i}.png"
        cropped.save(str(tmp_path), "PNG")

        item = {
            "tmp_path": tmp_path,
            "caption": caption,
            "page": page_no,
            "width": cropped.width,
            "height": cropped.height,
            "markdown": "",
        }
        # ArcDeck postprocess: move pictures whose caption says "Table X" into tables!
        if TABLE_CAPTION_RE.match(caption):
            raw_tables.append(item)
        else:
            raw_images.append(item)

    # 2) Extract raw tables via Docling TableItem.get_image(doc) + markdown export
    t_idx = 0
    for element, _level in doc.iterate_items():
        if not isinstance(element, TableItem):
            continue
        t_idx += 1
        table_img = element.get_image(doc)
        if table_img is None or table_img.width < 100 or table_img.height < 60:
            continue
        page_no = element.prov[0].page_no if element.prov else 1
        caption = " ".join((element.caption_text(doc) or "").split())
        tmp_path = fig_dir / f"raw_tab_{t_idx}.png"
        table_img.save(str(tmp_path), "PNG")
        try:
            tbl_md = element.export_to_markdown(doc=doc)
        except Exception:
            tbl_md = ""
        raw_tables.append({
            "tmp_path": tmp_path,
            "caption": caption,
            "page": page_no,
            "width": table_img.width,
            "height": table_img.height,
            "markdown": tbl_md,
        })

    # 3) ArcDeck postprocess: merge consecutive captionless tables on the same page
    merged_tables: list[dict[str, Any]] = []
    for item in raw_tables:
        if (
            merged_tables
            and not item["caption"]
            and merged_tables[-1]["page"] == item["page"]
        ):
            prev = merged_tables[-1]
            im_a = Image.open(prev["tmp_path"]).convert("RGB")
            im_b = Image.open(item["tmp_path"]).convert("RGB")
            gap = 12
            new_w = max(im_a.width, im_b.width)
            new_h = im_a.height + im_b.height + gap
            canvas = Image.new("RGB", (new_w, new_h), (255, 255, 255))
            canvas.paste(im_a, (0, 0))
            canvas.paste(im_b, (0, im_a.height + gap))
            canvas.save(str(prev["tmp_path"]), "PNG")
            prev["width"], prev["height"] = canvas.width, canvas.height
            if item["markdown"]:
                prev["markdown"] = (prev["markdown"] + "\n" + item["markdown"]).strip()
            item["tmp_path"].unlink(missing_ok=True)
        else:
            merged_tables.append(item)

    # 4) Cleanly renumber as image_1..N and table_1..M with canonical caption-aligned IDs
    images_out: list[dict[str, Any]] = []
    tables_out: list[dict[str, Any]] = []

    # Pre-scan caption numbers so an unlabeled subfigure on the same page never steals Figure N's ID!
    captioned_fig_nums: dict[int, int] = {}
    for idx, item in enumerate(raw_images, start=1):
        m = FIG_CAPTION_RE.match(item["caption"] or "")
        if m:
            captioned_fig_nums[idx] = int(m.group(1))
    reserved_nums = set(captioned_fig_nums.values())

    used_fig_ids: set[str] = set()
    for idx, item in enumerate(raw_images, start=1):
        final_path = fig_dir / f"image_{idx}.png"
        item["tmp_path"].replace(final_path)
        w, h = item["width"], item["height"]
        if idx in captioned_fig_nums:
            num = captioned_fig_nums[idx]
            fid = f"figure_{num}" if f"figure_{num}" not in used_fig_ids else f"figure_{num}b"
        else:
            # Check if next picture on the same page has a real Figure N caption (sub-figure pair!)
            if (idx + 1) in captioned_fig_nums and raw_images[idx]["page"] == item["page"]:
                num = captioned_fig_nums[idx + 1]
                fid = f"figure_{num}a"
            else:
                num = idx
                while f"figure_{num}" in used_fig_ids or num in reserved_nums:
                    num += 1
                fid = f"figure_{num}"
        used_fig_ids.add(fid)
        images_out.append({
            "id": fid,
            "arcdeck_key": f"image_{idx}",
            "number": num,
            "kind": "figure",
            "caption": item["caption"],
            "needs_caption_fix": not bool(FIG_CAPTION_RE.match(item["caption"])),
            "page": item["page"],
            "path": f"figures/{final_path.name}",
            "width": w,
            "height": h,
            "figure_size": w * h,
            "aspect": round(w / max(1, h), 2),
            "min_width": w // IMAGE_SCALE_RATIO_MIN,
            "max_width": w // IMAGE_SCALE_RATIO_MAX,
            "min_height": h // IMAGE_SCALE_RATIO_MIN,
            "max_height": h // IMAGE_SCALE_RATIO_MAX,
        })

    for idx, item in enumerate(merged_tables, start=1):
        final_path = fig_dir / f"table_{idx}.png"
        item["tmp_path"].replace(final_path)
        w, h = item["width"], item["height"]
        num = _extract_num(item["caption"], TABLE_CAPTION_RE, idx)
        tables_out.append({
            "id": f"table_{num}" if not any(x["id"] == f"table_{num}" for x in tables_out) else f"table_{idx}",
            "arcdeck_key": f"table_{idx}",
            "number": num,
            "kind": "table",
            "caption": item["caption"],
            "needs_caption_fix": not bool(TABLE_CAPTION_RE.match(item["caption"])),
            "page": item["page"],
            "path": f"figures/{final_path.name}",
            "width": w,
            "height": h,
            "figure_size": w * h,
            "aspect": round(w / max(1, h), 2),
            "min_width": w // TABLE_SCALE_RATIO_MIN,
            "max_width": w // TABLE_SCALE_RATIO_MAX,
            "min_height": h // TABLE_SCALE_RATIO_MIN,
            "max_height": h // TABLE_SCALE_RATIO_MAX,
            "markdown": item["markdown"],
        })

    # Compute ArcDeck Graphic Proportion (gp) across all extracted exhibits
    total_area = sum(x["figure_size"] for x in images_out) + sum(x["figure_size"] for x in tables_out)
    if total_area > 0:
        for x in images_out + tables_out:
            x["gp"] = round(x["figure_size"] / total_area, 4)

    (out_dir / "images.json").write_text(json.dumps(images_out, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "tables.json").write_text(json.dumps(tables_out, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "engine": "docling",
        "images_scale": scale,
        "page_count": len(doc.pages),
        "figures_count": len(images_out),
        "tables_count": len(tables_out),
        "references_numbered_count": len(references["numbered"]),
        "references_citations_count": len(references["citations"]),
        "body_chars": len(md_body),
    }
    (out_dir / "docling_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="ArcDeck-faithful Docling PDF extractor worker")
    parser.add_argument("pdf_path", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--scale", type=float, default=4.0)
    args = parser.parse_args()
    res = extract_with_docling(args.pdf_path, args.out_dir, scale=args.scale)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
