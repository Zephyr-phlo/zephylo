"""Zephylo v3 renderers: outline_v3 -> slides (screen), video (speech), poster/web (hero_kpis).

The v3 path never re-derives KPIs with regexes: poster/web headline numbers come only
from ``outline.hero_kpis``.  Slides show only ``title`` + ``screen`` + exhibits; video
narration reads only ``speech``.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from html import escape
from pathlib import Path
from typing import Any

from zephylo.contracts.outline_v3 import OutlineV3

SLIDE_W, SLIDE_H = 1280, 720
DEFAULT_PARAMS = {"font_scale": 1.0, "img_ratio": 0.56, "layout": "split"}


# ---------------------------------------------------------------------------
# Exhibit helpers
# ---------------------------------------------------------------------------
def exhibit_index(paper: dict[str, Any]) -> dict[str, dict[str, Any]]:
    idx = {}
    for f in paper["figures"]:
        idx[f["id"]] = {**f, "kind": "figure"}
    for t in paper["tables"]:
        idx[t["id"]] = {**t, "kind": "table"}
    return idx


def _autocrop_white_border(src: Path, dst: Path) -> None:
    """Copy PNG while trimming excess pure-white outer margins (>6px pad preserved) so figures fill frames cleanly."""
    try:
        from PIL import Image, ImageChops

        with Image.open(src) as im:
            rgb = im.convert("RGB")
            bg = Image.new("RGB", rgb.size, (255, 255, 255))
            diff = ImageChops.difference(rgb, bg).convert("L")
            # Threshold tiny compression noise (<10)
            mask = diff.point(lambda p: 255 if p > 12 else 0)
            bbox = mask.getbbox()
            if bbox:
                w, h = rgb.size
                pad = 8
                crop_box = (
                    max(0, bbox[0] - pad),
                    max(0, bbox[1] - pad),
                    min(w, bbox[2] + pad),
                    min(h, bbox[3] + pad),
                )
                # Only crop if it trims meaningful whitespace and keeps valid dimensions
                if (crop_box[2] - crop_box[0]) >= 80 and (crop_box[3] - crop_box[1]) >= 60:
                    im.crop(crop_box).save(dst)
                    return
    except Exception:
        pass
    shutil.copy2(src, dst)


def copy_exhibits(outline: OutlineV3, paper: dict[str, Any], out: Path) -> dict[str, str]:
    """Copy used exhibit PNGs into ``out/figures`` (with white-margin trim) and return id -> relative path."""
    idx = exhibit_index(paper)
    src_root = Path(paper["out_dir"])
    dst = out / "figures"
    dst.mkdir(parents=True, exist_ok=True)
    rel = {}
    for s in outline.slides:
        for eid in s.exhibits:
            ex = idx.get(eid)
            if not ex:
                continue
            target = dst / f"{eid}.png"
            _autocrop_white_border(src_root / ex["path"], target)
            rel[eid] = f"figures/{eid}.png"
    return rel


def _caption(ex: dict[str, Any] | None, eid: str) -> str:
    cap = (ex or {}).get("caption") or eid.replace("_", " ").title()
    first = re.split(r"(?<=[.:])\s", cap, maxsplit=2)
    short = " ".join(first[:2]) if len(first) > 1 else cap
    return short[:130]


# ---------------------------------------------------------------------------
# Slides (read `screen`)
# ---------------------------------------------------------------------------
SLIDE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1280px;height:720px;overflow:hidden;background:#fff}
body{font-family:"Inter","Helvetica Neue",Arial,sans-serif;color:#0f172a}
.slide{position:relative;width:1280px;height:720px;display:grid;grid-template-rows:auto 1fr 40px;padding:40px 56px 0 56px;gap:18px;background:#fff}
header{display:flex;flex-direction:column;gap:6px;border-left:6px solid var(--accent);padding-left:18px}
.eyebrow{font-size:14px;letter-spacing:.08em;text-transform:uppercase;color:#475569;font-weight:600}
h1{font-size:calc(34px * var(--fs));line-height:1.15;font-weight:750;color:#0f172a}
main{display:grid;gap:28px;min-height:0;align-items:center}
main.split{grid-template-columns:calc((1 - var(--ir)) * 100%) 1fr}
main.stack{grid-template-rows:auto 1fr}
main.text{grid-template-columns:1fr}
.screen{list-style:none;display:flex;flex-direction:column;gap:16px;min-height:0}
.screen li{font-size:calc(25px * var(--fs));line-height:1.3;padding:10px 0 10px 18px;border-left:3px solid #cbd5e1;color:#1e293b}
.screen li:first-child{border-left-color:var(--accent);font-weight:650;color:#0f172a}
main.stack .screen{flex-direction:row;gap:18px}
main.stack .screen li{flex:1;font-size:calc(20px * var(--fs))}
main.text .screen li{font-size:calc(30px * var(--fs))}
figure{display:flex;flex-direction:column;gap:8px;min-height:0;height:100%;justify-content:center}
figure .imgs{display:flex;gap:14px;min-height:0;flex:1;align-items:center;justify-content:center}
figure img{max-width:100%;max-height:calc(var(--imgh) * 1px);object-fit:contain;min-width:0}
figcaption{font-size:14px;line-height:1.3;color:#475569}
.slide-tbl-card{background:#f8fafc;border:1px solid #cbd5e1;border-radius:12px;padding:16px 20px;display:flex;flex-direction:column;gap:10px;width:100%}
.slide-tbl-cond{display:inline-block;align-self:flex-start;background:#eef2ff;color:#3730a3;font-size:13px;font-weight:700;padding:3px 10px;border-radius:999px}
.slide-tbl{width:100%;border-collapse:collapse;background:#fff;font-size:18px}
.slide-tbl th{border-top:2.5px solid #0f172a;border-bottom:1.5px solid #0f172a;padding:8px 10px;text-align:left;font-weight:750;color:#0f172a}
.slide-tbl td{padding:8px 10px;border-bottom:1px solid #e2e8f0;color:#1e293b}
.slide-tbl tbody tr:last-child td{border-bottom:2.5px solid #0f172a;font-weight:750;background:#f0fdfa;color:#0f172a}
footer{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:#475569;border-top:1px solid #e2e8f0}
"""


