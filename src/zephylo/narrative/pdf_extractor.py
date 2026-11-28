"""Academic PDF structured extraction: sections, tables, and 3x trimmed figures.

Metadata guesses remain explicitly identified. Produces:
- narrative/source_pack.json (grounded page excerpts)
- narrative/paper_full.md (reading-order markdown)
- narrative/sections.json (section-segmented academic structure)
- narrative/tables.json (structured tables with cleaned headers & rows)
- narrative/metadata.json (title, authors, venue, oriented 3x trimmed figures)
"""

import json
import re
from pathlib import Path
from typing import Any
import fitz
from zephylo.contracts.narrative import SourcePack, Source


SECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("abstract", re.compile(r"^(?:0\.?\s*)?abstract\b", re.I)),
    ("intro", re.compile(r"^(?:\d+(?:\.\d+)?\.?\s+)?introduction\b", re.I)),
    (
        "related",
        re.compile(
            r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:related\s+work|background|preliminaries)\b",
            re.I,
        ),
    ),
    (
        "method",
        re.compile(
            r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:methods?|methodology|approach|architecture|model|algorithm|framework|design|flashattention)\b",
            re.I,
        ),
    ),
    (
        "experiments",
        re.compile(
            r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:experiments?|evaluation|results?|empirical|benchmarks?)\b",
            re.I,
        ),
    ),
    (
        "ablation",
        re.compile(r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:ablations?|analysis|discussion)\b", re.I),
    ),
    (
        "limitations",
        re.compile(
            r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:limitations?|broader\s+impact|ethics)\b",
            re.I,
        ),
    ),
    (
        "conclusion",
        re.compile(r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:conclusions?|summary|future\s+work)\b", re.I),
    ),
)

NUMBERED_HEADING_RE = re.compile(
    r"^(?:[1-9](?:\.[1-9])?\.?\s+[A-Z][A-Za-z0-9:\-\(\),/&'\s]{2,84}|ABSTRACT|Abstract|INTRODUCTION|Introduction|RELATED WORK|Related Work|BACKGROUND|Background|EXPERIMENTS|Experiments|EVALUATION|Evaluation|DISCUSSION|Discussion|LIMITATIONS|Limitations|CONCLUSION|Conclusion|CONCLUSIONS|Conclusions)$"
)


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


def _clean_sentence(text: "str", limit: "int" = 180) -> "str":
    """Return a clean, untruncated lead sentence from raw caption text."""
    collapsed = " ".join(text.split())
    if not collapsed:
        return "Caption not identified"
    first = re.split(r"(?<=[.!?])\s+", collapsed)[0]
    if len(first) <= limit:
        return first
    return first[:limit].rsplit(" ", 1)[0] + "."


def _classify_section_kind(title: "str") -> "str":
    """Map a heading string to a canonical academic section category."""
    cleaned = title.strip()
    for kind, pattern in SECTION_PATTERNS:
        if pattern.search(cleaned):
            return kind
    return "other"


def _classify_orientation(aspect_ratio: "float") -> "str":
    """Classify figure geometry for ArcDeck's Template Selection Decision Tree."""
    if aspect_ratio >= 1.6:
        return "wide"
    if aspect_ratio <= 0.85:
        return "tall"
    return "square"


def _slugify(text: "str", index: "int") -> "str":
    """Build a stable, path-safe section identifier."""
    slug = re.sub(r"[^a-z0-9]+", "_", text.casefold()).strip("_")[:36]
    return f"sec_{index}_{slug or 'body'}"


