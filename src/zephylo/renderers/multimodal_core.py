"""Shared read-only loader and normalizer for v2.2 narrative artifacts across Poster, Web, and Video."""

from dataclasses import dataclass, field
from html import escape
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan

SMALL_WORDS: frozenset[str] = frozenset(
    {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "via", "with"}
)

INSTITUTION_HINTS: tuple[str, ...] = (
    "university",
    "institute",
    "research",
    "brain",
    "laboratory",
    "labs",
    "lab",
    "college",
    "school",
    "department",
    "center",
    "centre",
    "academy",
    "google",
    "meta",
    "microsoft",
    "openai",
    "deepmind",
    "nvidia",
    "runway",
    "germany",
    "heidelberg",
    "munich",
    "toronto",
    "stanford",
    "berkeley",
    "mit",
    "eth",
    "tsinghua",
    "peking",
    "team",
)


@dataclass
class KPIItem:
    """Grounded quantitative highlight extracted from v2.2 narrative commitments."""

    value: str
    label: str
    context: str
    source_id: str = ""


@dataclass
class FigureAsset:
    """Normalized paper figure metadata with resolved filesystem path."""

    id: str
    rel_path: str
    abs_path: Path
    caption: str
    short_caption: str
    width: int = 800
    height: int = 500
    aspect_ratio: float = 1.6
    orientation: str = "wide"
    source_id: str = ""
    role: str = "other"
    match_score: float = 0.0


@dataclass
class TableAsset:
    """Normalized booktabs comparison table ready for HTML/SVG rendering."""

    id: str
    caption: str
    short_caption: str
    headers: list[str]
    rows: list[list[str]]
    source_id: str = ""
    role: str = "experiments"
    match_score: float = 0.0


@dataclass
class SectionBeat:
    """Single narrative beat linking claims, bullets, speaker notes, and matched visuals."""

    beat_id: str
    index: int
    role: str
    eyebrow: str
    title: str
    takeaway: str
    bullets: list[str]
    speaker_notes: str
    figures: list[FigureAsset] = field(default_factory=list)
    tables: list[TableAsset] = field(default_factory=list)
    visual_element: str | None = None
    visual_items: list[dict[str, str]] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)


@dataclass
class MultimodalBundle:
    """Unified read-only v2.2 content bundle consumed by Poster, Web, and Video renderers."""

    has_v22: bool
    source_dir: Path | None
    title: str
    authors: list[str]
    affiliations: list[str]
    venue: str
    domain_tag: str
    code_url: str
    one_line_gist: str
    core_thesis: str
    problem_statement: str
    method_summary: str
    kpis: list[KPIItem]
    contributions: list[str]
    limitations: list[str]
    takeaways: list[str]
    beats: list[SectionBeat]
    figures: list[FigureAsset]
    tables: list[TableAsset]
    slide_html_paths: list[Path]
    bibtex: str
    source_ids: list[str]

    def asset_href(self, fig: FigureAsset, html_dir: Path | None = None) -> str:
        """Compute an offline relative path from html_dir to the figure image."""
        if html_dir is not None and fig.abs_path.is_file():
            local_copy = html_dir.parent / fig.rel_path
            target = local_copy if local_copy.is_file() else fig.abs_path
            rel = os.path.relpath(target.resolve(), html_dir.resolve())
            return Path(rel).as_posix()
        return f"../{fig.rel_path.lstrip('/')}"


def clean_pdf_text(text: str) -> str:
    """Repair PDF ligatures, line-break hyphens, and diaeresis artifacts."""
    if not text:
        return ""
    replacements = {
        "ﬁ": "fi",
        "ﬂ": "fl",
        "ﬀ": "ff",
        "ﬃ": "ffi",
        "ﬄ": "ffl",
        "¨a": "ä",
        "¨o": "ö",
        "¨u": "ü",
        "¨A": "Ä",
        "¨O": "Ö",
        "¨U": "Ü",
    }
    cleaned = text
    for old, new in replacements.items():
        cleaned = cleaned.replace(old, new)
    cleaned = re.sub(r"([A-Za-z])-\s+([a-z])", r"\1\2", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def strip_markdown_bold(text: str) -> tuple[str, str]:
    """Split '**Lead:** Body text' into ('Lead', 'Body text') or ('', cleaned text)."""
    cleaned = clean_pdf_text(text)
    match = re.match(r"^\*\*([^*]+?):?\*\*:?\s*(.+)$", cleaned)
    if match:
        return match.group(1).strip().rstrip(":"), match.group(2).strip()
    plain = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    return "", plain


DANGLING_TAILS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "between",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "of",
        "on",
        "or",
        "over",
        "than",
        "that",
        "the",
        "their",
        "through",
        "to",
        "under",
        "using",
        "versus",
        "via",
        "vs",
        "when",
        "where",
        "while",
        "with",
        "within",
    }
)


