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
from zephylo.narrative.slide_quality import clean_pdf_text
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
            r"^(?:\d+(?:\.\d+)?\.?\s+)?(?:methods?|methodology|approach|architecture|model|algorithm|framework|design)\b",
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

CANONICAL_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|introduction|related work|background|"
    r"preliminaries|methods?|methodology|experiments?|evaluation|results|ablations?|"
    r"discussions?|limitations?|conclusions?)$", re.I,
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
    prefix = re.match(r"(?i)^(?:figure|table)\s+\d+[.:]\s*", collapsed)
    offset = prefix.end() if prefix else 0
    first = collapsed[:offset] + re.split(r"(?<=[.!?])\s+", collapsed[offset:])[0]
    if len(first) <= limit:
        return first
    return first


def _classify_section_kind(title: "str") -> "str":
    """Map a heading string to a canonical academic section category."""
    cleaned = title.strip()
    heading = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", cleaned)
    if re.match(r"ablations?\b", heading, re.I):
        return "ablation"
    if re.fullmatch(r"discussions?", heading, re.I):
        return "limitations"
    # Named contributions often put the section function after a colon.
    _, separator, subtitle = heading.partition(":")
    for kind, pattern in SECTION_PATTERNS:
        if pattern.search(cleaned) or (separator and kind == "method" and pattern.search(subtitle.strip())):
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


def segment_sections(sources: "list[Source]", headings: "set[str] | None" = None) -> "list[dict[str, Any]]":
    """Segment page-level extracted text into structured academic sections."""
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] = {
        "title": "Abstract & Overview",
        "kind": "abstract",
        "pages": [],
        "source_ids": [],
        "paragraphs": [],
        "paragraph_sources": [],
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
                "paragraph_sources": bucket["paragraph_sources"],
                "text": full_text,
            }
        )

    last_top_num = 0
    parent_kind = "other"
    end_of_body = False
    for position, source in enumerate(sources, start=1):
        page_idx = int(source.id.removeprefix("page_")) if re.fullmatch(r"page_\d+", source.id) else position
        raw_paras = [p.strip() for p in source.excerpt.split("\n\n") if p.strip()]
        # Merge standalone section number blocks like "1" followed by "INTRODUCTION"
        merged_paras: list[str] = []
        idx = 0
        while idx < len(raw_paras):
            if (
                re.fullmatch(r"[1-9](?:\.[1-9])?\.?", raw_paras[idx])
                and idx + 1 < len(raw_paras)
                and len(raw_paras[idx + 1].splitlines()[0]) <= 105
                and (headings is None or
                     raw_paras[idx] + " " + raw_paras[idx + 1].splitlines()[0] in headings)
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
                and len(lines[1]) <= 105
                and (headings is None or lines[0] + " " + lines[1] in headings)
            ):
                lines = [lines[0] + " " + lines[1]] + lines[2:]
            first_line = lines[0] if lines else ""
            if re.fullmatch(r"acknowledg(?:e)?ments?\.?", first_line, re.I):
                end_of_body = True
                break
            num_match = re.match(r"^([1-9])(?:\.[1-9])?\.?\s+", first_line)
            num_ok = True
            if num_match:
                sec_num = int(num_match.group(1))
                if sec_num > last_top_num + 2 or (sec_num < last_top_num and "." not in first_line[:4]):
                    num_ok = False

            is_heading = (
                num_ok
                and len(first_line) <= 115
                and not first_line.endswith(".")
                and (
                    first_line in headings if headings is not None
                    else bool(NUMBERED_HEADING_RE.fullmatch(first_line))
                    and not re.search(r"\b(?:achieves|shows|illustrates|depicts)\b|-\w?$", first_line, re.I)
                )
            )
            if is_heading:
                flush(current)
                rest = " ".join(lines[1:]).strip()
                kind = _classify_section_kind(first_line)
                subsection = bool(re.match(r"^\d+\.\d+", first_line))
                if subsection and (kind == "other" or kind == "ablation" and parent_kind == "method"):
                    kind = parent_kind
                if num_match and not subsection:
                    last_top_num = sec_num
                    parent_kind = kind
                current = {
                    "title": first_line,
                    "kind": kind,
                    "pages": [page_idx],
                    "source_ids": [source.id],
                    "paragraphs": [rest] if rest else [],
                    "paragraph_sources": [source.id] if rest else [],
                }
            else:
                current["pages"].append(page_idx)
                current["source_ids"].append(source.id)
                current["paragraph_sources"].append(source.id)
                current["paragraphs"].append(re.sub(r"(?<=\w)-\n(?=\w)", "", "\n".join(lines)).replace("\n", " "))
        if end_of_body:
            break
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