def segment_sections(sources: "list[Source]") -> "list[dict[str, Any]]":
    """Segment page-level extracted text into structured academic sections."""
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] = {
        "title": "Abstract & Overview",
        "kind": "abstract",
        "pages": [],
        "source_ids": [],
        "paragraphs": [],
    }

    def flush(bucket: "dict[str, Any]") -> "None":
        if not bucket["paragraphs"]:
            return
        full_text = "\n\n".join(bucket["paragraphs"])
        sections.append(
            {
                "id": _slugify(bucket["title"], len(sections) + 1),
                "title": bucket["title"],
                "kind": bucket["kind"],
                "pages": sorted(set(bucket["pages"])),
                "source_ids": list(dict.fromkeys(bucket["source_ids"])),
                "word_count": len(full_text.split()),
                "paragraphs": bucket["paragraphs"],
                "text": full_text,
            }
        )

    last_top_num = 0
    for page_idx, source in enumerate(sources, start=1):
        raw_paras = [p.strip() for p in source.excerpt.split("\n\n") if p.strip()]
        # Merge standalone section number blocks like "1" followed by "INTRODUCTION"
        merged_paras: list[str] = []
        idx = 0
        while idx < len(raw_paras):
            if (
                re.fullmatch(r"[1-9](?:\.[1-9])?\.?", raw_paras[idx])
                and idx + 1 < len(raw_paras)
                and len(raw_paras[idx + 1].splitlines()[0]) <= 80
            ):
                merged_paras.append(raw_paras[idx] + " " + raw_paras[idx + 1])
                idx += 2
            else:
                merged_paras.append(raw_paras[idx])
                idx += 1
        for para in merged_paras:
            lines = [line.strip() for line in para.splitlines() if line.strip()]
            if (
                len(lines) >= 2
                and re.fullmatch(r"[1-9](?:\.[1-9])?\.?", lines[0])
                and len(lines[1]) <= 80
            ):
                lines = [lines[0] + " " + lines[1]] + lines[2:]
            first_line = lines[0] if lines else ""
            num_match = re.match(r"^([1-9])(?:\.[1-9])?\.?\s+", first_line)
            num_ok = True
            if num_match:
                sec_num = int(num_match.group(1))
                if sec_num > last_top_num + 2 or (sec_num < last_top_num and "." not in first_line[:4]):
                    num_ok = False
                elif sec_num >= last_top_num:
                    last_top_num = sec_num
            is_heading = (
                num_ok
                and len(first_line) <= 88
                and not first_line.endswith(".")
                and bool(NUMBERED_HEADING_RE.match(first_line))
            )
            if is_heading:
                flush(current)
                rest = " ".join(lines[1:]).strip()
                current = {
                    "title": first_line,
                    "kind": _classify_section_kind(first_line),
                    "pages": [page_idx],
                    "source_ids": [source.id],
                    "paragraphs": [rest] if rest else [],
                }
            else:
                current["pages"].append(page_idx)
                current["source_ids"].append(source.id)
                current["paragraphs"].append(" ".join(lines))
    flush(current)
    return sections


def _clean_table_matrix(raw_rows: "list[list[Any]]") -> "tuple[list[str], list[list[str]]]":
    """Normalize extracted table rows by stripping empty columns and line breaks."""
    cleaned_rows = [
        [" ".join(str(cell or "").split()) for cell in row]
        for row in raw_rows
        if any(str(cell or "").strip() for cell in row)
    ]
    if len(cleaned_rows) < 2:
        return [], []
    width = max(len(row) for row in cleaned_rows)
    padded = [row + [""] * (width - len(row)) for row in cleaned_rows]
    keep_cols = [
        col_idx
        for col_idx in range(width)
        if any(row[col_idx].strip() for row in padded)
    ]
    if len(keep_cols) < 2:
        return [], []
    projected = [[row[c] for c in keep_cols] for row in padded]
    headers = projected[0]
    body = [row for row in projected[1:] if any(cell.strip() for cell in row)]
    return headers, body


def _extract_page_tables(
    page: "fitz.Page",
    blocks: "list[Any]",
    page_index: "int",
    start_index: "int",
) -> "list[dict[str, Any]]":
    """Extract structured tables on one page via PyMuPDF find_tables with caption linking."""
    table_captions = [
        (block, " ".join(block[4].split()))
        for block in blocks
        if re.match(r"(?i)^table[. ]*\d+", block[4].strip())
    ]
    extracted: list[dict[str, Any]] = []
    table_objs = []
    try:
        found = page.find_tables()
        table_objs = list(found.tables) if found else []
    except Exception:
        table_objs = []
    if not table_objs and table_captions:
        try:
            found_booktabs = page.find_tables(
                horizontal_strategy="lines", vertical_strategy="text"
            )
            table_objs = list(found_booktabs.tables) if found_booktabs else []
        except Exception:
            table_objs = []

    for tbl in table_objs:
        try:
            raw_rows = tbl.extract()
        except Exception:
            continue
        headers, rows = _clean_table_matrix(raw_rows)
        if not headers or not rows:
            continue
        bbox = list(tbl.bbox) if hasattr(tbl, "bbox") else [0, 0, 0, 0]
        near = sorted(
            table_captions,
            key=lambda item: min(abs(item[0][3] - bbox[1]), abs(item[0][1] - bbox[3])),
        )
        caption = (
            _clean_sentence(near[0][1], 180)
            if near
            and min(abs(near[0][0][3] - bbox[1]), abs(near[0][0][1] - bbox[3])) < 140
            else f"Table on page {page_index + 1}"
        )
        numeric_cells = [
            cell
            for row in rows
            for cell in row
            if re.search(r"\d+(?:\.\d+)?%?", cell)
        ]
        if not numeric_cells and len(rows) < 2:
            continue
        extracted.append(
            {
                "id": f"table_{start_index + len(extracted) + 1}",
                "page": page_index + 1,
                "source_id": f"page_{page_index + 1}",
                "caption": caption,
                "headers": headers[:8],
                "rows": [row[:8] for row in rows[:10]],
                "row_count": len(rows),
                "col_count": len(headers),
                "bbox": bbox,
            }
        )
    return extracted


