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


def copy_exhibits(outline: OutlineV3, paper: dict[str, Any], out: Path) -> dict[str, str]:
    """Copy used exhibit PNGs into ``out/figures`` and return id -> relative path (from out)."""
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
            if not target.is_file():
                shutil.copy2(src_root / ex["path"], target)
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
    rows = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
            continue
        rows.append(cells)
    if len(rows) < 2:
        return [], []
    w = len(rows[0])
    return rows[0], [(r + [""] * w)[:w] for r in rows[1:12]]


def _beat_role(role: str) -> str:
    return {"background": "intro", "conclusion": "limitations"}.get(role, role if role in
                                                                   ("intro", "method", "experiments", "ablation", "limitations") else "method")


def build_bundle(outline: OutlineV3, paper: dict[str, Any], out: Path):
    from zephylo.renderers.multimodal_core import FigureAsset, KPIItem, MultimodalBundle, SectionBeat, TableAsset

    rel = copy_exhibits(outline, paper, out)
    idx = exhibit_index(paper)
    figs: dict[str, Any] = {}
    tabs: dict[str, Any] = {}
    beats = []
    for s in outline.slides:
        role = _beat_role(s.role)
        b_f, b_t = [], []
        for eid in s.exhibits:
            ex = idx.get(eid)
            if not ex or eid not in rel:
                continue
            cap = ex.get("caption") or eid
            if ex["kind"] == "table":
                headers, rows = _parse_md_table(ex.get("markdown", ""))
                if headers:
                    tabs[eid] = TableAsset(id=eid, caption=cap, short_caption=cap[:110], headers=headers, rows=rows,
                                           source_id=f"p. {ex.get('page', 1)}",
                                           role="ablation" if s.role == "ablation" else "experiments", match_score=0.9)
                    b_t.append(tabs[eid])
                    continue
            w, h = int(ex.get("width", 800) or 800), int(ex.get("height", 500) or 500)
            asp = float(ex.get("aspect") or round(w / max(1, h), 2))
            figs[eid] = FigureAsset(id=eid, rel_path=rel[eid], abs_path=(out / rel[eid]).resolve(), caption=cap,
                                    short_caption=cap[:110], width=w, height=h, aspect_ratio=asp,
                                    orientation="wide" if asp >= 1.25 else "tall" if asp <= 0.85 else "square",
                                    source_id=f"p. {ex.get('page', 1)}",
                                    role="method" if role in ("intro", "method") else role, match_score=0.9)
            b_f.append(figs[eid])
        beats.append(SectionBeat(beat_id=f"beat_{s.slide_number}", index=s.slide_number, role=role,
                                 eyebrow=f"Slide {s.slide_number}", title=s.title, takeaway=s.core_takeaway,
                                 bullets=list(s.screen or s.bullets)[:3], speaker_notes=s.speech,
                                 figures=b_f, tables=b_t, source_ids=[f"slide_{s.slide_number}"]))
    kpis = [KPIItem(value=k.value, label=k.label, context=k.context, source_id="hero_kpis") for k in outline.hero_kpis]
    intro = next((b for b in beats if b.role == "intro"), beats[0])
    method = next((b for b in beats if b.role == "method"), intro)
    concl = outline.slides[-1]
    limitations = (outline.boundaries or [s.limitations_or_notes for s in outline.slides if s.limitations_or_notes])[:4]
    takeaways = (concl.bullets or [concl.core_takeaway])[:3]
    key = re.sub(r"[^a-z0-9]+", "", outline.title.lower())[:16] or "paper"
    return MultimodalBundle(
        has_v22=True, source_dir=out, title=outline.title, authors=[], affiliations=[], venue="",
        domain_tag="Zephylo v3", code_url="", one_line_gist=intro.takeaway, core_thesis=intro.takeaway,
        problem_statement=intro.takeaway, method_summary=method.takeaway, kpis=kpis,
        contributions=[b.takeaway for b in beats[:3]], limitations=limitations, takeaways=takeaways,
        beats=beats, figures=list(figs.values()), tables=list(tabs.values()), slide_html_paths=[],
        bibtex=f"@article{{{key},\n  title={{{outline.title}}}\n}}", source_ids=[],
    )


def _program(mode: str):
    from zephylo.contracts.design import DensityBudget, DesignProgram, Palette
    from zephylo.contracts.narrative import Mode

    if mode == "poster":
        return DesignProgram(mode=Mode.POSTER, palette=Palette(paper="#f7f5ef", ink="#0f172a", accent="#4338ca",
                                                               muted="#475569", rule="#cbd5e1"),
                             density=DensityBudget(max_words=900, max_blocks=12, min_font_px=15), width=2000, height=1415)
    return DesignProgram(mode=Mode.WEB, palette=Palette(paper="#f8fafc", ink="#0f172a", accent="#2563eb",
                                                        muted="#475569", rule="#cbd5e1"),
                         density=DensityBudget(max_words=2400, max_blocks=24, min_font_px=15), width=1280)


def render_poster(outline: OutlineV3, paper: dict[str, Any], out: Path) -> dict[str, Any]:
    from zephylo.renderers.poster_html import render_and_repair_poster

    bundle = build_bundle(outline, paper, out)
    trace = render_and_repair_poster(bundle, _program("poster"), out / "poster", export_assets=True)
    return {"path": str(out / "poster/poster.html"), "png": str(out / "poster/poster_4k.png"),
            "blockers": int(trace["final_metrics"].get("spatial_blockers", 0)),
            "kpis": [k.value for k in bundle.kpis]}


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