def _render_slide_sliced_table(ex: dict[str, Any], eid: str, slice_spec: Any = None) -> str:
    """Render a high-legibility sliced HTML comparison table for projection when markdown rows exist."""
    from zephylo.contracts.logic_v4 import slice_parsed_table

    headers, rows = _parse_md_table(ex.get("markdown", ""))
    if not headers or not rows:
        return ""
    s_headers, s_rows = slice_parsed_table(headers, rows, slice_spec, max_rows=4, max_cols=5)
    cond = getattr(slice_spec, "condition_note", "") if slice_spec else ""
    cond_html = f'<span class="slide-tbl-cond">{escape(cond)}</span>' if cond else ""
    ths = "".join(f"<th>{escape(h)}</th>" for h in s_headers)
    trs = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in s_rows)
    cap = _caption(ex, eid)
    return (
        f'<div class="slide-tbl-card" data-spatial="block">{cond_html}'
        f'<table class="slide-tbl"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table>'
        f"<figcaption>{escape(cap)}</figcaption></div>"
    )


def render_slide_html(outline: OutlineV3, n: int, rel_ex: dict[str, str], paper: dict[str, Any],
                      params: dict[str, Any] | None = None, accent: str = "#4338ca",
                      table_slice: Any = None) -> str:
    s = outline.slides[n - 1]
    p = {**DEFAULT_PARAMS, **(params or {})}
    idx = exhibit_index(paper)
    exs = [e for e in s.exhibits if e in rel_ex or e in idx]
    layout = p["layout"] if exs else "text"
    imgh = 470 if layout == "split" else 300
    lines = "".join(f"<li>{escape(x)}</li>" for x in s.screen) or f"<li>{escape(s.core_takeaway)}</li>"
    fig = ""
    if exs:
        primary_ex = idx.get(exs[0])
        if primary_ex and primary_ex.get("kind") == "table" and len(exs) == 1:
            fig = _render_slide_sliced_table(primary_ex, exs[0], table_slice)
        if not fig:
            img_exs = [e for e in exs[:2] if e in rel_ex]
            if img_exs:
                imgs = "".join(f'<img src="../{escape(rel_ex[e])}" alt="{escape(_caption(idx.get(e), e))}">' for e in img_exs)
                caps = " · ".join(_caption(idx.get(e), e) for e in img_exs)
                fig = f'<figure data-spatial="block"><div class="imgs">{imgs}</div><figcaption class="cite">{escape(caps)}</figcaption></figure>'
    body = (f'<ul class="screen">{lines}</ul>{fig}' if layout != "stack" else f'{fig}<ul class="screen">{lines}</ul>')
    short_title = outline.title if len(outline.title) <= 70 else outline.title[:67] + "…"
    style = f"--accent:{accent};--fs:{p['font_scale']};--ir:{p['img_ratio']};--imgh:{imgh}"
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{escape(s.title)}</title><style>{SLIDE_CSS}</style></head>"
        f'<body><div class="slide" data-canvas style="{style}">'
        f'<header><span class="eyebrow">{escape(s.role)} · {n:02d}</span><h1>{escape(s.title)}</h1></header>'
        f'<main class="{layout}">{body}</main>'
        f'<footer><span>{escape(short_title)}</span><span>{n} / {len(outline.slides)}</span></footer>'
        "</div></body></html>"
    )


def render_slides(outline: OutlineV3, paper: dict[str, Any], out: Path, *,
                  params: dict[int, dict[str, Any]] | None = None, only: set[int] | None = None) -> list[Path]:
    rel = copy_exhibits(outline, paper, out)
    # Load SlidePlan table slices if `content_plan.json` is present
    slices_by_slide: dict[int, Any] = {}
    cp_file = out / "content_plan.json"
    if cp_file.is_file():
        try:
            from zephylo.contracts.logic_v4 import ContentPlanBundle

            cp = ContentPlanBundle.model_validate(json.loads(cp_file.read_text(encoding="utf-8")))
            slices_by_slide = {sl.slide_number: sl.table_slice for sl in cp.slide_plan.slides if sl.table_slice}
        except Exception:
            slices_by_slide = {}

    d = out / "slides"
    d.mkdir(parents=True, exist_ok=True)
    params = params or {}
    paths = []
    for n in range(1, len(outline.slides) + 1):
        path = d / f"slide_{n:02d}.html"
        paths.append(path)
        if only is not None and n not in only:
            continue
        path.write_text(
            render_slide_html(outline, n, rel, paper, params.get(n), table_slice=slices_by_slide.get(n)),
            encoding="utf-8",
        )
    for stale in d.glob("slide_*.html"):
        if stale not in paths:
            stale.unlink()
    (d / "layout_params.json").write_text(json.dumps({str(k): v for k, v in params.items()}, indent=1), encoding="utf-8")
    return paths


