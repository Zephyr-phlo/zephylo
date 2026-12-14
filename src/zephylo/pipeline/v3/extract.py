"""Zephylo v3 Stage 1: frozen ArcDeck-faithful Docling extraction (``arcdeck_docling_v2``).

Ported from ``paper_struct_lab/extractor.py`` (v1) with two frozen additions:

1. Canonical exhibit IDs.  Figures *and* tables are named after the real caption
   number printed in the PDF (``figure_2`` / ``figure_2a`` / ``table_6``).  Docling's
   caption attribution is cross-checked against PyMuPDF caption blocks on the same
   page; a table without any caption never takes an existing table number and is
   named ``table_unnumbered_p<page>_<k>``.
2. Appendix isolation.  Every exhibit located after the References page (or whose
   caption is an appendix-only visualisation) is flagged ``is_appendix`` and moved
   to ``appendix_figures`` / ``appendix_tables``.  Downstream stages only see main
   body exhibits.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def _resolve_docling_python() -> Path:
    env = os.environ.get("ZEPHYLO_DOCLING_PYTHON")
    if env:
        return Path(env)
    # Default to the running interpreter (the project venv, which has docling).
    # ``sys.executable`` resolves to python.exe on Windows and the venv python
    # elsewhere, so no platform-specific sibling lookup or hardcoded path is needed.
    if sys.executable and Path(sys.executable).is_file():
        return Path(sys.executable)
    return Path(sys.executable or "python")


DOCLING_PYTHON = _resolve_docling_python()
SECTION_PARSER_VERSION = 2
WORKER_SCRIPT = Path(__file__).resolve().parent / "docling_worker.py"
EXTRACTOR_VERSION = "arcdeck_docling_v2"
LEGACY_RAW_VERSION = "arcdeck_docling_v1"  # identical worker output; reused as raw seed
REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CACHE = REPO_ROOT / "data/v3_cache"
LAB_CACHE = REPO_ROOT.parent / "paper_struct_lab/cache"

FIG_CAP_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s*(\d+)\s*[:.]", re.I)
TAB_CAP_RE = re.compile(r"^\s*Table\s*(\d+)\s*[:.]", re.I)
APPENDIX_CAP_RE = re.compile(
    r"\b(appendix|supplementary|attention heads exhibit|anaphora|layer \d+ of \d+|best of n baseline)\b",
    re.I,
)
RAW_FILES = ("markdown.md", "images.json", "tables.json", "references.json", "docling_summary.json")


# ---------------------------------------------------------------------------
# Markdown -> sections (unchanged from the frozen v1 lab extractor)
# ---------------------------------------------------------------------------
def _classify_section(title: str) -> str:
    low = title.lower()
    if "abstract" in low:
        return "abstract"
    if "intro" in low or "background" in low or "motivation" in low:
        return "intro"
    if "related" in low or "prior" in low:
        return "related"
    if "ablation" in low or "analysis" in low:
        return "ablation"
    if "experiment" in low or "result" in low or "eval" in low or "benchmark" in low:
        return "experiments"
    if "limit" in low or "discuss" in low or "broader" in low:
        return "limitations"
    if "conclu" in low or "summary" in low:
        return "conclusion"
    return "method"


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:28] or "section"


def _clean(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`]{1,3}", "", text)
    return re.sub(r"\s+", " ", text).strip()


_SECTION_NUMBER = re.compile(r"^(?:\d+|[IVXLCDM]+)[.)]?\s+")
_FRONT_LABELS = {
    "articleinfo", "articleinformation", "researchpaper", "researcharticle",
    "originalarticle", "originalresearch", "fullpaper", "reviewarticle",
    "keywords", "highlights", "graphicalabstract", "openaccess", "articlehistory",
}
_SECTION_LABELS = {
    "abstract", "introduction", "background", "relatedwork", "methods",
    "materialsandmethods", "methodology", "results", "discussion", "resultsanddiscussion",
    "conclusions", "conclusion", "摘要", "引言", "绪论", "方法", "结果", "讨论", "结论",
}


def parse_markdown_sections(md_body: str, fallback_title: str) -> tuple[str, list[dict[str, Any]]]:
    title = fallback_title
    front_titles: list[str] = []
    sections: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    sub: str | None = None
    buf: list[str] = []

    def new_preamble() -> dict[str, Any]:
        return {"id": "sec_preamble", "key": "preamble", "title": "Preamble", "kind": "abstract",
                "subsections": [], "paragraphs": []}

    def flush() -> None:
        nonlocal buf
        if not buf or cur is None:
            buf = []
            return
        raw = "\n".join(buf).strip()
        buf = []
        if raw.startswith("|") and "\n|---" in raw:
            return
        cleaned = _clean(raw)
        if len(cleaned) < 25:
            return
        cur["paragraphs"].append({
            "id": f"{cur['key']}_{len(cur['paragraphs'])}",
            "subsection": sub or "",
            "text": cleaned,
            "cited_figures": sorted({int(m) for m in re.findall(r"Fig(?:ure)?\.?\s*(\d+)", cleaned, re.I)}),
            "cited_tables": sorted({int(m) for m in re.findall(r"Tab(?:le)?\.?\s*(\d+)", cleaned, re.I)}),
        })

    for line in md_body.splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        h = re.match(r"^(#{1,3})\s+(.+)$", s)
        if h:
            flush()
            level = len(h.group(1))
            heading = _clean(h.group(2))
            if not heading:
                continue
            label = re.sub(r"[\s:：.]+", "", heading).casefold()
            if label in {"declarationofcompetinginterest", "declarationofcompetinginterests",
                         "conflictofinterest", "conflictsofinterest", "authorcontributions",
                         "creditauthorshipcontributionstatement", "dataavailability", "funding"}:
                break
            if label in ("abstract", "摘要"):
                heading = "Abstract"
            low = heading.lower()
            numbered = bool(_SECTION_NUMBER.match(heading))
            numbered_sub = bool(re.match(r"^\d+\.\d+(?:\.\d+)*\b", heading))
            in_front = cur is None or cur["id"] == "sec_preamble"
            if in_front and not numbered and not numbered_sub and label not in _SECTION_LABELS:
                # Journal names, article type and title often have the same Markdown level.
                if label not in _FRONT_LABELS and not low.startswith(("doi:", "https://", "journal homepage")):
                    front_titles.append(heading)
                cur = new_preamble()
                continue
            minor_sub = (
                not in_front and not numbered and label not in _SECTION_LABELS
                and not any(k in low for k in ("abstract", "acknowledg", "conclusion", "reference", "appendix"))
                and len(sections) >= 1
            )
            if (level >= 3 or numbered_sub or minor_sub) and cur is not None and cur["id"] != "sec_preamble":
                sub = heading
                if heading not in cur["subsections"]:
                    cur["subsections"].append(heading)
                continue
            if cur is not None and cur["id"] != "sec_preamble" and cur["paragraphs"]:
                sections.append(cur)
            idx = len(sections) + 1
            sub = None
            cur = {"id": f"sec_{idx}", "key": f"{_slugify(heading)}_{idx}", "title": heading,
                   "kind": _classify_section(heading), "subsections": [], "paragraphs": []}
            continue
        if cur is None:
            cur = new_preamble()
        buf.append(s)
    flush()
    if cur is not None and cur["id"] != "sec_preamble" and cur["paragraphs"]:
        sections.append(cur)
    total = sum(sum(len(p["text"]) for p in s["paragraphs"]) for s in sections)
    for s in sections:
        n = sum(len(p["text"]) for p in s["paragraphs"])
        s["text_len"] = n
        s["tp"] = round(n / max(1, total), 4)
    if front_titles:
        title = max(front_titles, key=len)
    return title, sections


# ---------------------------------------------------------------------------
# PDF caption index (PyMuPDF) used to verify / repair Docling caption attribution
# ---------------------------------------------------------------------------
def pdf_caption_index(pdf_path: Path) -> dict[str, Any]:
    """Return {'references_page': int|None, 'captions': [{kind, number, page, y, text}]}."""
    import pymupdf

    caps: list[dict[str, Any]] = []
    ref_page = None
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc, start=1):
            for block in page.get_text("dict").get("blocks", []):
                lines = [
                    ("".join(sp.get("text", "") for sp in ln.get("spans", [])).strip(), ln.get("bbox"))
                    for ln in block.get("lines", [])
                ]
                lines = [(t, bb) for t, bb in lines if t]
                if not lines:
                    continue
                full = " ".join(t for t, _ in lines)
                if ref_page is None and re.fullmatch(r"(?:\d+\s+)?References", full, re.I):
                    ref_page = pno
                # A caption may start mid-block (PyMuPDF merges it with the preceding paragraph).
                for li, (t, bb) in enumerate(lines):
                    for kind, rx in (("figure", FIG_CAP_RE), ("table", TAB_CAP_RE)):
                        m = rx.match(t)
                        if m:
                            text = " ".join(" ".join(x for x, _ in lines[li:]).split())
                            caps.append({"kind": kind, "number": int(m.group(1)), "page": pno,
                                         "y": float(bb[1]), "x": float(bb[0]), "text": text[:400]})
    # Keep the first occurrence of each (kind, number) — in-text mentions rarely start a block with "Table N:".
    seen: set[tuple[str, int]] = set()
    uniq = []
    for c in caps:
        key = (c["kind"], c["number"])
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return {"references_page": ref_page, "captions": uniq}


def _locate_table_y(pdf_path: Path, page_no: int, markdown: str) -> float | None:
    """Find the vertical position of a table on its page by searching a distinctive header cell."""
    import pymupdf

    cells = [c.strip() for ln in (markdown or "").splitlines() if ln.strip().startswith("|")
             for c in ln.strip().strip("|").split("|")]
    cells = [c for c in cells if len(c) >= 4 and not re.fullmatch(r"[-:\s\d.±%]+", c)]
    with pymupdf.open(str(pdf_path)) as doc:
        if not 1 <= page_no <= len(doc):
            return None
        page = doc[page_no - 1]
        for cell in cells[:8]:
            hits = page.search_for(cell[:40])
            if hits:
                return float(hits[0].y0)
    return None


def _canonicalize(
    items: list[dict[str, Any]],
    kind: str,
    caps: list[dict[str, Any]],
    pdf_path: Path | None,
) -> list[dict[str, Any]]:
    """Assign caption-true IDs to Docling figures or tables (frozen v2 rules)."""
    rx = FIG_CAP_RE if kind == "figure" else TAB_CAP_RE
    page_caps: dict[int, list[dict[str, Any]]] = {}
    for c in caps:
        if c["kind"] == kind:
            page_caps.setdefault(c["page"], []).append(c)
    by_num = {c["number"]: c for c in caps if c["kind"] == kind}

    out = [dict(it) for it in items]
    for it in out:
        m = rx.match(it.get("caption") or "")
        it["_num"] = int(m.group(1)) if m else None
        if not m and it.get("caption") and kind == "table" and FIG_CAP_RE.match(it["caption"]):
            it["_misattributed_caption"] = it["caption"]  # e.g. ResNet "Figure 4" glued onto Table 2

    pages = sorted({int(it.get("page", 1)) for it in out})
    for pno in pages:
        group = [it for it in out if int(it.get("page", 1)) == pno]
        pcs = sorted(page_caps.get(pno, []), key=lambda c: c["number"])
        if pcs and len(group) == len(pcs):
            # Rule 1: one item per printed caption on this page -> align in order.
            for it, c in zip(group, pcs):
                it["_num"] = c["number"]
            continue
        claimed = {it["_num"] for it in group if it["_num"] is not None}
        free = [c for c in pcs if c["number"] not in claimed]
        for gi, it in enumerate(group):
            if it["_num"] is not None:
                continue
            if free and kind == "table" and pdf_path is not None:
                # Rule 2 (tables): nearest free caption to the located table body.
                y = _locate_table_y(pdf_path, pno, it.get("markdown", ""))
                if y is not None:
                    best = min(free, key=lambda c: abs(c["y"] - y))
                    it["_num"] = best["number"]
                    free.remove(best)
                    continue
            if len(free) == 1 and sum(1 for g in group if g["_num"] is None) == 1:
                it["_num"] = free.pop()["number"]
                continue
            nxt = group[gi + 1] if gi + 1 < len(group) else None
            if kind == "figure" and nxt is not None and nxt["_num"] is not None:
                it["_sub"] = f"{nxt['_num']}a"  # Rule 3: sub-panel of the next captioned figure
    used: set[str] = set()
    unnumbered = 0
    for it in out:
        num = it.pop("_num")
        sub = it.pop("_sub", None)
        it.pop("_misattributed_caption", None)
        if num is not None:
            cid = f"{kind}_{num}"
            if cid in used:
                cid = f"{kind}_{num}b"
            it["number"] = num
            cap = by_num.get(num)
            if cap and not rx.match(it.get("caption") or ""):
                it["caption"] = cap["text"]
                it["caption_source"] = "pdf_caption_block"
            elif cap and rx.match(it.get("caption") or "") and int(rx.match(it["caption"]).group(1)) != num:
                it["caption"] = cap["text"]
                it["caption_source"] = "pdf_caption_block"
            it["needs_caption_fix"] = False
        elif sub:
            cid = f"{kind}_{sub}"
            it["number"] = int(re.match(r"\d+", sub).group(0))
            it["caption"] = it.get("caption") if rx.match(it.get("caption") or "") else (
                f"Sub-panel of {kind.title()} {it['number']}"
            )
        else:
            unnumbered += 1
            cid = f"{kind}_unnumbered_p{it.get('page', 0)}_{unnumbered}"
            it["number"] = None
        it["raw_id"] = it.get("id")
        it["id"] = cid
        used.add(cid)
    return out


def _appendix_cutoff(page_count: int, ref_page: int | None, figures: list[dict[str, Any]]) -> int:
    if ref_page:
        return ref_page
    cutoff = page_count
    if page_count >= 13:
        fig_pages = sorted(int(f.get("page", 1)) for f in figures)
        for a, b in zip(fig_pages, fig_pages[1:]):
            if b - a >= 5 and a <= 12:
                return a + 2
    return cutoff


def build_v2(raw_dir: Path, pdf_path: Path, out_dir: Path, paper_id: str) -> dict[str, Any]:
    md_body = (raw_dir / "markdown.md").read_text(encoding="utf-8")
    figures = json.loads((raw_dir / "images.json").read_text(encoding="utf-8"))
    tables = json.loads((raw_dir / "tables.json").read_text(encoding="utf-8"))
    references = json.loads((raw_dir / "references.json").read_text(encoding="utf-8"))
    summary = json.loads((raw_dir / "docling_summary.json").read_text(encoding="utf-8"))
    page_count = int(summary["page_count"])

    index = pdf_caption_index(pdf_path)
    caps = index["captions"]
    # Docling sometimes glues a figure caption onto a table item; offer it back to figures.
    figures = _canonicalize(figures, "figure", caps, pdf_path)
    tables = _canonicalize(tables, "table", caps, pdf_path)

    cutoff = _appendix_cutoff(page_count, index["references_page"], figures)
    for rec in figures + tables:
        rec["is_appendix"] = bool(int(rec.get("page", 1)) > cutoff or APPENDIX_CAP_RE.search(rec.get("caption") or ""))
        rec["is_ablation"] = bool(re.search(r"\b(ablat|variation|sensitivity|hyperparam|component)\b",
                                            rec.get("caption") or "", re.I))
    main_figs = [f for f in figures if not f["is_appendix"]]
    main_tabs = [t for t in tables if not t["is_appendix"]]
    title, sections = parse_markdown_sections(md_body, pdf_path.stem.replace("_", " "))
    # Keep the byline out of section text. The renderer checks it for plausible names.
    byline = ""
    lines = md_body.splitlines()
    for i, line in enumerate(lines[:60]):
        if _clean(line.lstrip("# ")) == title:
            byline = next((s.strip() for s in lines[i + 1:i + 5] if s.strip()), "")
            if byline.startswith("#") or len(byline) > 140:
                byline = ""
            break

    result = {
        "extractor": EXTRACTOR_VERSION,
        "section_parser_version": SECTION_PARSER_VERSION,
        "engine": "Docling (ArcDeck Native A1+A2+Postprocess) + v2 caption canonicalisation",
        "paper_id": paper_id,
        "filename": pdf_path.name,
        "title": title,
        "byline": byline,
        "page_count": page_count,
        "references_page": index["references_page"],
        "appendix_cutoff_page": cutoff,
        "out_dir": str(out_dir),
        "sections": sections,
        "figures": main_figs,
        "tables": main_tabs,
        "appendix_figures": [f for f in figures if f["is_appendix"]],
        "appendix_tables": [t for t in tables if t["is_appendix"]],
        "references": references,
        "stats": {
            "section_count": len(sections),
            "paragraph_count": sum(len(s["paragraphs"]) for s in sections),
            "figure_count": len(main_figs),
            "table_count": len(main_tabs),
            "appendix_exhibits_isolated": len(figures) + len(tables) - len(main_figs) - len(main_tabs),
            "body_chars": len(md_body),
        },
    }
    (out_dir / "extracted.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _seed_from_v1(pdf_path: Path, paper_hash: str, out_dir: Path) -> bool:
    """Reuse byte-identical raw Docling worker output from a v1 cache if available."""
    for root in (DEFAULT_CACHE, LAB_CACHE):
        cand = root / f"{pdf_path.stem}_{paper_hash}_{LEGACY_RAW_VERSION}"
        if all((cand / f).is_file() for f in RAW_FILES) and (cand / "figures").is_dir():
            for f in RAW_FILES:
                shutil.copy2(cand / f, out_dir / f)
            shutil.copytree(cand / "figures", out_dir / "figures", dirs_exist_ok=True)
            return True
    return False


def extract_paper(pdf_path: Path, cache_dir: Path | None = None, *, force: bool = False,
                  docling_scale: float = 4.0) -> dict[str, Any]:
    """Run (or load cached) frozen v2 extraction for a PDF."""
    pdf_path = Path(pdf_path).resolve()
    cache_dir = Path(cache_dir or DEFAULT_CACHE)
    paper_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]
    paper_id = f"{pdf_path.stem}_{paper_hash}_{EXTRACTOR_VERSION}"
    out_dir = cache_dir / paper_id
    cached = out_dir / "extracted.json"
    if cached.is_file() and not force:
        data = json.loads(cached.read_text(encoding="utf-8"))
        if (data.get("extractor") == EXTRACTOR_VERSION
                and data.get("section_parser_version") == SECTION_PARSER_VERSION):
            return data
    out_dir.mkdir(parents=True, exist_ok=True)
    if not all((out_dir / f).is_file() for f in RAW_FILES):
        if not _seed_from_v1(pdf_path, paper_hash, out_dir):
            if not DOCLING_PYTHON.is_file():
                raise RuntimeError(f"Docling runtime not found at {DOCLING_PYTHON}")
            proc = subprocess.run(
                [str(DOCLING_PYTHON), str(WORKER_SCRIPT), str(pdf_path), str(out_dir), "--scale", str(docling_scale)],
                capture_output=True, text=True, timeout=600,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Docling extraction failed:\n{proc.stderr[-1500:]}")
    return build_v2(out_dir, pdf_path, out_dir, paper_id)