def extract_source_pack(pdf_path: Path, out_dir: Path) -> SourcePack:
    """Extract page evidence, academic sections, structured tables, and 3x figures."""
    out_dir = Path(out_dir)
    narrative = out_dir / "narrative"
    narrative.mkdir(parents=True, exist_ok=True)
    figures_dir = out_dir / "figures"
    figures_dir.mkdir(exist_ok=True)
    sources: list[Source] = []
    body: list[str] = []
    figures: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []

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
            and span["bbox"][0] > 36
            and span["bbox"][1] < doc[0].rect.height * 0.45
        ]
        max_size = max((span["size"] for span in spans), default=0)
        peak_spans = [span for span in spans if span["size"] >= max_size * 0.92]
        if peak_spans:
            band_top = min(span["bbox"][1] for span in peak_spans) - 6
            band_bottom = max(span["bbox"][3] for span in peak_spans) + 28
            # Include Small-Caps companion spans in the exact same title band
            title_spans = [
                span
                for span in spans
                if band_top <= span["bbox"][1] <= band_bottom
                and span["size"] >= max_size * 0.68
            ]
        else:
            title_spans = []
        title_parts: list[str] = []
        prev_span = None
        for span in title_spans:
            piece = span["text"]
            if (
                prev_span is not None
                and abs(span["bbox"][1] - prev_span["bbox"][1]) < 6
                and (span["bbox"][0] - prev_span["bbox"][2]) < 2.2
            ):
                title_parts[-1] = title_parts[-1] + piece
            else:
                title_parts.append(piece.strip())
            prev_span = span
        title = (
            " ".join(part for part in title_parts if part)
            or (doc.metadata or {}).get("title")
            or Path(pdf_path).stem
        )
        title = re.sub(r"\s+", " ", title).strip()[:400]
        title_bottom = max((span["bbox"][3] for span in title_spans), default=0)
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

            # Extract structured tables on this page
            tables.extend(_extract_page_tables(page, blocks, page_index, len(tables)))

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
                raw_caption = (
                    near[0][1]
                    if near and abs(near[0][0][1] - rect.y1) < 150
                    else "Caption not identified"
                )
                pix = page.get_pixmap(clip=rect, matrix=fitz.Matrix(3, 3), alpha=False)
                fig_id = f"fig_{len(figures)+1}"
                name = f"{fig_id}.png"
                out_fig = figures_dir / name
                pix.save(out_fig)
                width, height = _trim_white_margins(out_fig)
                width = width or pix.width
                height = height or pix.height
                aspect = width / max(1, height)
                figures.append(
                    dict(
                        id=fig_id,
                        path=f"figures/{name}",
                        page=page_index + 1,
                        source_id=f"page_{page_index + 1}",
                        width=width,
                        height=height,
                        aspect_ratio=aspect,
                        orientation=_classify_orientation(aspect),
                        quality_ok=(width >= 140 and height >= 90),
                        caption=" ".join(raw_caption.split()),
                        clean_caption=_clean_sentence(raw_caption, 160),
                        bbox=list(rect),
                    )
                )
            if ended:
                break
        if not sources:
            raise ValueError("PDF contains no extractable text; OCR is required")

        sections = segment_sections(sources)
        page_to_section = {
            page_num: sec["id"] for sec in sections for page_num in sec["pages"]
        }
        for fig in figures:
            fig["section_id"] = page_to_section.get(fig["page"], sections[0]["id"])
        for tbl in tables:
            tbl["section_id"] = page_to_section.get(tbl["page"], sections[0]["id"])

        pack = SourcePack(title=title, sources=sources)
        (narrative / "paper_full.md").write_text("\n\n".join(body), encoding="utf-8")
        (narrative / "source_pack.json").write_text(pack.model_dump_json(indent=2))
        (narrative / "sections.json").write_text(
            json.dumps(sections, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (narrative / "tables.json").write_text(
            json.dumps(tables, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (narrative / "metadata.json").write_text(
            json.dumps(
                dict(
                    title=title,
                    authors=author_lines,
                    venue=venue,
                    pages=len(doc),
                    section_count=len(sections),
                    table_count=len(tables),
                    inference="Visual title and first-page candidate author lines; requires review",
                    figures=figures,
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return pack
