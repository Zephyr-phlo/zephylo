"""Zero-copy read-only bridge to the curated paper2x Poster / PPTX / Web / Video corpora.

Connects Zephylo v3 to:
- 40 top-venue posters (103 functional section crops) in `poster_corpus`
- 30 top-venue slide decks (90 section crops) in `pptx_corpus`
- 16 interactive research pages (58 section crops) in `web_corpus`
- 12 research demo videos (49 section crops) in `video_corpus`
- Pre-distilled WCAG-checked `DesignGenome` & `SectionSchema` tokens in `rsi/`
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
PAPER2X_DATA = ROOT.parent / "paper2x" / "data"


def _luminance(hex_color: str) -> float:
    c = hex_color.lstrip("#")
    vals = [int(c[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = sorted((_luminance(c1), _luminance(c2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def ensure_contrast(fg: str, bg: str, min_ratio: float = 4.8) -> str:
    """Darken or lighten `fg` until WCAG contrast against `bg` >= `min_ratio`."""
    if contrast_ratio(fg, bg) >= min_ratio:
        return fg
    c = fg.lstrip("#")
    rgb = [int(c[i : i + 2], 16) for i in (0, 2, 4)]
    target = 0 if _luminance(bg) > 0.45 else 255
    for step in range(1, 13):
        cand = "#" + "".join(f"{round(v + (target - v) * step / 12):02X}" for v in rgb)
        if contrast_ratio(cand, bg) >= min_ratio:
            return cand
    return "#0F172A" if target == 0 else "#FFFFFF"


@dataclass
class PosterStyleSpec:
    """Executable visual & structural genome derived from a top-venue poster exemplar."""

    exemplar_id: str
    title: str
    conference: str
    year: int
    layout_mode: str  # "cvpr_visual_stage" | "neurips_editorial" | "icml_bento" | "results_focus"
    header_style: str  # "solid_ribbon" | "immersive_band" | "accent_rule"
    canvas_bg: str
    surface_bg: str
    surface_alt_bg: str
    banner_bg: str
    banner_ink: str
    accent: str
    accent_soft: str
    body_ink: str
    border_tint: str
    col_weights: str
    hero_fig_max_h: int = 390
    side_fig_max_h: int = 290
    qual_fig_max_h: int = 265
    thumb_url: str = ""
    full_url: str = ""
    reference_crops: dict[str, str] = field(default_factory=dict)
    match_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Original layout, independent of the optional conference corpus.
RESULTS_FOCUS = PosterStyleSpec(
    exemplar_id="results_focus", title="宽中栏 · 研究结果", conference="内置", year=0,
    layout_mode="results_focus", header_style="academic",
    canvas_bg="#FFFFFF", surface_bg="#FFFFFF", surface_alt_bg="#E2F3F0",
    banner_bg="#D7E7F6", banner_ink="#0A3053", accent="#1B5078", accent_soft="#EFF5FC",
    body_ink="#142F49", border_tint="#7393AF", col_weights="1fr 1.875fr 1fr",
    match_reason="中栏集中展示结果表与对比图，两侧展示研究方法和讨论。",
)

def configured_poster_template() -> PosterStyleSpec | None:
    """Opt in from the CLI, including the offline benchmark runner."""
    return RESULTS_FOCUS if os.getenv("ZEPHYLO_POSTER_TEMPLATE") == RESULTS_FOCUS.exemplar_id else None


# Built-in fallback top-venue presets (also anchor our conference families)
BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "cvpr_2025_33828": {
        "title": "EventFly: Event Camera Perception from Ground to the Sky",
        "conference": "CVPR",
        "year": 2025,
        "layout_mode": "cvpr_visual_stage",
        "header_style": "solid_ribbon",
        "canvas_bg": "#FFFFFF",
        "surface_bg": "#FFFFFF",
        "surface_alt_bg": "#EEF7F5",
        "banner_bg": "#0F6E5E",
        "banner_ink": "#FFFFFF",
        "accent": "#0F6E5E",
        "accent_soft": "#E6F4F1",
        "body_ink": "#0F172A",
        "border_tint": "#CBE4DF",
        "col_weights": "0.94fr 1.34fr 1.04fr",
        "hero_fig_max_h": 470,
        "side_fig_max_h": 420,
        "qual_fig_max_h": 315,
    },
    "cvpr_2025_32718": {
        "title": "CVPR 2025 Modular Visual Synthesis",
        "conference": "CVPR",
        "year": 2025,
        "layout_mode": "cvpr_visual_stage",
        "header_style": "solid_ribbon",
        "canvas_bg": "#F6F8FA",
        "surface_bg": "#FFFFFF",
        "surface_alt_bg": "#EDF2F7",
        "banner_bg": "#1B4965",
        "banner_ink": "#FFFFFF",
        "accent": "#1B4965",
        "accent_soft": "#E6F0F6",
        "body_ink": "#0F172A",
        "border_tint": "#CBD5E1",
        "col_weights": "0.94fr 1.34fr 1.04fr",
        "hero_fig_max_h": 470,
        "side_fig_max_h": 420,
        "qual_fig_max_h": 315,
    },
    "neurips_2023_71245": {
        "title": "Sparse Parameterization for Epitomic Dataset Distillation",
        "conference": "NeurIPS",
        "year": 2023,
        "layout_mode": "neurips_editorial",
        "header_style": "immersive_band",
        "canvas_bg": "#F8F7F4",
        "surface_bg": "#FFFFFF",
        "surface_alt_bg": "#F1EFEA",
        "banner_bg": "#1E1B4B",
        "banner_ink": "#FFFFFF",
        "accent": "#3730A3",
        "accent_soft": "#EEF2FF",
        "body_ink": "#0F172A",
        "border_tint": "#D6D3CD",
        "col_weights": "0.95fr 1.24fr 1.05fr",
        "hero_fig_max_h": 390,
        "side_fig_max_h": 295,
        "qual_fig_max_h": 250,
    },
    "icml_2024_33861": {
        "title": "ICML 2024 Quantitative & Ablation Bento",
        "conference": "ICML",
        "year": 2024,
        "layout_mode": "icml_bento",
        "header_style": "immersive_band",
        "canvas_bg": "#F1F5F9",
        "surface_bg": "#FFFFFF",
        "surface_alt_bg": "#EFF6FF",
        "banner_bg": "#0F172A",
        "banner_ink": "#FFFFFF",
        "accent": "#1D4ED8",
        "accent_soft": "#DBEAFE",
        "body_ink": "#0F172A",
        "border_tint": "#CBD5E1",
        "col_weights": "0.92fr 1.22fr 1.12fr",
        "hero_fig_max_h": 455,
        "side_fig_max_h": 405,
        "qual_fig_max_h": 300,
    },
    "iclr_2024_18402": {
        "title": "ICLR 2024 Representation & Mechanism Split",
        "conference": "ICLR",
        "year": 2024,
        "layout_mode": "neurips_editorial",
        "header_style": "solid_ribbon",
        "canvas_bg": "#FAF8F7",
        "surface_bg": "#FFFFFF",
        "surface_alt_bg": "#FDF2F2",
        "banner_bg": "#7F1D1D",
        "banner_ink": "#FFFFFF",
        "accent": "#991B1B",
        "accent_soft": "#FEE2E2",
        "body_ink": "#111827",
        "border_tint": "#E5D5D5",
        "col_weights": "0.94fr 1.26fr 1.04fr",
        "hero_fig_max_h": 390,
        "side_fig_max_h": 290,
        "qual_fig_max_h": 255,
    },
}

CONFERENCE_DEFAULTS: dict[str, str] = {
    "CVPR": "cvpr_2025_33828",
    "ICML": "icml_2024_33861",
    "NEURIPS": "neurips_2023_71245",
    "ICLR": "iclr_2024_18402",
}

_PALETTE_CACHE: dict[str, tuple[str, str]] = {}


def _sample_poster_banner_accent(img_path: Path, fallback_banner: str, fallback_accent: str) -> tuple[str, str]:
    """Sample dominant saturated color from top 18% of a real poster image (cached)."""
    key = str(img_path)
    if key in _PALETTE_CACHE:
        return _PALETTE_CACHE[key]
    try:
        from PIL import Image

        with Image.open(img_path) as im:
            rgb_im = im.convert("RGB")
            w, h = rgb_im.size
            crop = rgb_im.crop((0, 0, w, max(12, int(h * 0.18)))).resize((64, 20))
            buckets: dict[tuple[int, int, int], int] = {}
            for r, g, b in crop.getdata():
                mx, mn = max(r, g, b), min(r, g, b)
                # Prefer rich, non-white, non-pure-black chromatic pixels
                if mx > 240 and mn > 220:
                    continue
                if mx < 28:
                    continue
                if (mx - mn) < 24:
                    continue
                q = ((r // 24) * 24, (g // 24) * 24, (b // 24) * 24)
                buckets[q] = buckets.get(q, 0) + 1
            if buckets:
                best_rgb = max(buckets.items(), key=lambda kv: kv[1])[0]
                raw_hex = "#{:02X}{:02X}{:02X}".format(*best_rgb)
                accent = ensure_contrast(raw_hex, "#FFFFFF", 4.6)
                banner = ensure_contrast(raw_hex, "#FFFFFF", 5.2)
                _PALETTE_CACHE[key] = (banner, accent)
                return banner, accent
    except Exception:
        pass
    _PALETTE_CACHE[key] = (fallback_banner, fallback_accent)
    return fallback_banner, fallback_accent


def _distilled_genomes() -> dict[str, dict[str, Any]]:
    p = PAPER2X_DATA / "rsi" / "distilled_exemplars.json"
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        out = {}
        for item in raw.get("exemplars", []):
            g = item.get("genome") or {}
            if g.get("exemplar_id"):
                out[g["exemplar_id"]] = g
        return out
    except Exception:
        return {}


def _connect_ro(db_path: Path):
    conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return closing(conn)


def hub_overview() -> dict[str, Any]:
    """Summarize all 4 curated reference corpora (`poster`, `pptx`, `web`, `video`)."""
    out: dict[str, Any] = {"available": PAPER2X_DATA.is_dir(), "corpora": {}}
    for fmt in ("poster", "pptx", "web", "video"):
        cdir = PAPER2X_DATA / f"{fmt}_corpus"
        mfile = cdir / "manifest.json"
        if not mfile.is_file():
            out["corpora"][fmt] = {"available": False, "works": 0, "sections": 0}
            continue
        m = json.loads(mfile.read_text(encoding="utf-8"))
        works = m.get("posters") or m.get("works") or []
        secs = m.get("sections") or []
        confs: dict[str, int] = {}
        for w in works:
            c = str(w.get("conference") or "Top Venue")
            confs[c] = confs.get(c, 0) + 1
        out["corpora"][fmt] = {
            "available": True,
            "works": len(works),
            "sections": len(secs),
            "conferences": confs,
        }
    return out


def resolve_exemplar_media(fmt: str, rel_path: str) -> Path | None:
    """Safely resolve an image/asset inside `paper2x/data/<fmt>_corpus/`."""
    if fmt not in ("poster", "pptx", "web", "video"):
        return None
    root = (PAPER2X_DATA / f"{fmt}_corpus").resolve()
    clean = rel_path.lstrip("/")
    target = (root / clean).resolve()
    if target.is_relative_to(root) and target.is_file():
        return target
    return None


def _build_poster_spec_from_row(row: dict[str, Any], genomes: dict[str, dict[str, Any]], crops: dict[str, str]) -> PosterStyleSpec:
    pid = row["poster_id"]
    conf = str(row.get("conference") or "CVPR")
    year = int(row.get("year") or 2024)
    base_key = pid if pid in BUILTIN_PRESETS else CONFERENCE_DEFAULTS.get(conf.upper(), "cvpr_2025_33828")
    base = dict(BUILTIN_PRESETS[base_key])

    # Apply pre-distilled genome if available, else sample real banner hue from poster thumbnail/full PNG
    g = genomes.get(pid)
    cdir = PAPER2X_DATA / "poster_corpus"
    thumb_rel = f"full_posters/thumbs/{pid}.jpg"
    if not (cdir / thumb_rel).is_file():
        thumb_rel = f"full_posters/{pid}.png"
    full_rel = f"full_posters/{pid}.png"

    if g:
        accent = ensure_contrast(g.get("accent_primary", base["accent"]), "#FFFFFF", 4.6)
        banner_bg = g.get("banner_bg", base["banner_bg"])
        banner_ink = "#FFFFFF" if _luminance(banner_bg) < 0.35 else "#0F172A"
        if banner_ink == "#0F172A":
            # Keep banner authoritative dark/rich for academic readability
            banner_bg = accent
            banner_ink = "#FFFFFF"
        canvas_bg = g.get("canvas_bg", base["canvas_bg"])
        surface_alt = g.get("surface_alt_bg", base["surface_alt_bg"])
    else:
        img_file = cdir / thumb_rel if (cdir / thumb_rel).is_file() else cdir / full_rel
        banner_bg, accent = _sample_poster_banner_accent(img_file, base["banner_bg"], base["accent"])
        banner_ink = "#FFFFFF"
        canvas_bg = base["canvas_bg"]
        surface_alt = base["surface_alt_bg"]

    # Soft tint from accent
    ac = accent.lstrip("#")
    ar, ag, ab = (int(ac[i : i + 2], 16) for i in (0, 2, 4))
    accent_soft = "#{:02X}{:02X}{:02X}".format(
        round(255 - (255 - ar) * 0.11),
        round(255 - (255 - ag) * 0.11),
        round(255 - (255 - ab) * 0.11),
    )
    border_tint = "#{:02X}{:02X}{:02X}".format(
        round(255 - (255 - ar) * 0.24),
        round(255 - (255 - ag) * 0.24),
        round(255 - (255 - ab) * 0.24),
    )

    return PosterStyleSpec(
        exemplar_id=pid,
        title=row.get("title") or base["title"],
        conference=conf,
        year=year,
        layout_mode=base["layout_mode"],
        header_style=base["header_style"],
        canvas_bg=canvas_bg,
        surface_bg="#FFFFFF",
        surface_alt_bg=surface_alt,
        banner_bg=banner_bg,
        banner_ink=banner_ink,
        accent=accent,
        accent_soft=accent_soft,
        body_ink="#0F172A",
        border_tint=border_tint,
        col_weights=base["col_weights"],
        hero_fig_max_h=base["hero_fig_max_h"],
        side_fig_max_h=base["side_fig_max_h"],
        qual_fig_max_h=base["qual_fig_max_h"],
        thumb_url=f"/api/exemplars/media/poster/{thumb_rel}",
        full_url=f"/api/exemplars/media/poster/{full_rel}",
        reference_crops=crops,
    )


def list_modality_exemplars(fmt: str = "poster", conference: str | None = None, limit: int = 60) -> list[dict[str, Any]]:
    """List browsable top-venue exemplars for Studio Space Galleries."""
    cdir = PAPER2X_DATA / f"{fmt}_corpus"
    mfile = cdir / "manifest.json"
    if not mfile.is_file():
        if fmt == "poster":
            choices = [RESULTS_FOCUS] + [PosterStyleSpec(exemplar_id=k, **v) for k, v in BUILTIN_PRESETS.items()]
            return [spec.to_dict() for spec in choices
                    if not conference or spec.conference.casefold() == conference.casefold()][:limit]
        return []

    m = json.loads(mfile.read_text(encoding="utf-8"))
    if fmt == "poster":
        genomes = _distilled_genomes()
        crops_by_pid: dict[str, dict[str, str]] = {}
        for s in m.get("sections", []):
            pid = s.get("poster_id")
            st = s.get("section_type")
            f = s.get("file")
            if pid and st and f and (cdir / f).is_file():
                crops_by_pid.setdefault(pid, {})[st] = str((cdir / f).resolve())
        items = [RESULTS_FOCUS.to_dict()] if not conference or conference == RESULTS_FOCUS.conference else []
        for row in m.get("posters", []):
            if conference and str(row.get("conference", "")).lower() != conference.lower():
                continue
            spec = _build_poster_spec_from_row(row, genomes, crops_by_pid.get(row["poster_id"], {}))
            d = spec.to_dict()
            d["split"] = row.get("split", "evolve")
            d["section_count"] = len(spec.reference_crops)
            items.append(d)
            if len(items) >= limit:
                break
        return items[:limit]

    # pptx / web / video
    secs_by_wid: dict[str, list[dict[str, Any]]] = {}
    for s in m.get("sections", []):
        wid = s.get("work_id")
        if wid:
            secs_by_wid.setdefault(wid, []).append(s)
    out = []
    for w in m.get("works", []):
        if conference and str(w.get("conference", "")).lower() != conference.lower():
            continue
        wid = w["work_id"]
        w_secs = secs_by_wid.get(wid, [])
        thumb = w.get("thumbnail") or (w_secs[0].get("thumbnail") or w_secs[0].get("file") if w_secs else "")
        out.append({
            "exemplar_id": wid,
            "title": w.get("title", wid),
            "conference": w.get("conference", "Top Venue"),
            "year": w.get("year", 2024),
            "split": w.get("split", "evolve"),
            "section_count": len(w_secs),
            "thumb_url": f"/api/exemplars/media/{fmt}/{thumb}" if thumb else "",
            "source_url": w.get("source_url", ""),
        })
        if len(out) >= limit:
            break
    return out


def match_poster_exemplar(
    outline: Any,
    paper: dict[str, Any],
    *,
    exemplar_id: str | None = None,
) -> PosterStyleSpec:
    """Match a paper (or explicit user choice) to a top-venue PosterStyleSpec.

    Auto-matching strictly uses the `evolve` split so `holdout` posters remain untouched
    for zero-leakage evaluation. Explicit `exemplar_id` allows picking any poster in Studio.
    """
    if exemplar_id == RESULTS_FOCUS.exemplar_id or (not exemplar_id and configured_poster_template()):
        return PosterStyleSpec(**RESULTS_FOCUS.to_dict())
    all_posters = [p for p in list_modality_exemplars("poster", limit=100)
                   if p["exemplar_id"] != RESULTS_FOCUS.exemplar_id]
    if not all_posters:
        all_posters = [PosterStyleSpec(exemplar_id=k, **v).to_dict() for k, v in BUILTIN_PRESETS.items()]
    by_id = {p["exemplar_id"]: p for p in all_posters}

    if exemplar_id and exemplar_id in by_id:
        chosen = dict(by_id[exemplar_id])
        chosen.pop("split", None)
        chosen.pop("section_count", None)
        spec = PosterStyleSpec(**chosen)
        spec.match_reason = f"用户指定顶会母版：{spec.conference} {spec.year} ({spec.exemplar_id})"
        return spec

    title_blob = f"{getattr(outline, 'title', '')} " + " ".join(
        getattr(s, "title", "") for s in getattr(outline, "slides", [])
    )
    low = title_blob.lower()
    fig_n = len(paper.get("figures") or [])
    tab_n = len(paper.get("tables") or [])

    # The figure count alone cannot distinguish experimental plots from vision demos.
    subject = (paper.get("title") or getattr(outline, "title", "") or "").lower()
    vision_topic = re.search(
        r"\b(?:visual|image|video|vision|diffusion|segmentation|detection|nerf|rendering|camera|pixel)\b"
        r"|计算机视觉|图像分割|目标检测", subject)
    systems_topic = re.search(
        r"\b(?:benchmark\w*|gpu|throughput|latency|compiler|quantization|inference kernel)\b"
        r"|基准测试|吞吐量", subject)
    results_section = any(
        re.search(r"\b(?:results?|discussions?|findings|measurements?)\b|结果|讨论|测量",
                  s.get("title") or "", re.I)
        for s in paper.get("sections") or []
    )
    plot_count = sum(
        bool(re.search(r"\b(?:effect|impact|dependence|versus|vs|variation|correlation|ratio|measured|"
                       r"measurement|comparison|distribution|change|response|concentration|temperature)\b"
                       r"|变化|对比|测量|关系|影响|分布", f.get("caption") or "", re.I))
        for f in paper.get("figures") or []
    )
    if not vision_topic and not systems_topic and results_section and fig_n >= 2 and (
        plot_count >= 2 or (tab_n and plot_count)
    ):
        spec = PosterStyleSpec(**RESULTS_FOCUS.to_dict())
        spec.match_reason = (
            f"检测到结果或讨论章节，{plot_count} 张图涉及测量或对比（共 {fig_n} 图 · {tab_n} 表），"
            "采用宽中栏突出主要结果。"
        )
        return spec

    is_vision = bool(
        re.search(
            r"image|vision|visual|diffusion|pixel|video|3d|nerf|gaussian|detection|segmentation|resnet|camera|render|synthesis",
            low,
        )
    )
    is_systems_or_bench = bool(
        re.search(r"flash|kernel|gpu|io-aware|memory|throughput|latency|system|compiler|quantiz|benchmark|distill", low)
    )

    evolve_pool = [p for p in all_posters if p.get("split", "evolve") == "evolve"] or all_posters

    if vision_topic or (not systems_topic and (is_vision or fig_n >= max(5, tab_n + 2))):
        target_conf = "CVPR"
        preferred_id = "cvpr_2025_33828"
        reason = f"视觉/多图型论文（{fig_n} 图 · {tab_n} 表）→ 自动匹配 CVPR 顶会双图主舞台母版"
    elif systems_topic or is_systems_or_bench or tab_n >= fig_n + 1:
        target_conf = "ICML"
        preferred_id = "icml_2024_33861"
        reason = f"定量基准/系统型论文（{tab_n} 表 · {fig_n} 图）→ 自动匹配 ICML 顶会数据对比母版"
    else:
        target_conf = "NeurIPS"
        preferred_id = "neurips_2023_71245"
        reason = f"方法与理论均衡型论文（{fig_n} 图 · {tab_n} 表）→ 自动匹配 NeurIPS 顶会学术三栏母版"

    picked = by_id.get(preferred_id)
    if not picked:
        conf_hits = [p for p in evolve_pool if str(p.get("conference", "")).upper() == target_conf.upper()]
        picked = conf_hits[0] if conf_hits else evolve_pool[0]

    clean = {k: v for k, v in picked.items() if k not in ("split", "section_count")}
    spec = PosterStyleSpec(**clean)
    spec.match_reason = reason
    return spec