def write_deck_outline(outline: OutlineV3, out: Path) -> Path:
    """deck_outline.json consumed by video_synth: speaker_notes = speech (already includes the transition)."""
    path = out / "narrative/deck_outline.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "title": outline.title,
        "pipeline": "v3",
        "slides": [{"slide_number": s.slide_number, "title": s.title, "takeaway": s.core_takeaway,
                    "speaker_notes": s.speech or s.core_takeaway, "screen": s.screen} for s in outline.slides],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def spatial_blockers(paths: list[Path], mode: str = "slide") -> dict[str, int]:
    from zephylo.spatial.engine import SpatialEngine

    eng = SpatialEngine()
    return {p.name: eng.check(p, mode).blockers for p in paths}


def file_hashes(paths: list[Path]) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in paths if p.is_file()}


# ---------------------------------------------------------------------------
# Poster / Web bundle (read `hero_kpis`)
# ---------------------------------------------------------------------------
def _parse_md_table(md: str) -> tuple[list[str], list[list[str]]]:
    lines = [ln.strip() for ln in (md or "").splitlines() if ln.strip().startswith("|")]
    raw_rows = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
            continue
        raw_rows.append(cells)
    if len(raw_rows) < 2:
        return [], []
    headers = list(raw_rows[0])
    while len(headers) > 2 and not headers[-1].strip():
        headers.pop()
    w = len(headers)
    clean_rows: list[list[str]] = []
    num_pair_re = re.compile(r"^([+-]?\d+(?:\.\d+)?(?:±\d+(?:\.\d+)?)?%?)\s+([+-]?\d+(?:\.\d+)?(?:±\d+(?:\.\d+)?)?%?)$")
    body_rows = [(r + [""] * w)[:w] for r in raw_rows[1:16]]
    i = 0
    while i < len(body_rows) and len(clean_rows) < 10:
        padded = body_rows[i]
        nxt = body_rows[i + 1] if i + 1 < len(body_rows) else None
        non_empty = [c for c in padded if c]
        if not padded[0] and len(non_empty) <= 1:
            i += 1
            continue
        m_cite = re.match(r"^(.+?(?:\[\d+\]\s*)+)\s*([A-Z][\w\-]*(?:\s*\[\d+\])*)$", padded[0])
        matched_pairs = sum(1 for c in padded[1:] if c and num_pair_re.match(c))
        if m_cite and matched_pairs >= 2:
            n1 = re.sub(r"\s*\[\d+\]", "", m_cite.group(1)).strip()
            n2 = re.sub(r"\s*\[\d+\]", "", m_cite.group(2)).strip()
            r1, r2 = [n1], [n2]
            nxt_is_ghost = bool(nxt and not nxt[0] and sum(1 for c in nxt if c) == 1)
            for col_idx, c in enumerate(padded[1:], start=1):
                pm = num_pair_re.match(c)
                if pm:
                    r1.append(pm.group(1))
                    r2.append(pm.group(2))
                elif nxt_is_ghost and nxt and nxt[col_idx]:
                    r1.append(c)
                    r2.append(nxt[col_idx])
                else:
                    r1.append(c)
                    r2.append(c)
            clean_rows.extend([r1, r2])
            i += 2 if nxt_is_ghost else 1
            continue
        padded[0] = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", padded[0]).strip()
        clean_rows.append(padded)
        i += 1
    # Strip redundant Docling multi-row header prefix shared across >=2 columns (e.g. "Text-Conditional Image Synthesis - ")
    if len(headers) >= 2:
        prefixes = [h.split(" - ", 1)[0].strip() for h in headers if " - " in h]
        if len(prefixes) >= 2 and len(set(prefixes)) == 1:
            shared = prefixes[0] + " - "
            headers = [h[len(shared):].strip() if h.startswith(shared) else h for h in headers]
    headers = [re.sub(r"^Nparams$", "Params", h, flags=re.I) for h in headers]
    return headers, clean_rows


def _extract_frontmatter_authors(paper: dict[str, Any], title: str) -> list[str]:
    """Best-effort extraction of author names from the opening block before Abstract."""
    secs = paper.get("sections") or []
    if not secs:
        return []
    first_txt = str(paper.get("byline") or secs[0].get("text") or "")[:900]
    lines = [ln.strip() for ln in first_txt.splitlines() if ln.strip()]
    authors: list[str] = []
    for ln in lines[:6]:
        if title and title[:20].lower() in ln.lower():
            continue
        if re.search(r"(?i)\b(abstract|introduction|university|institute|google|research|department|@|arxiv)\b", ln):
            continue
        if 6 <= len(ln) <= 140 and re.search(r"[A-Z][a-z]+\s+[A-Z][a-z]+", ln):
            cleaned = re.sub(r"[∗†‡§0-9*]+", "", ln)
            parts = [p.strip() for p in re.split(r",|\band\b", cleaned) if len(p.strip().split()) >= 2]
            for p in parts:
                if len(p) <= 36 and p not in authors:
                    authors.append(p)
    return authors[:8]