def _ruled_tables(page, captions):
    """Recover booktabs matrices using rule coordinates and whitespace gutters."""
    groups = {}
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if rect.width >= 80 and rect.height < 1:
            groups.setdefault((round(rect.x0, 1), round(rect.x1, 1)), set()).add(rect.y0)
    for (left, right), rules in sorted(groups.items()):
        if len(rules) == 1:
            divider = next(iter(rules))
            preceding = [box for box, _ in captions if
                         7 <= divider - box[3] <= 30
                         and min(right, box[2]) - max(left, box[0]) > (right - left) * 0.65]
            if not preceding:
                continue
            top = max(box[3] for box in preceding) + 2
            nearby_words = page.get_text("words", clip=fitz.Rect(left - 1, divider, right + 1, divider + 90))
            baselines = []
            for word in sorted(nearby_words, key=lambda word: word[3]):
                if not baselines or word[3] - baselines[-1] > 4:
                    baselines.append(word[3])
            if len(baselines) < 2 or baselines[1] - baselines[0] > 18:
                continue
            last = baselines[1]
            spacing = last - baselines[0]
            for y in baselines[2:]:
                if y - last > spacing * 1.45:
                    break
                last = y
            bottom = last + 1
        elif len(rules) >= 3:
            top, divider, *_, bottom = sorted(rules)
        else:
            continue
        near = [
            (min(abs(box[1] - bottom), abs(box[3] - top)), caption)
            for box, caption in captions
            if min(right, box[2]) - max(left, box[0]) > (right - left) * 0.45
        ]
        if not near or min(near)[0] > 65:
            continue
        words = page.get_text("words", clip=fitz.Rect(left - 1, top, right + 1, bottom))
        intervals = []
        for word in sorted(words, key=lambda w: w[0]):
            if intervals and word[0] - intervals[-1][1] < 4:
                intervals[-1][1] = max(word[2], intervals[-1][1])
            else:
                intervals.append([word[0], word[2]])
        if not 2 <= len(intervals) <= 14:
            continue
        gutters = [(a[1] + b[0]) / 2 for a, b in zip(intervals, intervals[1:])]
        header = [[] for _ in intervals]
        rows = []
        row_y = None
        for word in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
            y = (word[1] + word[3]) / 2
            col = sum(word[0] > gutter for gutter in gutters)
            if y < divider:
                target = header
            else:
                if row_y is None or y - row_y > 3:
                    rows.append([[] for _ in intervals])
                    row_y = y
                target = rows[-1]
            target[col].append((round(y / 3), word[0], word[4]))
        header = [" ".join(w[2] for w in sorted(cell)) for cell in header]
        rows = [[" ".join(w[2] for w in sorted(cell, key=lambda w: w[1]))
                 for cell in row] for row in rows]
        if not rows or sum(bool(cell) for cell in header) < 2:
            continue
        if sum(sum(bool(cell) for cell in row) >= 2 for row in rows) < 2:
            continue
        caption = min(near)[1]
        yield header, rows, [left, top, right, bottom], caption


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
        if re.match(r"(?i)^table[. ]*\d+[:.](?:\s|$)", block[4].strip())
    ]
    extracted: list[dict[str, Any]] = [
        {
            "id": f"table_{start_index + index}",
            "page": page_index + 1,
            "source_id": f"page_{page_index + 1}",
            "caption": caption,
            "headers": headers,
            "rows": rows,
            "row_count": len(rows),
            "col_count": len(headers),
            "bbox": bbox,
            "extraction": "booktabs_rules",
        }
        for index, (headers, rows, bbox, caption) in enumerate(
            _ruled_tables(page, table_captions), start=1
        )
    ]
    if extracted:
        return extracted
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
        if not headers or not rows or any(
            len(cell.split()) > 12 for row in rows for cell in row
        ):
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
    section_sources: list[Source] = []
    body: list[str] = []
    figures: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    headings: set[str] = set()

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
                and span["size"] >= max_size * 0.90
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
            pending_number = ""
            for block in page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]:
                for line in block.get("lines", []):
                    spans = line["spans"]
                    label = "".join(span["text"] for span in spans).strip()
                    bold = bool(spans) and bool(spans[0]["flags"] & fitz.TEXT_FONT_BOLD)
                    if bold and re.fullmatch(r"\d+(?:\.\d+)*\.?", label):
                        pending_number = label
                        continue
                    if pending_number:
                        label = f"{pending_number} {label}"
                        pending_number = ""
                    is_canonical = CANONICAL_HEADING_RE.fullmatch(label) and (
                        bold or label.casefold() == "abstract" or bool(re.match(r"^\d", label))
                    )
                    if is_canonical or (
                        bold and re.fullmatch(r"\d+(?:\.\d+)*\.?\s+\S.{2,105}", label)
                    ):
                        if not label.endswith(".") and not re.search(
                            r"\b(?:achieves|shows|illustrates|depicts)\b|-\w?$", label, re.I
                        ):
                            headings.add(label)
            raw_blocks = [
                block
                for block in page.get_text("blocks")
                if block[6] == 0 and not re.search(r"arXiv:\d", block[4], re.I)
                and not ((block[1] > page.rect.height * .92 or block[3] < page.rect.height * .055)
                         and (re.fullmatch(r"\s*\d+\s*", block[4]) or block[3] - block[1] < 12))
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
            page_tables = _extract_page_tables(page, blocks, page_index, len(tables))
            tables.extend(page_tables)
            text = "\n\n".join(block[4].strip() for block in blocks)
            body_blocks = []
            for block in blocks:
                rect = fitz.Rect(block[:4])
                in_table = any(
                    (rect & fitz.Rect(table["bbox"])).get_area() >= rect.get_area() * 0.70
                    for table in page_tables
                ) if rect.get_area() else False
                is_caption = bool(re.match(r"(?i)^(?:fig(?:ure)?|table)[. ]*\d+[.:](?:\s|$)", block[4].strip()))
                if not in_table and not is_caption:
                    body_blocks.append(clean_pdf_text(block[4].strip()))
            section_text = "\n\n".join(body_blocks)
            match = re.search(
                (
                    r"(?im)^\s*(?:\d+[. ]+)?"
                    r"(?:References|Bibliography|Appendix|Appendices|Supplementary Materials?)\s*$"
                ),
                text,
            )
            if match:
                text = text[: match.start()]
                section_match = re.search(match.re, section_text)
                if section_match:
                    section_text = section_text[:section_match.start()]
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
                if section_text.strip():
                    section_sources.append(sources[-1].model_copy(update={"excerpt": section_text.strip()}))

            captions = [
                (block, block[4].strip())
                for block in blocks
                if re.match(r"(?i)^fig(?:ure)?[. ]*\d+", block[4].strip())
            ]
            rects = [
                fitz.Rect(info["bbox"])
                for info in page.get_image_info()
                if fitz.Rect(info["bbox"]).get_area() > 200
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
            groups = {}
            for rect in rects:
                near = [
                    (abs(block[1] - rect.y1), index)
                    for index, (block, _) in enumerate(captions)
                    if min(block[2], rect.x1) > max(block[0], rect.x0)
                    and -12 <= block[1] - rect.y1 < page.rect.height * .46
                ]
                key = min(near)[1] if near else None
                if key is not None:
                    groups.setdefault(key, []).append(rect)
            for key, panels in groups.items():
                block, raw_caption = captions[key]
                rect = fitz.Rect(panels[0])
                for panel in panels[1:]:
                    rect |= panel
                # Include panel labels and borders just outside embedded image bounds.
                rect = fitz.Rect(min(rect.x0 - 12, block[0] - 8), rect.y0 - 20,
                                 max(rect.x1 + 12, block[2] + 8),
                                 min(block[1] - 2, rect.y1 + 10)) & page.rect
                if rect.is_empty:
                    continue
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
                        panel_count=len(panels),
                    )
                )
            if ended:
                break
        if not sources:
            raise ValueError("PDF contains no extractable text; OCR is required")

        sections = segment_sections(section_sources or sources, headings)
        for asset in figures + tables:
            candidates = [sec for sec in sections if asset["page"] in sec["pages"]]
            asset["section_id"] = candidates[0]["id"] if len(candidates) == 1 else None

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
