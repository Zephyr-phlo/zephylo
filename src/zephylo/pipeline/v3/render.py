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
footer{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:#475569;border-top:1px solid #e2e8f0}
"""


def render_slide_html(outline: OutlineV3, n: int, rel_ex: dict[str, str], paper: dict[str, Any],
                      params: dict[str, Any] | None = None, accent: str = "#4338ca") -> str:
    s = outline.slides[n - 1]
    p = {**DEFAULT_PARAMS, **(params or {})}
    idx = exhibit_index(paper)
    exs = [e for e in s.exhibits if e in rel_ex]
    layout = p["layout"] if exs else "text"
    imgh = 470 if layout == "split" else 300
    lines = "".join(f"<li>{escape(x)}</li>" for x in s.screen) or f"<li>{escape(s.core_takeaway)}</li>"
    fig = ""
    if exs:
        imgs = "".join(f'<img src="../{escape(rel_ex[e])}" alt="{escape(_caption(idx.get(e), e))}">' for e in exs[:2])
        caps = " · ".join(_caption(idx.get(e), e) for e in exs[:2])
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
    d = out / "slides"
    d.mkdir(parents=True, exist_ok=True)
    params = params or {}
    paths = []
    for n in range(1, len(outline.slides) + 1):
        path = d / f"slide_{n:02d}.html"
        paths.append(path)
        if only is not None and n not in only:
            continue
        path.write_text(render_slide_html(outline, n, rel, paper, params.get(n)), encoding="utf-8")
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
    return headers, clean_rows


def _extract_frontmatter_authors(paper: dict[str, Any], title: str) -> list[str]:
    """Best-effort extraction of author names from the opening block before Abstract."""
    secs = paper.get("sections") or []
    if not secs:
        return []
    first_txt = str(secs[0].get("text") or "")[:900]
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


def render_poster(
    outline: OutlineV3,
    paper: dict[str, Any],
    out: Path,
    *,
    exemplar_id: str | None = None,
) -> dict[str, Any]:
    from zephylo.exemplars.hub import match_poster_exemplar
    from zephylo.renderers.poster_html import render_and_repair_poster

    style_spec = match_poster_exemplar(outline, paper, exemplar_id=exemplar_id)
    bundle = build_bundle(outline, paper, out)
    bundle.domain_tag = f"{style_spec.conference} {style_spec.year} Edition"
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
    }


def render_web(outline: OutlineV3, paper: dict[str, Any], out: Path) -> dict[str, Any]:
    from zephylo.renderers.web_html import render_v22_web

    bundle = build_bundle(outline, paper, out)
    d = out / "web"
    d.mkdir(parents=True, exist_ok=True)
    html = render_v22_web(bundle, _program("web"), html_dir=d)
    (d / "index.html").write_text(html, encoding="utf-8")
    return {"path": str(d / "index.html"), "kpis": [k.value for k in bundle.kpis]}


def render_video(out: Path, *, deterministic_tts: bool = False) -> dict[str, Any]:
    from zephylo.renderers.video_synth import synthesize

    d = out / "video"
    d.mkdir(parents=True, exist_ok=True)
    path = synthesize(None, d / "presentation.mp4", run_dir=out, deterministic_tts=deterministic_tts)
    metrics = json.loads((d / "video_metrics.json").read_text()) if (d / "video_metrics.json").is_file() else {}
    return {"path": str(path), "duration_s": metrics.get("total_mp4_duration_seconds"),
            "avg_wpm": metrics.get("average_wpm")}