def _beat_role(role: str) -> str:
    return {"background": "intro", "conclusion": "limitations"}.get(role, role if role in
                                                                   ("intro", "method", "experiments", "ablation", "limitations") else "method")


def build_bundle(outline: OutlineV3, paper: dict[str, Any], out: Path):
    from zephylo.renderers.multimodal_core import (
        FigureAsset,
        KPIItem,
        MultimodalBundle,
        SectionBeat,
        TableAsset,
        truncate_sentence,
    )

    rel = copy_exhibits(outline, paper, out)
    idx = exhibit_index(paper)
    figs: dict[str, Any] = {}
    tabs: dict[str, Any] = {}
    beats = []
    cite_pages: list[int] = [1]
    for s in outline.slides:
        role = _beat_role(s.role)
        b_f, b_t = [], []
        for eid in s.exhibits:
            ex = idx.get(eid)
            if not ex or eid not in rel:
                continue
            pg = int(ex.get("page", 1) or 1)
            if pg not in cite_pages:
                cite_pages.append(pg)
            cap = ex.get("caption") or eid
            short_cap = truncate_sentence(cap, 128)
            if ex["kind"] == "table":
                headers, rows = _parse_md_table(ex.get("markdown", ""))
                if headers and rows:
                    tabs[eid] = TableAsset(id=eid, caption=cap, short_caption=short_cap, headers=headers, rows=rows,
                                           source_id=f"p. {pg}",
                                           role="ablation" if s.role == "ablation" else "experiments", match_score=0.9)
                    b_t.append(tabs[eid])
                    continue
            # Read actual cropped PNG dimensions if available so aspect_ratio reflects trimmed artwork
            fig_path = (out / rel[eid]).resolve()
            try:
                from PIL import Image

                with Image.open(fig_path) as im_chk:
                    w, h = im_chk.size
            except Exception:
                w, h = int(ex.get("width", 800) or 800), int(ex.get("height", 500) or 500)
            asp = round(w / max(1, h), 2)
            figs[eid] = FigureAsset(id=eid, rel_path=rel[eid], abs_path=fig_path, caption=cap,
                                    short_caption=short_cap, width=w, height=h, aspect_ratio=asp,
                                    orientation="wide" if asp >= 1.25 else "tall" if asp <= 0.85 else "square",
                                    source_id=f"p. {pg}",
                                    role=role, match_score=0.9)
            b_f.append(figs[eid])
        # Poster & Web need complete academic sentences (`s.bullets`), whereas Slides use `s.screen`
        rich_bullets = list(s.bullets or s.screen)[:3]
        beats.append(SectionBeat(beat_id=f"beat_{s.slide_number}", index=s.slide_number, role=role,
                                 eyebrow=f"Slide {s.slide_number}", title=s.title, takeaway=s.core_takeaway,
                                 bullets=rich_bullets, speaker_notes=s.speech,
                                 figures=b_f, tables=b_t, source_ids=[f"slide_{s.slide_number}"]))
    kpis = [KPIItem(value=k.value, label=k.label, context=k.context, source_id="") for k in outline.hero_kpis]
    intro = next((b for b in beats if b.role == "intro"), beats[0])
    method = next((b for b in beats if b.role == "method"), intro)
    concl = outline.slides[-1]
    limitations = (outline.boundaries or [s.limitations_or_notes for s in outline.slides if s.limitations_or_notes])[:4]
    takeaways = (concl.bullets or [concl.core_takeaway])[:3]
    authors = _extract_frontmatter_authors(paper, outline.title)
    key = re.sub(r"[^a-z0-9]+", "", outline.title.lower())[:16] or "paper"
    return MultimodalBundle(
        has_v22=True, source_dir=out, title=outline.title, authors=authors, affiliations=[], venue="",
        domain_tag="Zephylo v3", code_url="", one_line_gist=intro.takeaway, core_thesis=intro.takeaway,
        problem_statement=intro.takeaway, method_summary=method.takeaway, kpis=kpis,
        contributions=[b.takeaway for b in beats[1:4] or beats[:3]], limitations=limitations, takeaways=takeaways,
        beats=beats, figures=list(figs.values()), tables=list(tabs.values()), slide_html_paths=[],
        bibtex=f"@article{{{key},\n  title={{{outline.title}}}\n}}",
        source_ids=[f"page_{p}" for p in sorted(cite_pages)[:8]],
    )


def _program(mode: str, accent: str = "#4338ca", paper_bg: str = "#f7f5ef"):
    from zephylo.contracts.design import DensityBudget, DesignProgram, Palette
    from zephylo.contracts.narrative import Mode

    if mode == "poster":
        return DesignProgram(mode=Mode.POSTER, palette=Palette(paper=paper_bg, ink="#0f172a", accent=accent,
                                                               muted="#475569", rule="#cbd5e1"),
                             density=DensityBudget(max_words=900, max_blocks=12, min_font_px=15), width=2000, height=1415)
    return DesignProgram(mode=Mode.WEB, palette=Palette(paper="#f8fafc", ink="#0f172a", accent="#2563eb",
                                                        muted="#475569", rule="#cbd5e1"),
                         density=DensityBudget(max_words=2400, max_blocks=24, min_font_px=15), width=1280)