def truncate_sentence(text: str, max_chars: int = 180) -> str:
    """Compress text to a grammatically complete sentence or independent clause without '...' truncation."""
    cleaned = clean_pdf_text(re.sub(r"\*\*([^*]+)\*\*", r"\1", text))
    if not cleaned:
        return ""
    # Strip inline numeric citation brackets and verbose cross-references that bloat academic sentences
    cleaned = re.sub(r"\s*\[[0-9,\s–-]+\]", "", cleaned)
    cleaned = re.sub(r"\s*\((?:see\s+)?(?:Sec\.|Fig\.|Tab\.|Appendix)[^)]*\)", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(",")
    if len(cleaned) <= max_chars:
        return cleaned

    prefix = ""
    rest = cleaned
    lead_match = re.match(r"(?i)^((?:Table|Figure|Fig\.)\s+\d+[.:]\s*)", cleaned)
    if lead_match:
        prefix = lead_match.group(1)
        rest = cleaned[lead_match.end() :]

    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", rest)
    first_sent = (prefix + sentences[0]).strip() if sentences else cleaned
    had_period = first_sent.endswith(".")
    if len(first_sent) <= max_chars:
        return first_sent

    # Split at clean independent clause boundaries without ever chopping mid-phrase
    clause_seps = (
        "; ",
        ": ",
        " — ",
        ", while ",
        ", whereas ",
        ", although ",
        ", outperforming ",
        ", confirming ",
        ", supporting ",
        ", improving ",
        ", establishing ",
        ", where ",
        ", which ",
    )
    body_core = first_sent[len(prefix) :] if prefix else first_sent
    best_clause = ""
    for sep in clause_seps:
        idx = body_core.find(sep)
        if idx >= 24:
            candidate = (prefix + body_core[:idx]).strip().rstrip(",;:")
            last_word = re.sub(r"[^A-Za-z]", "", candidate.split()[-1]).casefold() if candidate.split() else ""
            if last_word not in DANGLING_TAILS:
                if had_period and not candidate.endswith((".", "!", "?")):
                    candidate += "."
                if len(candidate) <= max_chars:
                    return candidate
                if not best_clause or len(candidate) < len(best_clause):
                    best_clause = candidate
    return best_clause or first_sent


def _is_corrupted_smallcaps_title(title: str) -> bool:
    """Detect titles where lowercase small-caps were dropped during PDF extraction."""
    tokens = [tok.strip(":,-–—") for tok in title.split() if tok.strip(":,-–—")]
    if len(tokens) < 5:
        return False
    short_count = sum(1 for tok in tokens if len(tok) <= 2)
    return (short_count / len(tokens)) >= 0.5


def _smart_titlecase(raw: str) -> str:
    """Convert ALL-CAPS title lines into readable academic title case."""
    words_in = raw.split()
    out: list[str] = []
    after_colon = True
    for idx, word in enumerate(words_in):
        lower = word.lower()
        if re.match(r"^\d+[xX×]\d+$", word):
            out.append(word.lower())
        elif idx > 0 and not after_colon and lower in SMALL_WORDS:
            out.append(lower)
        elif word.isupper() and len(word) > 1:
            if "-" in word:
                out.append("-".join(part.capitalize() for part in word.split("-")))
            else:
                out.append(word[0].upper() + word[1:].lower())
        else:
            out.append(word)
        after_colon = word.endswith(":")
    return " ".join(out)


def _recover_title(raw_title: str, paper_md: str) -> str:
    """Recover clean full paper title when metadata/commitments title is small-caps corrupted."""
    cleaned = clean_pdf_text(raw_title)
    if cleaned and not _is_corrupted_smallcaps_title(cleaned):
        return cleaned
    if not paper_md:
        return cleaned or "Scientific Research Study"
    lines = [line.strip() for line in paper_md.splitlines()[:30]]
    candidate_lines: list[str] = []
    for line in lines:
        if not line or line.startswith("<!--"):
            if candidate_lines:
                break
            continue
        low = line.casefold()
        if low.startswith(("provided proper attribution", "published as a conference", "preprint", "arxiv:")):
            continue
        if low in ("abstract", "1 introduction", "introduction"):
            break
        if "@" in line or "∗" in line or "†" in line or "equal technical" in low:
            if candidate_lines:
                break
            continue
        candidate_lines.append(line)
        if len(candidate_lines) >= 3:
            break
    if candidate_lines:
        joined = clean_pdf_text(" ".join(candidate_lines))
        if sum(1 for ch in joined if ch.isupper()) > sum(1 for ch in joined if ch.islower()) * 2:
            return _smart_titlecase(joined)
        return joined
    return cleaned or "Scientific Research Study"


def _extract_authors_and_affiliations(
    metadata: dict[str, Any], paper_md: str, title: str
) -> tuple[list[str], list[str], str, str]:
    """Extract clean author names, affiliations, venue, and optional repository URL."""
    raw_entries: list[str] = [str(item) for item in metadata.get("authors", [])]
    code_url = ""
    for item in raw_entries:
        url_match = re.search(r"https?://\S+", item)
        if url_match and not code_url:
            code_url = url_match.group(0).rstrip(".,;)")

    if not raw_entries and paper_md:
        in_header = False
        title_fold = title.casefold()[:24]
        for raw_line in paper_md.splitlines()[:42]:
            line = raw_line.strip()
            if not line or line.startswith("<!--"):
                continue
            low = line.casefold()
            if low in ("abstract", "1 introduction", "introduction") or low.startswith("abstract "):
                break
            if low.startswith(("provided proper attribution", "reproduce the tables", "scholarly works")):
                continue
            if title_fold and title_fold in low:
                in_header = True
                continue
            if in_header or ("∗" in line or "@" in line):
                in_header = True
                if "@" in line:
                    url_match = re.search(r"https?://\S+", line)
                    if url_match and not code_url:
                        code_url = url_match.group(0).rstrip(".,;)")
                    continue
                raw_entries.append(line)

    authors: list[str] = []
    affiliations: list[str] = []
    seen_authors: set[str] = set()
    seen_affs: set[str] = set()

    for raw in raw_entries:
        text = clean_pdf_text(raw)
        if not text or re.search(r"https?://|@", text):
            continue
        text = re.sub(r"[∗*†‡§¶]+", "", text)
        text = re.sub(r"\b\d+\b", "", text)
        text = text.strip(" ,;·")
        if not text or len(text) <= 2:
            continue
        low = text.casefold()
        if any(
            noise in low
            for noise in (
                "equal technical",
                "equal advising",
                "contributed equally",
                "ours (",
                "dall-e",
                "vqgan",
                "= ",
                "psnr",
                "r-fid",
            )
        ):
            continue
        if "(" in text or ")" in text or "=" in text:
            continue
        parts = [p.strip(" ,;") for p in text.split(",") if p.strip(" ,;")]
        inst_pat = r"\b(?:" + "|".join(re.escape(h) for h in INSTITUTION_HINTS) + r")\b"
        if re.search(inst_pat, low):
            clean_aff = re.sub(r"\s+,", ",", text).strip(" ,")
            if clean_aff and clean_aff.casefold() not in seen_affs:
                seen_affs.add(clean_aff.casefold())
                affiliations.append(clean_aff)
            continue
        for candidate in parts:
            words_c = candidate.split()
            if 2 <= len(words_c) <= 4 and all(w[0].isupper() or w in ("de", "van", "von", "al.") for w in words_c if w):
                key = candidate.casefold()
                if key not in seen_authors:
                    seen_authors.add(key)
                    authors.append(candidate)

    raw_venue = clean_pdf_text(str(metadata.get("venue", "")))
    venue = ""
    if raw_venue and raw_venue.casefold() != "not identified":
        venue_match = re.search(r"\b((?:ICLR|NeurIPS|NIPS|ICML|CVPR|ICCV|ECCV|ACL|EMNLP|NAACL|AAAI|SIGGRAPH)\s+\d{4})\b", raw_venue)
        venue = venue_match.group(1) if venue_match else raw_venue
    return authors[:12], affiliations[:4], venue, code_url


def _infer_domain_tag(title: str, thesis: str, venue: str) -> str:
    """Infer a concise academic domain tag from paper title and core thesis."""
    blob = (title + " " + thesis).casefold()
    if re.search(r"\b(?:diffusion|image synthesis|inpainting|super-resolution|gan|gans)\b", blob):
        domain = "Computer Vision · Generative Modeling"
    elif re.search(r"\b(?:vision transformer|image recognition|imagenet|convolutional|resnet|vtab)\b", blob):
        domain = "Computer Vision · Visual Representation"
    elif re.search(r"\b(?:translation|bleu|transduction|parsing|language|encoder.decoder|recurren)\b", blob):
        domain = "NLP · Sequence Modeling"
    elif re.search(r"\b(?:protein|genomic|molecule|biology|clinical)\b", blob):
        domain = "AI for Science · Computational Biology"
    else:
        domain = "Machine Learning · Empirical Study"
    return f"{venue} · {domain}" if venue else domain


def _format_source_id(source_ids: list[str]) -> str:
    """Format page source ids into concise 'p. X' provenance tags."""
    pages = []
    for sid in source_ids[:3]:
        pages.append(sid.replace("page_", "p. "))
    return " · ".join(pages)


def _normalize_kpi_from_visual_item(label: str, sublabel: str, source_ids: list[str]) -> KPIItem | None:
    """Convert a deck visual_item into a crisp KPIItem if it carries a real number."""
    lab = clean_pdf_text(label)
    sub = clean_pdf_text(sublabel)
    src = _format_source_id(source_ids)

    combined = f"{lab} — {sub}"
    range_mult = re.search(r"(\d+(?:\.\d+)?\s*[–-]\s*\d+(?:\.\d+)?\s*[×x])", combined)
    if range_mult:
        val = range_mult.group(1).replace(" ", "")
        rest = re.sub(r"(?i)approximately\s+", "", lab)
        rest = rest.replace(range_mult.group(1), "").strip(" :,-")
        title = rest.title() if 3 <= len(rest) <= 34 else "Efficiency Gain"
        return KPIItem(value=val, label=title, context=truncate_sentence(sub, 72), source_id=src)

    direct = re.match(
        r"^(\d+(?:\.\d+)?(?:\s*[–-]\s*\d+(?:\.\d+)?)?\s*(?:%|×|x|BLEU|F1|FID|PSNR|days?|hrs?|ms|GB|M\+|B)?)\s*(.*)$",
        lab,
        re.I,
    )
    if direct and re.search(r"\d", direct.group(1)):
        raw_val = direct.group(1).strip()
        tail = direct.group(2).strip(" -–:")
        if tail.lower().startswith("million"):
            num_m = re.match(r"^\d+", raw_val)
            if num_m:
                raw_val = f"{num_m.group(0)}M+" if "or more" in tail.lower() else f"{num_m.group(0)}M"
                tail = re.sub(r"(?i)^million(?:\s+or\s+more)?\s*", "", tail).strip()
        elif tail.lower().startswith("point fid"):
            raw_val = f"−{raw_val} FID"
            tail = "Controlled Compression Gap"
        if len(raw_val) <= 14:
            unit_low = raw_val.casefold()
            fallback_head = (
                "Translation Quality"
                if "bleu" in unit_low
                else "Parsing Transfer"
                if "f1" in unit_low
                else "Training Efficiency"
                if "day" in unit_low or "hr" in unit_low
                else "Classification Accuracy"
                if "%" in unit_low
                else "Synthesis Fidelity"
                if "fid" in unit_low
                else "Key Quantitative Result"
            )
            metric_label = tail[:40].strip() if tail else fallback_head
            if metric_label and metric_label[0].islower():
                metric_label = metric_label[0].upper() + metric_label[1:]
            return KPIItem(
                value=raw_val,
                label=metric_label or "Reported Metric",
                context=truncate_sentence(sub, 74),
                source_id=src,
            )
    return None


def _extract_kpis(
    commitments: dict[str, Any],
    deck_outline: dict[str, Any],
    tables: list[TableAsset],
) -> list[KPIItem]:
    """Extract 3 distinct, high-signal, source-grounded KPI highlights."""
    candidates: list[KPIItem] = []
    seen_values: set[str] = set()

    def push(item: KPIItem | None) -> None:
        if item is None:
            return
        norm_num = re.sub(r"[^\d.]", "", item.value)
        key = norm_num or item.value.casefold()
        if not key or key in seen_values:
            return
        seen_values.add(key)
        candidates.append(item)

    for slide in deck_outline.get("slides", []):
        sids = slide.get("source_ids", [])
        for v_item in slide.get("visual_items", []):
            push(_normalize_kpi_from_visual_item(str(v_item.get("label", "")), str(v_item.get("sublabel", "")), sids))

    anchors = commitments.get("quantitative_anchors") or commitments.get("core_content", {}).get("quantitative_anchors", [])
    must_include = commitments.get("talk_contract", {}).get("must_include", [])
    takeaways = commitments.get("core_content", {}).get("key_takeaways", [])

    prose_pool: list[tuple[str, list[str]]] = []
    for entry in [*anchors, *must_include, *takeaways]:
        if isinstance(entry, dict) and entry.get("text"):
            prose_pool.append((clean_pdf_text(str(entry["text"])), list(entry.get("source_ids", []))))

    patterns: list[tuple[re.Pattern[str], str, str]] = [
        (re.compile(r"speed-?up of at least\s*(\d+(?:\.\d+)?\s*[×x])", re.I), "{0}", "Measured Throughput Speedup"),
        (re.compile(r"(\d+(?:\.\d+)?\s*[–-]\s*\d+(?:\.\d+)?)\s*(?:times|fold|[×x])\s+less\s+pre-?training\s+compute", re.I), "{0}×", "Less Pre-Training Compute"),
        (re.compile(r"(\d+(?:\.\d+)?%)\s+on\s+ImageNet", re.I), "{0}", "ImageNet Transfer Accuracy"),
        (re.compile(r"(\d+(?:\.\d+)?%)\s+accuracy\s+on\s+ImageNet", re.I), "{0}", "ImageNet Classification Accuracy"),
        (re.compile(r"(\d+(?:\.\d+)?%)\s+on\s+CIFAR-100", re.I), "{0}", "CIFAR-100 Transfer Accuracy"),
        (re.compile(r"(\d+(?:\.\d+)?%)\s+on\s+VTAB", re.I), "{0}", "19-Task VTAB Score"),
        (re.compile(r"achieves?\s+(\d+(?:\.\d+)?)\s*BLEU", re.I), "{0} BLEU", "WMT 2014 Translation Score"),
        (re.compile(r"BLEU score of\s+(\d+(?:\.\d+)?)", re.I), "{0} BLEU", "State-of-the-Art BLEU"),
        (re.compile(r"FID of\s+(\d+(?:\.\d+)?)", re.I), "{0} FID", "Synthesis Quality (FID↓)"),
        (re.compile(r"FID gap of\s+(\d+(?:\.\d+)?)", re.I), "−{0} FID", "Controlled Compression Gain"),
        (re.compile(r"factor of at least\s*(\d+(?:\.\d+)?\s*[×x])", re.I), "{0}", "FID Improvement Factor"),
        (re.compile(r"reaches\s+(\d+(?:\.\d+)?)\s*F1", re.I), "{0} F1", "Constituency Parsing F1"),
    ]

    for text, sids in prose_pool:
        for pat, fmt, default_label in patterns:
            match = pat.search(text)
            if match:
                val = fmt.format(match.group(1).replace(" ", ""))
                # Extract the specific sentence containing the match for clean, untruncated context
                matched_sent = next(
                    (s for s in re.split(r"(?<=[.!?])\s+", text) if pat.search(s)),
                    text,
                )
                push(
                    KPIItem(
                        value=val,
                        label=default_label,
                        context=truncate_sentence(matched_sent, 92),
                        source_id=_format_source_id(sids),
                    )
                )

    for tbl in tables:
        headers = tbl.headers
        rows = tbl.rows
        if len(headers) >= 2 and rows:
            for row in reversed(rows):
                if re.search(r"\bours\b|transformer\s*\(big\)|vit-h", str(row[0]), re.I) and len(row) > 1:
                    num_m = re.match(r"^\s*(\d+(?:\.\d+)?)", str(row[1]))
                    if num_m:
                        metric_name = re.sub(r"[↓↑]", "", headers[1]).strip().split()[0]
                        push(
                            KPIItem(
                                value=f"{num_m.group(1)} {metric_name}"[:14],
                                label=f"{clean_pdf_text(row[0])[:32]}",
                                context=truncate_sentence(tbl.short_caption, 74),
                                source_id=tbl.source_id.replace("page_", "p. "),
                            )
                        )
                if len(candidates) >= 5:
                    break

    prioritized = sorted(
        candidates,
        key=lambda item: (
            1 if re.search(r"%|×|BLEU|FID|F1|day|hr|ms|GB", item.value, re.I) else 0,
            1 if len(item.value) <= 11 else 0,
        ),
        reverse=True,
    )
    diverse: list[KPIItem] = []
    unit_counts: dict[str, int] = {}
    overflow_kpis: list[KPIItem] = []
    for item in prioritized:
        unit_m = re.search(r"(%|×|BLEU|FID|F1|days?|hrs?|ms|GB|M\+)", item.value, re.I)
        ukey = unit_m.group(1).lower().rstrip("s") if unit_m else item.value.lower()
        if unit_counts.get(ukey, 0) < 1:
            diverse.append(item)
            unit_counts[ukey] = unit_counts.get(ukey, 0) + 1
        else:
            overflow_kpis.append(item)
    return (diverse + overflow_kpis)[:3]


def _is_quality_table(raw: dict[str, Any]) -> bool:
    """Filter out OCR plot-legend fragments and malformed 1-row artifacts."""
    headers = [clean_pdf_text(str(h)) for h in raw.get("headers", [])]
    rows = raw.get("rows", [])
    caption = clean_pdf_text(str(raw.get("caption", "")))
    non_empty_headers = [h for h in headers if h and h != ")"]
    if len(rows) < 2 or len(non_empty_headers) < 2:
        return False
    if caption.lower().startswith("table on page") and raw.get("extraction") != "booktabs_rules":
        return False
    valid_rows = [
        r for r in rows if sum(1 for cell in r if str(cell).strip()) >= 2
    ]
    return len(valid_rows) >= 2


def _normalize_tables(
    raw_tables: list[dict[str, Any]],
    matched_assets: list[dict[str, Any]],
    anchor_table_ids: list[str] | None = None,
) -> list[TableAsset]:
    """Normalize extracted tables with clean captions, filtered divider rows, and section roles."""
    role_by_id: dict[str, tuple[str, float]] = {}
    for sec in matched_assets:
        kind = str(sec.get("section_kind", "experiments"))
        for ref in sec.get("matched_tables", []):
            tid = str(ref.get("id", ""))
            score = float(ref.get("match_score", 0.0))
            if tid not in role_by_id or score > role_by_id[tid][1]:
                role_by_id[tid] = (kind, score)
    anchor_Order = {tid: idx for idx, tid in enumerate(anchor_table_ids or [])}

    normalized: list[TableAsset] = []
    for raw in raw_tables:
        if not _is_quality_table(raw):
            continue
        tid = str(raw.get("id", f"table_{len(normalized) + 1}"))
        full_cap = clean_pdf_text(str(raw.get("caption", "")))
        short_cap = truncate_sentence(full_cap, 120)
        headers = [clean_pdf_text(str(h)) for h in raw.get("headers", [])]
        clean_rows: list[list[str]] = []
        for row in raw.get("rows", []):
            cells = [clean_pdf_text(str(c)) for c in row]
            if sum(1 for c in cells if c) <= 1:
                continue
            clean_rows.append(cells)
        if len(clean_rows) < 2:
            continue
        role, score = role_by_id.get(tid, ("experiments", 1.0))
        if tid in anchor_Order:
            score += max(0.0, 20.0 - anchor_Order[tid] * 4.0)
        normalized.append(
            TableAsset(
                id=tid,
                caption=full_cap,
                short_caption=short_cap,
                headers=headers,
                rows=clean_rows,
                source_id=str(raw.get("source_id", "")),
                role=role,
                match_score=score,
            )
        )
    return normalized


def _normalize_figures(
    metadata: dict[str, Any], matched_assets: list[dict[str, Any]], source_dir: Path
) -> list[FigureAsset]:
    """Normalize extracted figures with role tags, clean captions, and verified paths."""
    role_by_id: dict[str, tuple[str, float]] = {}
    for sec in matched_assets:
        kind = str(sec.get("section_kind", "other"))
        for ref in sec.get("matched_figures", []):
            fid = str(ref.get("id", ""))
            score = float(ref.get("match_score", 0.0))
            if fid not in role_by_id or score > role_by_id[fid][1]:
                role_by_id[fid] = (kind, score)

    figures: list[FigureAsset] = []
    for raw in metadata.get("figures", []):
        rel_path = str(raw.get("path", ""))
        if not rel_path:
            continue
        abs_path = (source_dir / rel_path).resolve()
        fid = str(raw.get("id", Path(rel_path).stem))
        caption = clean_pdf_text(str(raw.get("caption") or raw.get("clean_caption") or fid))
        short_cap = clean_pdf_text(str(raw.get("clean_caption") or ""))
        if not short_cap or short_cap.endswith("Sec."):
            short_cap = truncate_sentence(caption, 115)
        else:
            short_cap = truncate_sentence(short_cap, 115)
        role, score = role_by_id.get(fid, ("other", 0.0))
        if role in ("other", "abstract"):
            low_cap = caption.casefold()
            if any(k in low_cap for k in ("overview", "architecture", "model", "condition", "attention", "encoder")):
                role = "method"
            elif any(k in low_cap for k in ("compar", "performance", "accuracy", "fid", "vtab", "transfer", "sample", "result")):
                role = "experiments"
            elif any(k in low_cap for k in ("ablation", "filter", "distance", "varying")):
                role = "ablation"
        figures.append(
            FigureAsset(
                id=fid,
                rel_path=rel_path,
                abs_path=abs_path,
                caption=caption,
                short_caption=short_cap,
                width=int(raw.get("width", 800)),
                height=int(raw.get("height", 500)),
                aspect_ratio=float(raw.get("aspect_ratio", 1.6)),
                orientation=str(raw.get("orientation", "wide")),
                source_id=str(raw.get("source_id", "")),
                role=role,
                match_score=score,
            )
        )
    return figures


def _synthesize_bibtex(title: str, authors: list[str], venue: str, source_dir: Path | None) -> str:
    """Build a clean, copy-ready BibTeX citation grounded in extracted metadata."""
    arxiv_id = ""
    year = "2024"
    if source_dir is not None:
        m = re.search(r"(\d{2})(\d{2})\.\d{4,5}", source_dir.name)
        if m:
            arxiv_id = m.group(0)
            yr_num = int(m.group(1))
            year = f"20{yr_num:02d}" if yr_num <= 50 else f"19{yr_num:02d}"
    venue_yr = re.search(r"\b(19\d{2}|20\d{2})\b", venue)
    if venue_yr:
        year = venue_yr.group(1)

    first_surname = authors[0].split()[-1].lower() if authors else "authors"
    first_surname = re.sub(r"[^a-z0-9]", "", first_surname) or "paper"
    first_word = re.sub(r"[^a-z0-9]", "", title.split()[0].lower()) if title.split() else "study"
    cite_key = f"{first_surname}{year}{first_word}"
    author_str = " and ".join(authors) if authors else "Authors"
    booktitle = venue if venue else (f"arXiv preprint arXiv:{arxiv_id}" if arxiv_id else "Technical Report")
    entry_type = "inproceedings" if venue and "arxiv" not in venue.lower() else "article"
    venue_field = "booktitle" if entry_type == "inproceedings" else "journal"
    lines = [
        f"@{entry_type}{{{cite_key},",
        f"  title     = {{{title}}},",
        f"  author    = {{{author_str}}},",
        f"  {venue_field:<9} = {{{booktitle}}},",
        f"  year      = {{{year}}}",
        "}",
    ]
    return "\n".join(lines)


def _infer_beat_role(raw_slide: dict[str, Any], beat_idx: int, total_body: int) -> str:
    """Infer semantic narrative role when upstream PDF section roles collapsed into 'abstract'."""
    role = str(raw_slide.get("role") or raw_slide.get("archetype") or "section").casefold()
    arch = str(raw_slide.get("archetype") or "").casefold()
    if role not in ("abstract", "other", "section"):
        return role
    if arch and arch not in ("abstract", "overview", "title"):
        return arch
    if beat_idx <= 2:
        return "overview"
    title_blob = (str(raw_slide.get("title", "")) + " " + str(raw_slide.get("takeaway", ""))).casefold()
    if beat_idx == total_body or any(k in title_blob for k in ("limit", "future", "open research", "boundar", "takeaway", "conclu")):
        return "limitations" if "limit" in title_blob or "boundar" in title_blob else "conclusion"
    if any(k in title_blob for k in ("patch", "projection", "encoder", "decoder", "architecture", "attention", "conditioning", "token", "mechanism", "head")):
        if not any(k in title_blob for k in ("benchmark", "vtab", "jft", "bleu", "fid", "versus", "comparison")):
            return "method"
    if any(k in title_blob for k in ("benchmark", "transfer", "comparison", "compute", "accuracy", "scale", "dataset", "ablation", "spatial organization")):
        return "experiments"
    return "method" if beat_idx <= max(3, total_body // 2) else "experiments"


def _build_beats(
    commitments: dict[str, Any],
    deck_outline: dict[str, Any],
    figures: list[FigureAsset],
    tables: list[TableAsset],
) -> list[SectionBeat]:
    """Assemble ordered narrative beats with deduplicated figure and table attachments."""
    figs_by_id = {f.id: f for f in figures}
    tbls_by_id = {t.id: t for t in tables}
    used_figs: set[str] = set()
    used_tbls: set[str] = set()
    beats: list[SectionBeat] = []

    slides = deck_outline.get("slides", [])
    body_slides = [
        s for s in slides if s.get("archetype") != "title" and s.get("slide_number") != 1
    ]
    if body_slides:
        total_body = len(body_slides)
        for idx_b, raw_slide in enumerate(body_slides, start=1):
            role = _infer_beat_role(raw_slide, idx_b, total_body)
            beat_figs: list[FigureAsset] = []
            for mfig in raw_slide.get("matched_figures", []):
                fid = str(mfig.get("id", ""))
                if fid in figs_by_id and fid not in used_figs:
                    beat_figs.append(figs_by_id[fid])
                    used_figs.add(fid)
            beat_tbls: list[TableAsset] = []
            for mtbl in raw_slide.get("matched_tables", []):
                tid = str(mtbl.get("id", ""))
                if tid in tbls_by_id and tid not in used_tbls:
                    beat_tbls.append(tbls_by_id[tid])
                    used_tbls.add(tid)
            beats.append(
                SectionBeat(
                    beat_id=str(raw_slide.get("slide_id", f"beat-{len(beats) + 1}")),
                    index=len(beats) + 1,
                    role=role,
                    eyebrow=role.replace("_", " ").title(),
                    title=clean_pdf_text(str(raw_slide.get("title", ""))),
                    takeaway=clean_pdf_text(str(raw_slide.get("takeaway", ""))),
                    bullets=[clean_pdf_text(str(b)) for b in raw_slide.get("bullets", []) if str(b).strip()],
                    speaker_notes=clean_pdf_text(str(raw_slide.get("speaker_notes", ""))),
                    figures=beat_figs,
                    tables=beat_tbls,
                    visual_element=raw_slide.get("visual_element"),
                    visual_items=[
                        {"label": clean_pdf_text(str(it.get("label", ""))), "sublabel": clean_pdf_text(str(it.get("sublabel", "")))}
                        for it in raw_slide.get("visual_items", [])
                        if isinstance(it, dict)
                    ],
                    source_ids=[str(s) for s in raw_slide.get("source_ids", [])],
                )
            )
    else:
        for idx, spine in enumerate(commitments.get("narrative_spine", []), start=1):
            stage = clean_pdf_text(str(spine.get("stage", f"Stage {idx}")))
            low_stage = stage.casefold()
            role = (
                "method"
                if "mechanism" in low_stage or "method" in low_stage
                else "experiments"
                if any(k in low_stage for k in ("evidence", "transfer", "efficiency", "translation"))
                else "limitations"
                if any(k in low_stage for k in ("scope", "boundar", "limit"))
                else "intro"
            )
            beats.append(
                SectionBeat(
                    beat_id=f"spine-{idx}",
                    index=idx,
                    role=role,
                    eyebrow=stage,
                    title=stage,
                    takeaway=clean_pdf_text(str(spine.get("text", ""))),
                    bullets=[],
                    speaker_notes=clean_pdf_text(str(spine.get("text", ""))),
                    source_ids=[str(s) for s in spine.get("source_ids", [])],
                )
            )

    # Distribute remaining unmatched figures and quality tables to matching role beats so nothing is orphaned or dumped.
    remaining_figs = [f for f in figures if f.id not in used_figs]
    for fig in remaining_figs:
        target_roles = (
            ("method", "intro", "overview")
            if fig.role == "method"
            else ("experiments", "results", "limitations")
            if fig.role in ("experiments", "ablation")
            else ("intro", "method", "experiments")
        )
        candidates = [b for b in beats if b.role in target_roles] or beats
        if candidates:
            chosen = min(candidates, key=lambda b: len(b.figures))
            if len(chosen.figures) < 2:
                chosen.figures.append(fig)
                used_figs.add(fig.id)

    remaining_tbls = [t for t in tables if t.id not in used_tbls]
    for tbl in remaining_tbls:
        candidates = [b for b in beats if b.role in ("experiments", "results", "method")] or beats
        if candidates:
            chosen = min(candidates, key=lambda b: len(b.tables))
            if len(chosen.tables) < 2:
                chosen.tables.append(tbl)
                used_tbls.add(tbl.id)

    return beats


def load_multimodal_bundle(
    run_dir: str | Path | None = None,
    plan: "NarrativePlan | None" = None,
) -> MultimodalBundle:
    """Load v2.2 narrative artifacts from run_dir, or gracefully wrap legacy NarrativePlan."""
    resolved_dir = Path(run_dir).resolve() if run_dir is not None else None
    narrative_dir = resolved_dir / "narrative" if resolved_dir is not None else None
    has_commitments = bool(narrative_dir and (narrative_dir / "commitments.json").is_file())

    if has_commitments and resolved_dir is not None and narrative_dir is not None:
        commitments = json.loads((narrative_dir / "commitments.json").read_text(encoding="utf-8"))
        deck_outline = (
            json.loads((narrative_dir / "deck_outline.json").read_text(encoding="utf-8"))
            if (narrative_dir / "deck_outline.json").is_file()
            else {}
        )
        metadata = (
            json.loads((narrative_dir / "metadata.json").read_text(encoding="utf-8"))
            if (narrative_dir / "metadata.json").is_file()
            else {}
        )
        raw_tables = (
            json.loads((narrative_dir / "tables.json").read_text(encoding="utf-8"))
            if (narrative_dir / "tables.json").is_file()
            else []
        )
        matched_assets = (
            json.loads((narrative_dir / "matched_assets.json").read_text(encoding="utf-8"))
            if (narrative_dir / "matched_assets.json").is_file()
            else []
        )
        paper_md = (
            (narrative_dir / "paper_full.md").read_text(encoding="utf-8")
            if (narrative_dir / "paper_full.md").is_file()
            else ""
        )

        raw_title = str(commitments.get("title") or deck_outline.get("title") or metadata.get("title") or (plan.title if plan else ""))
        title = _recover_title(raw_title, paper_md)
        authors, affiliations, venue, code_url = _extract_authors_and_affiliations(metadata, paper_md, title)

        core_content = commitments.get("core_content", {})
        gist = clean_pdf_text(
            str(commitments.get("snapshot", {}).get("one_line_gist", {}).get("text") or commitments.get("core_claim", {}).get("text") or "")
        )
        thesis = clean_pdf_text(
            str(core_content.get("thesis", {}).get("text") or commitments.get("core_claim", {}).get("text") or gist)
        )
        domain_tag = _infer_domain_tag(title, thesis, venue)

        anchor_tids = [
            str(item.get("table_id"))
            for item in commitments.get("quantitative_anchors", [])
            if isinstance(item, dict) and item.get("table_id")
        ]
        figures = _normalize_figures(metadata, matched_assets, resolved_dir)
        tables = _normalize_tables(raw_tables, matched_assets, anchor_table_ids=anchor_tids)
        kpis = _extract_kpis(commitments, deck_outline, tables)
        beats = _build_beats(commitments, deck_outline, figures, tables)

        contributions = [
            clean_pdf_text(str(item.get("text", "")))
            for item in core_content.get("core_contributions", [])
            if isinstance(item, dict) and item.get("text")
        ]
        limitations = [
            clean_pdf_text(str(item.get("text", "")))
            for item in core_content.get("limitations", [])
            if isinstance(item, dict) and item.get("text")
        ]
        if not limitations:
            limitations = [
                clean_pdf_text(str(item.get("text", ""))).replace("Do not extend the finding beyond this reported boundary. ", "")
                for item in commitments.get("must_avoid", [])
                if isinstance(item, dict) and item.get("text")
            ]
        takeaways = [
            clean_pdf_text(str(item.get("text", "")))
            for item in core_content.get("key_takeaways", [])
            if isinstance(item, dict) and item.get("text")
        ]
        if not takeaways and beats:
            takeaways = [b.takeaway for b in beats[-3:] if b.takeaway]

        spine = commitments.get("narrative_spine", [])
        problem_stmt = next(
            (clean_pdf_text(str(s.get("text", ""))) for s in spine if str(s.get("stage", "")).casefold() in ("problem", "question", "motivation")),
            beats[0].takeaway if beats else gist,
        )
        method_stmt = next(
            (clean_pdf_text(str(s.get("text", ""))) for s in spine if "mechanism" in str(s.get("stage", "")).casefold()),
            next((b.takeaway for b in beats if b.role == "method"), thesis),
        )

        slides_dir = resolved_dir / "slides"
        slide_html_paths = sorted(slides_dir.glob("slide_*.html")) if slides_dir.is_dir() else []

        source_ids: list[str] = []
        for s in commitments.get("core_claim", {}).get("source_ids", []):
            if str(s) not in source_ids:
                source_ids.append(str(s))
        for b in beats:
            for s in b.source_ids:
                if s not in source_ids:
                    source_ids.append(s)
        if not source_ids and plan is not None:
            source_ids = [src.id for src in plan.sources]

        return MultimodalBundle(
            has_v22=True,
            source_dir=resolved_dir,
            title=title,
            authors=authors,
            affiliations=affiliations,
            venue=venue,
            domain_tag=domain_tag,
            code_url=code_url,
            one_line_gist=gist or thesis,
            core_thesis=thesis,
            problem_statement=problem_stmt,
            method_summary=method_stmt,
            kpis=kpis,
            contributions=contributions,
            limitations=limitations,
            takeaways=takeaways[:4],
            beats=beats,
            figures=figures,
            tables=tables,
            slide_html_paths=slide_html_paths,
            bibtex=_synthesize_bibtex(title, authors, venue, resolved_dir),
            source_ids=source_ids[:10],
        )

    # Legacy NarrativePlan fallback (unit tests without run_dir)
    if plan is None:
        raise ValueError("Either run_dir with commitments.json or a NarrativePlan is required")
    beats = [
        SectionBeat(
            beat_id=node.id,
            index=idx + 1,
            role=node.relation,
            eyebrow=node.relation.title(),
            title=node.title,
            takeaway=node.text,
            bullets=[],
            speaker_notes=f"{node.title}. {node.text}",
            source_ids=list(node.source_ids),
        )
        for idx, node in enumerate(plan.nodes)
    ]
    return MultimodalBundle(
        has_v22=False,
        source_dir=resolved_dir,
        title=plan.title,
        authors=[],
        affiliations=[],
        venue="",
        domain_tag="Scientific Research Brief",
        code_url="",
        one_line_gist=plan.nodes[0].text if plan.nodes else plan.title,
        core_thesis=plan.nodes[0].text if plan.nodes else plan.title,
        problem_statement=plan.nodes[0].text if plan.nodes else "",
        method_summary=plan.nodes[1].text if len(plan.nodes) > 1 else "",
        kpis=[],
        contributions=[n.text for n in plan.nodes[:3]],
        limitations=[n.text for n in plan.nodes if n.relation == "limitation"],
        takeaways=[n.text for n in plan.nodes[-3:]],
        beats=beats,
        figures=[],
        tables=[],
        slide_html_paths=[],
        bibtex=_synthesize_bibtex(plan.title, [], "", resolved_dir),
        source_ids=[src.id for src in plan.sources],
    )


def render_clean_table_html(
    table: TableAsset,
    *,
    max_rows: int = 6,
    max_cols: int = 6,
    sortable: bool = False,
    table_dom_id: str = "",
) -> str:
    """Render a crisp academic three-line table highlighting author rows or columns."""
    headers = table.headers[:max_cols]
    all_rows = table.rows
    if len(all_rows) > max_rows:
        author_idxs = [
            idx
            for idx, r in enumerate(all_rows)
            if r and re.search(r"\bours\b|transformer|vit-|ldm-", r[0], re.I)
        ]
        keep = sorted(set([0, 1, *author_idxs[-3:], len(all_rows) - 2, len(all_rows) - 1]))[:max_rows]
        rows = [all_rows[i] for i in keep]
    else:
        rows = all_rows

    own_col_idxs = {
        idx for idx, h in enumerate(headers) if idx > 0 and re.search(r"\bours\b|\bvit\b|\bproposed\b", h, re.I)
    }
    id_attr = f' id="{escape(table_dom_id, quote=True)}"' if table_dom_id else ""
    sort_cls = " sortable-table" if sortable else ""

    th_cells: list[str] = []
    for col_idx, h in enumerate(headers):
        col_cls = ' class="best-col"' if col_idx in own_col_idxs else ""
        if sortable:
            label_txt = escape(h or "Item")
            th_cells.append(
                f'<th{col_cls} data-col="{col_idx}" tabindex="0" role="button" '
                f'aria-label="Sort by {label_txt}">{label_txt} <span class="sort-ind">↕</span></th>'
            )
        else:
            th_cells.append(f"<th{col_cls}>{escape(h)}</th>")

    body_trs: list[str] = []
    for row in rows:
        padded = [row[i] if i < len(row) else "" for i in range(len(headers))]
        is_own_row = bool(padded and re.search(r"\bours\b|transformer\s*\((?:big|4|base)\)|^vit-", padded[0], re.I))
        tr_cls = ' class="best-row"' if is_own_row and not own_col_idxs else ""
        tds: list[str] = []
        for col_idx, cell in enumerate(padded):
            td_cls = ' class="best-col"' if col_idx in own_col_idxs else ""
            col_name = headers[col_idx] if col_idx < len(headers) and headers[col_idx] else "Item"
            data_lbl = f' data-label="{escape(col_name, quote=True)}"' if sortable else ""
            tds.append(f"<td{td_cls}{data_lbl}>{escape(cell)}</td>")
        body_trs.append(f"<tr{tr_cls}>{''.join(tds)}</tr>")

    cap_text = table.short_caption
    return (
        f'<div class="native-table-wrap" data-spatial="block">'
        f'<div class="tbl-caption">{escape(cap_text)}</div>'
        f'<table{id_attr} class="academic-table{sort_cls}">'
        f"<thead><tr>{''.join(th_cells)}</tr></thead>"
        f"<tbody>{''.join(body_trs)}</tbody></table></div>"
    )


def _format_bar_label(raw_label: str) -> str:
    """Clean and abbreviate model names cleanly without slicing mid-parenthesis."""
    cleaned = re.sub(r"\s*\[[0-9,\s]+\]", "", raw_label).strip()
    cleaned = re.sub(r"\(base model\)", "(base)", cleaned, flags=re.I)
    cleaned = re.sub(r"\(big model\)", "(big)", cleaned, flags=re.I)
    cleaned = re.sub(r"\bEnsemble\b", "Ens.", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= 26:
        return cleaned
    # Drop trailing parenthetical note rather than slicing inside parentheses
    no_paren = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned).strip()
    return no_paren[:26] if no_paren else cleaned[:26]


def render_zero_baseline_chart_svg(table: TableAsset, accent: str = "#4338CA") -> str:
    """Render a zero-baseline vector SVG horizontal bar chart from either model-rows or model-columns."""
    headers = table.headers
    rows = table.rows
    if len(headers) < 2 or not rows:
        return ""

    own_cols = [idx for idx, h in enumerate(headers) if idx > 0 and re.search(r"\bours\b|\bvit\b|\bproposed\b", h, re.I)]
    bars_data: list[tuple[str, float, str, bool]] = []
    metric_title = ""

    if own_cols:
        # Model-as-column orientation (e.g., ViT Table 2 where rows are ImageNet / VTAB)
        target_row = rows[0]
        metric_title = f"{target_row[0]} Accuracy (%)" if target_row[0] else "Benchmark Score"
        for col_idx in range(1, len(headers)):
            if col_idx >= len(target_row):
                continue
            cell = target_row[col_idx]
            m = re.match(r"^\s*(\d+(?:\.\d+)?)", cell)
            if m:
                val = float(m.group(1))
                paren = re.search(r"\(([^)]+)\)", headers[col_idx])
                prefix = re.sub(r"\s*\([^)]*\)", "", headers[col_idx]).strip()
                short_label = f"{paren.group(1)}" if (paren and "ours" in prefix.casefold()) else (prefix or headers[col_idx])
                raw_disp = m.group(1)
                bars_data.append((_format_bar_label(short_label), val, raw_disp, col_idx in own_cols))
    else:
        # Model-as-row orientation (e.g., LDM Table 3 or Attention Table 2)
        for col_idx in range(1, len(headers)):
            col_header = headers[col_idx]
            multi_bleu = "en-de" in col_header.casefold() and "en-fr" in col_header.casefold()
            cand: list[tuple[str, float, str, bool]] = []
            for row in rows:
                if col_idx >= len(row) or not row[0]:
                    continue
                cell = row[col_idx].strip()
                nums = re.findall(r"\d+(?:\.\d+)?", cell)
                if not nums:
                    continue
                val = float(nums[0])
                if multi_bleu and len(nums) == 1 and val > 33.0:
                    # Skip EN-FR-only rows when charting EN-DE first column
                    continue
                label = _format_bar_label(row[0])
                is_own = bool(re.search(r"\bours\b|transformer|vit-|ldm-", row[0], re.I))
                cand.append((label, val, nums[0], is_own))
            if len(cand) >= 3 and any(item[3] for item in cand):
                bars_data = cand[-6:]
                metric_title = clean_pdf_text(col_header.split("EN-FR")[0]).strip() if multi_bleu else col_header
                break

    if len(bars_data) < 2:
        return ""

    max_val = max(v for _, v, _, _ in bars_data) or 1.0
    width = 650
    row_h = 30
    top_pad = 36
    bottom_pad = 22
    height = top_pad + len(bars_data) * row_h + bottom_pad
    x0 = 222
    span = 342

    lower_better = "↓" in metric_title or "fid" in metric_title.casefold() or "ppl" in metric_title.casefold()
    dir_note = " (lower is better)" if lower_better else ""
    title_txt = escape((metric_title + dir_note)[:48])

    elements: list[str] = [
        f'<text x="{x0}" y="22" font-size="15" font-weight="700" fill="#0F172A">{title_txt}</text>',
        f'<line x1="{x0}" y1="{top_pad - 4}" x2="{x0}" y2="{height - bottom_pad + 2}" stroke="#64748B" stroke-width="1.5"/>',
        f'<text x="{x0}" y="{height - 4}" font-size="14.5" fill="#475569" text-anchor="middle">0</text>',
    ]
    for idx, (label, val, raw_txt, is_own) in enumerate(bars_data):
        y = top_pad + idx * row_h
        bar_w = max(8.0, (val / max_val) * span)
        fill = accent if is_own else "#94A3B8"
        weight = "700" if is_own else "500"
        ink = "#0F172A" if is_own else "#334155"
        cls_name = "author-bar" if is_own else "baseline-bar"
        elements.append(
            f'<text x="{x0 - 10}" y="{y + 16}" text-anchor="end" font-size="14.5" font-weight="{weight}" fill="{ink}">{escape(label)}</text>'
        )
        elements.append(
            f'<rect class="{cls_name}" x="{x0}" y="{y + 2}" width="{bar_w:.1f}" height="19" rx="4" fill="{fill}"/>'
        )
        elements.append(
            f'<text x="{x0 + bar_w + 8:.1f}" y="{y + 16}" font-size="14.5" font-weight="{weight}" fill="{ink}">{escape(raw_txt)}</text>'
        )

    return (
        f'<div class="svg-chart-wrap" data-spatial="block">'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Zero-baseline comparison chart">'
        + "".join(elements)
        + "</svg></div>"
    )
