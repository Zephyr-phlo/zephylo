"""Local PDF evidence extraction; metadata guesses remain explicitly identified."""

import json
import re
from pathlib import Path
import fitz
from zephylo.contracts.narrative import SourcePack, Source


def _trim_white_margins(png_path: "Path", pad: "int" = 8) -> "tuple[int, int]":
    """Auto-crop excess white margins around extracted paper figures when Pillow is available."""
    try:
        from PIL import Image, ImageChops

        with Image.open(png_path).convert("RGB") as image:
            bg = Image.new("RGB", image.size, (255, 255, 255))
            diff = ImageChops.difference(image, bg)
            bbox = diff.getbbox()
            if bbox:
                left = max(0, bbox[0] - pad)
                top = max(0, bbox[1] - pad)
                right = min(image.width, bbox[2] + pad)
                bottom = min(image.height, bbox[3] + pad)
                if right - left > 40 and bottom - top > 40:
                    cropped = image.crop((left, top, right, bottom))
                    cropped.save(png_path)
                    return cropped.width, cropped.height
            return image.width, image.height
    except Exception:
        return 0, 0


def extract_source_pack(pdf_path: Path, out_dir: Path) -> SourcePack:
    """Extract page evidence, candidate metadata, and local figure crops."""
    out_dir = Path(out_dir)
    narrative = out_dir / "narrative"
    narrative.mkdir(parents=True, exist_ok=True)
    figures_dir = out_dir / "figures"
    figures_dir.mkdir(exist_ok=True)
    sources, body, figures = [], [], []
    with fitz.open(pdf_path) as doc:
        if not len(doc):
            raise ValueError("Empty PDF")
        spans = [
            span
            for block in doc[0].get_text("dict")["blocks"]
            if "lines" in block
            for line in block["lines"]
            for span in line["spans"]
            if span["text"].strip()
            and not re.search(r"arxiv:|preprint|submitted", span["text"], re.I)
            and span["bbox"][2] - span["bbox"][0] > span["bbox"][3] - span["bbox"][1]
            and span["bbox"][1] < doc[0].rect.height * 0.45
        ]
        max_size = max((span["size"] for span in spans), default=0)
        title = (
            " ".join(span["text"].strip() for span in spans if span["size"] >= max_size * 0.94)
            or (doc.metadata or {}).get("title")
            or Path(pdf_path).stem
        )
        title = title[:400]
        title_bottom = max(
            (span["bbox"][3] for span in spans if span["size"] >= max_size * 0.94), default=0
        )
        abstract_top = min(
            (span["bbox"][1] for span in spans if span["text"].strip().casefold() == "abstract"),
            default=doc[0].rect.height * 0.25,
        )
        author_lines = [
            span["text"].strip() for span in spans if title_bottom <= span["bbox"][1] < abstract_top
        ]
        venue = next(
            (
                span["text"]
                for span in spans
                if re.search(r"ICML|CVPR|NeurIPS|ICLR|Proceedings", span["text"], re.I)
            ),
            "Not identified",
        )
        ended = False
        for page_index, page in enumerate(doc):
            raw_blocks = [
                block
                for block in page.get_text("blocks")
                if block[6] == 0 and not re.search(r"arXiv:\d", block[4], re.I)
            ]
            wide = sum(block[2] - block[0] > page.rect.width * 0.55 for block in raw_blocks)
            blocks = sorted(
                raw_blocks,
                key=(
                    (lambda b: (b[1], b[0]))
                    if wide > len(raw_blocks) / 3
                    else (lambda b: (0 if b[0] < page.rect.width / 2 else 1, b[1]))
                ),
            )
            text = "\n\n".join(block[4].strip() for block in blocks if block[6] == 0)
            match = re.search(
                (
                    r"(?im)^\s*(?:\d+[. ]+)?"
                    r"(?:References|Bibliography|Appendix|Appendices|Supplementary Materials?)\s*$"
                ),
                text,
            )
            if match:
                text = text[: match.start()]
                ended = True
            if text.strip():
                sources.append(
                    Source(
                        id=f"page_{page_index+1}",
                        title=f"Page {page_index+1}",
                        locator=f"{Path(pdf_path).name}, page {page_index+1}",
                        excerpt=text.strip(),
                    )
                )
                body.append(f"<!-- page {page_index+1} -->\n{text.strip()}")
            captions = [
                (block, block[4].strip())
                for block in blocks
                if re.match(r"(?i)^fig(?:ure)?[. ]*\d+", block[4].strip())
            ]
            rects = [
                fitz.Rect(info["bbox"])
                for info in page.get_image_info()
                if fitz.Rect(info["bbox"]).get_area() > 2500
            ]
            # Vector plots often have no image object: use caption-local column crops.
            if not rects:
                for block, caption in captions:
                    left = 0 if block[0] < page.rect.width / 2 else page.rect.width / 2
                    right = (
                        page.rect.width if block[2] > page.rect.width * 0.6 else page.rect.width / 2
                    )
                    rects.append(
                        fitz.Rect(left, max(0, block[1] - page.rect.height * 0.28), right, block[1])
                    )
            for rect in rects:
                rect &= page.rect
                if rect.is_empty:
                    continue
                near = sorted(captions, key=lambda c: abs(c[0][1] - rect.y1))
                caption = (
                    near[0][1]
                    if near and abs(near[0][0][1] - rect.y1) < 150
                    else "Caption not identified"
                )
                pix = page.get_pixmap(clip=rect, matrix=fitz.Matrix(3, 3), alpha=False)
                name = f"fig_{len(figures)+1}.png"
                out_fig = figures_dir / name
                pix.save(out_fig)
                width, height = _trim_white_margins(out_fig)
                width = width or pix.width
                height = height or pix.height
                figures.append(
                    dict(
                        path=f"figures/{name}",
                        page=page_index + 1,
                        width=width,
                        height=height,
                        aspect_ratio=width / max(1, height),
                        caption=" ".join(caption.split()),
                        bbox=list(rect),
                    )
                )
            if ended:
                break
        if not sources:
            raise ValueError("PDF contains no extractable text; OCR is required")
        pack = SourcePack(title=title, sources=sources)
        (narrative / "paper_full.md").write_text("\n\n".join(body), encoding="utf-8")
        (narrative / "source_pack.json").write_text(pack.model_dump_json(indent=2))
        (narrative / "metadata.json").write_text(
            json.dumps(
                dict(
                    title=title,
                    authors=author_lines,
                    venue=venue,
                    pages=len(doc),
                    inference="Visual title and first-page candidate author lines; requires review",
                    figures=figures,
                ),
                indent=2,
            )
        )
    return pack