def _copy_single_exhibit(eid: str, idx: dict[str, dict[str, Any]], paper: dict[str, Any], out: Path) -> str:
    ex = idx.get(eid)
    if not ex:
        return ""
    dst = out / "figures"
    dst.mkdir(parents=True, exist_ok=True)
    target = dst / f"{eid}.png"
    _autocrop_white_border(Path(paper["out_dir"]) / ex["path"], target)
    return f"figures/{eid}.png"


def build_bundle_from_poster_plan(poster_plan: Any, title: str, paper: dict[str, Any], out: Path):
    """Build Poster MultimodalBundle directly from Layer-2 `PosterPlan` (NO slide flattening!)."""
    from zephylo.contracts.logic_v4 import slice_parsed_table
    from zephylo.renderers.multimodal_core import (
        FigureAsset,
        KPIItem,
        MultimodalBundle,
        SectionBeat,
        TableAsset,
        truncate_sentence,
    )

    idx = exhibit_index(paper)
    figs: dict[str, FigureAsset] = {}
    tabs: dict[str, TableAsset] = {}
    cite_pages: list[int] = [1]

    def ensure_fig(fid: str, role_tag: str) -> FigureAsset | None:
        if not fid or fid not in idx or idx[fid]["kind"] != "figure":
            return None
        rel_p = _copy_single_exhibit(fid, idx, paper, out)
        ex = idx[fid]
        pg = int(ex.get("page", 1) or 1)
        if pg not in cite_pages:
            cite_pages.append(pg)
        fig_path = (out / rel_p).resolve()
        try:
            from PIL import Image

            with Image.open(fig_path) as im_chk:
                w, h = im_chk.size
        except Exception:
            w, h = int(ex.get("width", 800) or 800), int(ex.get("height", 500) or 500)
        asp = round(w / max(1, h), 2)
        cap = ex.get("caption") or fid
        f_obj = FigureAsset(
            id=fid,
            rel_path=rel_p,
            abs_path=fig_path,
            caption=cap,
            short_caption=truncate_sentence(cap, 128),
            width=w,
            height=h,
            aspect_ratio=asp,
            orientation="wide" if asp >= 1.25 else "tall" if asp <= 0.85 else "square",
            source_id=f"p. {pg}",
            role=role_tag,
            match_score=0.98,
        )
        figs[fid] = f_obj
        return f_obj

    def ensure_sliced_table(ts: Any, role_tag: str) -> TableAsset | None:
        if not ts or ts.table_id not in idx:
            return None
        tid = ts.table_id
        ex = idx[tid]
        pg = int(ex.get("page", 1) or 1)
        if pg not in cite_pages:
            cite_pages.append(pg)
        headers, rows = _parse_md_table(ex.get("markdown", ""))
        if not headers or not rows:
            return None
        s_headers, s_rows = slice_parsed_table(headers, rows, ts, max_rows=5, max_cols=6)
        cap = ex.get("caption") or tid
        short_cap = truncate_sentence(cap, 92)
        if ts.condition_note:
            short_cap = f"{short_cap} · {truncate_sentence(ts.condition_note, 54)}"
        t_obj = TableAsset(
            id=tid,
            caption=cap,
            short_caption=short_cap,
            headers=s_headers,
            rows=s_rows,
            source_id=f"p. {pg}",
            role=role_tag,
            match_score=0.98,
        )
        tabs[tid] = t_obj
        return t_obj

    beats: list[SectionBeat] = []
    # Hero visual beat -> role="method"
    hv = poster_plan.hero_visual
    hv_figs = [f for f in (ensure_fig(hv.figure_id, "method"), ensure_fig(hv.secondary_figure_id, "experiments")) if f]
    beats.append(
        SectionBeat(
            beat_id="poster_hero",
            index=1,
            role="method",
            eyebrow="Hero Architecture",
            title=hv.title,
            takeaway=hv.mechanism_points[0] if hv.mechanism_points else poster_plan.headline_thesis,
            bullets=list(hv.mechanism_points),
            speaker_notes="",
            figures=hv_figs,
            tables=[],
            source_ids=list(hv.claim_ids),
        )
    )

    role_map = {"motivation": "intro", "formulation": "intro", "benchmark": "experiments", "ablation": "ablation"}
    for b_idx, blk in enumerate(poster_plan.evidence_blocks, start=2):
        r_tag = role_map.get(blk.role, "experiments")
        bf = ensure_fig(blk.figure_id, r_tag)
        bt = ensure_sliced_table(blk.table_slice, r_tag)
        pts = list(blk.points)
        if blk.condition_badge and not bt:
            pts.insert(0, f"**Setup:** {blk.condition_badge}")
        if blk.scope_note:
            pts.append(f"**Scope:** {blk.scope_note}")
        beats.append(
            SectionBeat(
                beat_id=blk.block_id,
                index=b_idx,
                role=r_tag,
                eyebrow=blk.role.title(),
                title=blk.title,
                takeaway=pts[0] if pts else blk.title,
                bullets=pts[:3],
                speaker_notes="",
                figures=[bf] if bf else [],
                tables=[bt] if bt else [],
                source_ids=list(blk.claim_ids),
            )
        )

    # Ensure at least 5 distinct main-body figures are available when the paper has >=5 figures,
    # so the left Formulation column can pair a second visual strip and eliminate vertical whitespace voids.
    if len(figs) < 5:
        for fid_cand, ex_cand in idx.items():
            if ex_cand.get("kind") != "figure" or fid_cand in figs:
                continue
            ensure_fig(fid_cand, "intro")
            if len(figs) >= 5:
                break

    # Ensure at least 2 distinct main-body tables are available when the paper has >=2 tables,
    # so the right-hand Ablations/Scaling column is richly populated instead of leaving whitespace voids.
    if len(tabs) < 2:
        for tid_cand, ex_cand in idx.items():
            if ex_cand.get("kind") != "table" or tid_cand in tabs:
                continue
            headers_c, rows_c = _parse_md_table(ex_cand.get("markdown", ""))
            if not headers_c or len(rows_c) < 2:
                continue
            pg_c = int(ex_cand.get("page", 1) or 1)
            if pg_c not in cite_pages:
                cite_pages.append(pg_c)
            cap_c = ex_cand.get("caption") or tid_cand
            tabs[tid_cand] = TableAsset(
                id=tid_cand,
                caption=cap_c,
                short_caption=truncate_sentence(cap_c, 110),
                headers=headers_c[:5],
                rows=[r[:5] for r in rows_c[:4]],
                source_id=f"p. {pg_c}",
                role="ablation",
                match_score=0.85,
            )
            if len(tabs) >= 2:
                break

    kpis = [KPIItem(value=k.value, label=k.label, context=k.context, source_id="") for k in poster_plan.hero_kpis]
    authors = _extract_frontmatter_authors(paper, title)
    mot = next((b for b in poster_plan.evidence_blocks if b.role == "motivation"), poster_plan.evidence_blocks[0])
    key = re.sub(r"[^a-z0-9]+", "", title.lower())[:16] or "paper"
    return MultimodalBundle(
        has_v22=True,
        source_dir=out,
        title=title,
        authors=authors,
        affiliations=[],
        venue="",
        domain_tag="Zephylo v3",
        code_url="",
        one_line_gist=poster_plan.headline_thesis,
        core_thesis=poster_plan.headline_thesis,
        problem_statement=mot.points[0] if mot.points else poster_plan.headline_thesis,
        method_summary=hv.mechanism_points[0] if hv.mechanism_points else poster_plan.headline_thesis,
        kpis=kpis,
        contributions=[b.title for b in poster_plan.evidence_blocks[:3]],
        limitations=list(poster_plan.scope_boundaries),
        takeaways=list(poster_plan.takeaways),
        beats=beats,
        figures=list(figs.values()),
        tables=list(tabs.values()),
        slide_html_paths=[],
        bibtex=f"@article{{{key},\n  title={{{title}}}\n}}",
        source_ids=[f"page_{p}" for p in sorted(cite_pages)[:8]],
    )


def render_poster(
    outline: OutlineV3,
    paper: dict[str, Any],
    out: Path,
    *,
    exemplar_id: str | None = None,
    poster_plan: Any = None,
) -> dict[str, Any]:
    from zephylo.exemplars.hub import match_poster_exemplar
    from zephylo.renderers.poster_html import render_and_repair_poster

    if poster_plan is None and (out / "content_plan.json").is_file():
        try:
            from zephylo.contracts.logic_v4 import ContentPlanBundle

            poster_plan = ContentPlanBundle.model_validate(
                json.loads((out / "content_plan.json").read_text(encoding="utf-8"))
            ).poster_plan
        except Exception:
            poster_plan = None

    style_spec = match_poster_exemplar(outline, paper, exemplar_id=exemplar_id)
    bundle = (
        build_bundle_from_poster_plan(poster_plan, outline.title, paper, out)
        if poster_plan is not None
        else build_bundle(outline, paper, out)
    )
    bundle.domain_tag = (f"{style_spec.conference} {style_spec.year} Edition"
                         if style_spec.year else style_spec.title)
    poster_dir = out / "poster"
    poster_dir.mkdir(parents=True, exist_ok=True)
    (poster_dir / "exemplar_match.json").write_text(
        json.dumps(style_spec.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    prog = _program("poster", accent=style_spec.accent, paper_bg=style_spec.canvas_bg)
    trace = render_and_repair_poster(bundle, prog, poster_dir, export_assets=True, style_spec=style_spec)
    return {
        "path": str(poster_dir / "poster.html"),
        "png": str(poster_dir / "poster_4k.png"),
        "blockers": int(trace["final_metrics"].get("spatial_blockers", 0)),
        "kpis": [k.value for k in bundle.kpis],
        "exemplar": style_spec.to_dict(),
        "used_poster_plan": poster_plan is not None,
    }


def render_progressive_web(web_plan: Any, title: str, paper: dict[str, Any], out: Path) -> str:
    """Render Distill/Project-Page progressive-disclosure HTML directly from `WebPlan`."""
    from zephylo.contracts.logic_v4 import slice_parsed_table

    idx = exhibit_index(paper)
    authors = ", ".join(_extract_frontmatter_authors(paper, title))

    def fig_tag(fid: str, hero: bool = False) -> str:
        if not fid or fid not in idx or idx[fid]["kind"] != "figure":
            return ""
        rel_p = _copy_single_exhibit(fid, idx, paper, out)
        cap = idx[fid].get("caption") or fid
        pg = idx[fid].get("page", 1)
        cls = "pw-fig hero" if hero else "pw-fig"
        return (
            f'<figure class="{cls}"><img src="../{escape(rel_p)}" alt="{escape(cap[:120])}" loading="lazy">'
            f"<figcaption>{escape(cap[:240])} <span>(p. {pg})</span></figcaption></figure>"
        )

    def table_html(tid: str, slice_spec: Any = None, full: bool = False) -> str:
        if not tid or tid not in idx:
            return ""
        ex = idx[tid]
        headers, rows = _parse_md_table(ex.get("markdown", ""))
        if not headers or not rows:
            return ""
        if not full and slice_spec is not None:
            s_h, s_r = slice_parsed_table(headers, rows, slice_spec, max_rows=5, max_cols=6)
            badge = f'<div class="pw-cond">实验条件：{escape(slice_spec.condition_note)}</div>' if slice_spec.condition_note else ""
        else:
            s_h, s_r = headers[:8], [r[:8] for r in rows[:12]]
            badge = f'<div class="pw-cond">完整原表 · {escape(tid.upper())} (p. {ex.get("page", 1)})</div>'
        ths = "".join(f"<th>{escape(h)}</th>" for h in s_h)
        trs = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in s_r)
        return (
            f'<div class="pw-tbl-wrap">{badge}<p class="pw-tbl-cap">{escape((ex.get("caption") or tid)[:200])}</p>'
            f'<div style="overflow-x:auto"><table class="pw-tbl"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table></div></div>'
        )

    nav_links = "".join(
        f'<a href="#{escape(sec.section_id)}">{escape(sec.nav_label)}</a>' for sec in web_plan.sections
    )
    kpi_cards = "".join(
        f'<div class="pw-kpi"><strong>{escape(k.value)}</strong><span>{escape(k.label)}</span><small>{escape(k.context)}</small></div>'
        for k in web_plan.hero_kpis
    )

    sec_blocks: list[str] = []
    for sec in web_plan.sections:
        pts = "".join(f"<li>{escape(p)}</li>" for p in sec.key_points)
        figs_html = "".join(fig_tag(fid) for fid in sec.figure_ids)
        slice_tbl = table_html(sec.highlight_table_slice.table_id, sec.highlight_table_slice, full=False) if sec.highlight_table_slice else ""
        full_tbls = "".join(table_html(tid, full=True) for tid in sec.full_table_ids)
        deep_notes = "".join(f"<li>{escape(n)}</li>" for n in sec.deep_dive_notes)
        pg_str = " · ".join(f"p. {p}" for p in sec.source_pages)
        drawer = ""
        if full_tbls or deep_notes:
            drawer = (
                '<details class="deep-drawer">'
                f'<summary>🔎 展开深读细节与完整原始数据表（{escape(pg_str or "原文溯源")}）</summary>'
                '<div class="drawer-body">'
                + (f'<ul class="deep-list">{deep_notes}</ul>' if deep_notes else "")
                + full_tbls
                + "</div></details>"
            )
        sec_blocks.append(
            f'<section class="pw-sec" id="{escape(sec.section_id)}">'
            f'<div class="pw-sec-head"><span class="pw-chip">{escape(sec.nav_label)}</span><h2>{escape(sec.title)}</h2></div>'
            f'<p class="pw-lead">{escape(sec.summary_lead)}</p>'
            + (f'<ul class="pw-points">{pts}</ul>' if pts else "")
            + figs_html
            + slice_tbl
            + drawer
            + "</section>"
        )

    css = """
    *{box-sizing:border-box}body{margin:0;font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#0f172a;background:#f8fafc}
    .pw-nav{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.92);backdrop-filter:blur(10px);border-bottom:1px solid #e2e8f0;padding:10px 24px;display:flex;flex-wrap:wrap;align-items:center;gap:14px}
    .pw-nav a{color:#334155;text-decoration:none;font-size:14px;font-weight:600;padding:4px 10px;border-radius:999px}
    .pw-nav a:hover{background:#eff6ff;color:#1d4ed8}
    .pw-toggle{margin-left:auto;background:#0f766e;color:#fff;border:0;border-radius:999px;padding:6px 14px;font-size:13px;font-weight:600;cursor:pointer}
    .pw-wrap{max-width:980px;margin:0 auto;padding:36px 24px 72px}
    .pw-hero{background:#fff;border:1px solid #e2e8f0;border-radius:20px;padding:32px;box-shadow:0 10px 30px rgba(15,23,42,.04);margin-bottom:28px}
    .pw-hero h1{font-size:34px;line-height:1.18;margin:8px 0 12px;letter-spacing:-.02em}
    .pw-authors{color:#475569;font-weight:600;margin:0 0 14px;font-size:15px}
    .pw-tldr{background:#f0fdfa;border-left:4px solid #0f766e;padding:14px 18px;border-radius:8px;font-size:17px;color:#134e4a;margin:0 0 20px}
    .pw-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-bottom:22px}
    .pw-kpi{background:#f8fafc;border:1px solid #cbd5e1;border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:3px}
    .pw-kpi strong{font-size:26px;color:#0f766e}.pw-kpi span{font-size:13.5px;font-weight:700}.pw-kpi small{font-size:12.5px;color:#64748b}
    .pw-sec{background:#fff;border:1px solid #e2e8f0;border-radius:18px;padding:26px 30px;margin-bottom:22px}
    .pw-sec-head{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin-bottom:10px}
    .pw-chip{background:#e0f2fe;color:#0369a1;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px}
    .pw-sec h2{font-size:23px;margin:0;letter-spacing:-.015em}
    .pw-lead{font-size:17px;color:#1e293b;font-weight:500;margin:8px 0 14px}
    .pw-points{padding-left:20px;color:#334155;margin:0 0 16px}.pw-points li{margin-bottom:6px}
    .pw-fig{margin:16px 0;background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:14px;text-align:center}
    .pw-fig img{max-width:100%;max-height:460px;object-fit:contain;border-radius:6px;background:#fff}
    .pw-fig figcaption{font-size:13.5px;color:#64748b;margin-top:8px}
    .pw-tbl-wrap{margin:16px 0;border:1px solid #cbd5e1;border-radius:12px;padding:14px 16px;background:#fff}
    .pw-cond{display:inline-block;background:#eef2ff;color:#3730a3;font-size:12.5px;font-weight:700;padding:3px 10px;border-radius:999px;margin-bottom:6px}
    .pw-tbl-cap{font-size:14px;font-weight:700;margin:4px 0 10px;color:#0f172a}
    .pw-tbl{width:100%;border-collapse:collapse;font-size:14.5px}
    .pw-tbl th{border-top:2px solid #0f172a;border-bottom:1.5px solid #0f172a;padding:7px 10px;text-align:left}
    .pw-tbl td{padding:7px 10px;border-bottom:1px solid #e2e8f0}
    .pw-tbl tbody tr:last-child td{border-bottom:2px solid #0f172a;font-weight:700;background:#f0fdfa}
    .deep-drawer{margin-top:16px;border:1px solid #cbd5e1;border-radius:12px;background:#f8fafc;padding:10px 16px}
    .deep-drawer summary{cursor:pointer;font-weight:700;color:#0f766e;font-size:14.5px}
    .drawer-body{margin-top:12px;padding-top:12px;border-top:1px solid #e2e8f0}
    @media(max-width:720px){.pw-wrap{padding:18px 14px}.pw-hero,.pw-sec{padding:18px}.pw-hero h1{font-size:25px}}
    """
    js = """<script>
    document.getElementById('pw-expand-all').onclick = function() {
      const open = this.dataset.open !== '1';
      this.dataset.open = open ? '1' : '0';
      this.textContent = open ? '收起深读细节（速览模式）' : '展开全部深读细节（审稿人模式）';
      document.querySelectorAll('.deep-drawer').forEach(d => d.open = open);
    };
    </script>"""
    return (
        f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{css}</style></head><body>"
        f'<nav class="pw-nav"><strong>Zephylo Web</strong>{nav_links}<button class="pw-toggle" id="pw-expand-all">展开全部深读细节（审稿人模式）</button></nav>'
        f'<main class="pw-wrap"><header class="pw-hero"><span class="pw-chip">Interactive Research Page · Progressive Disclosure</span>'
        f"<h1>{escape(title)}</h1>"
        + (f'<p class="pw-authors">{escape(authors)}</p>' if authors else "")
        + f'<div class="pw-tldr"><strong>TL;DR · 10 秒速览：</strong>{escape(web_plan.tldr)}</div>'
        + (f'<div class="pw-kpis">{kpi_cards}</div>' if kpi_cards else "")
        + fig_tag(web_plan.hero_figure_id, hero=True)
        + "</header>"
        + "".join(sec_blocks)
        + f"</main>{js}</body></html>"
    )


def render_web(outline: OutlineV3, paper: dict[str, Any], out: Path, *, web_plan: Any = None) -> dict[str, Any]:
    if web_plan is None and (out / "content_plan.json").is_file():
        try:
            from zephylo.contracts.logic_v4 import ContentPlanBundle

            web_plan = ContentPlanBundle.model_validate(
                json.loads((out / "content_plan.json").read_text(encoding="utf-8"))
            ).web_plan
        except Exception:
            web_plan = None

    d = out / "web"
    d.mkdir(parents=True, exist_ok=True)
    if web_plan is not None:
        html = render_progressive_web(web_plan, outline.title, paper, out)
        (d / "index.html").write_text(html, encoding="utf-8")
        return {"path": str(d / "index.html"), "kpis": [k.value for k in web_plan.hero_kpis], "used_web_plan": True}

    from zephylo.renderers.web_html import render_v22_web

    bundle = build_bundle(outline, paper, out)
    html = render_v22_web(bundle, _program("web"), html_dir=d)
    (d / "index.html").write_text(html, encoding="utf-8")
    return {"path": str(d / "index.html"), "kpis": [k.value for k in bundle.kpis], "used_web_plan": False}


def render_video(out: Path, *, deterministic_tts: bool = False) -> dict[str, Any]:
    from zephylo.renderers.video_synth import synthesize

    d = out / "video"
    d.mkdir(parents=True, exist_ok=True)
    path = synthesize(None, d / "presentation.mp4", run_dir=out, deterministic_tts=deterministic_tts)
    metrics = json.loads((d / "video_metrics.json").read_text()) if (d / "video_metrics.json").is_file() else {}
    return {"path": str(path), "duration_s": metrics.get("total_mp4_duration_seconds"),
            "avg_wpm": metrics.get("average_wpm")}
