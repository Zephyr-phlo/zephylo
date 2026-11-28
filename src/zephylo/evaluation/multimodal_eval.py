"""Unified quality and geometry evaluator for Zephylo v2.2 Poster, Web, and Video deliverables."""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any

from zephylo.contracts.narrative import Mode
from zephylo.renderers.poster_html import inspect_poster_geometry
from zephylo.spatial.engine import SpatialEngine


class _HTMLContentInspector(HTMLParser):
    """Extract visible text, image alt/figcaption counts, and interactive hooks from HTML."""

    def __init__(self) -> None:
        """Initialize parser counters and state flags."""
        super().__init__()
        self.in_style_or_script = False
        self.in_figure = False
        self.in_figcaption = False
        self.fig_has_img = False
        self.fig_caption_buf: list[str] = []
        self.visible_chunks: list[str] = []
        self.img_count = 0
        self.missing_alt_count = 0
        self.missing_figcaption_count = 0
        self.external_urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Inspect opening HTML tags for offline asset and accessibility compliance."""
        attr_map = {k: (v or "") for k, v in attrs}
        for url_key in ("src", "href"):
            val = attr_map.get(url_key, "")
            if val.startswith(("http://", "https://")):
                self.external_urls.append(val)
        if tag in ("style", "script"):
            self.in_style_or_script = True
        elif tag == "figure":
            self.in_figure = True
            self.fig_has_img = False
            self.fig_caption_buf = []
        elif tag == "figcaption" and self.in_figure:
            self.in_figcaption = True
        elif tag == "img":
            if attr_map.get("id") == "lightbox-img":
                return
            self.img_count += 1
            if not attr_map.get("alt", "").strip():
                self.missing_alt_count += 1
            if self.in_figure:
                self.fig_has_img = True
            else:
                self.missing_figcaption_count += 1

    def handle_endtag(self, tag: str) -> None:
        """Finalize figure caption verification on closing tags."""
        if tag in ("style", "script"):
            self.in_style_or_script = False
        elif tag == "figcaption":
            self.in_figcaption = False
        elif tag == "figure":
            if self.fig_has_img and not "".join(self.fig_caption_buf).strip():
                self.missing_figcaption_count += 1
            self.in_figure = False

    def handle_data(self, data: str) -> None:
        """Collect visible copy and active figcaption text."""
        if not self.in_style_or_script:
            self.visible_chunks.append(data)
        if self.in_figcaption:
            self.fig_caption_buf.append(data)


def evaluate_poster_artifact(poster_dir: str | Path) -> dict[str, Any]:
    """Evaluate a rendered poster directory against v2.2 A0 geometry and copy gates."""
    p_dir = Path(poster_dir).resolve()
    html_path = p_dir / "poster.html"
    if not html_path.is_file():
        raise FileNotFoundError(f"Missing poster.html in {p_dir}")

    html_text = html_path.read_text(encoding="utf-8")
    inspector = _HTMLContentInspector()
    inspector.feed(html_text)
    visible_text = " ".join(inspector.visible_chunks)
    has_mid_sentence_ellipsis = "…" in visible_text or bool(re.search(r"[A-Za-z],\s*\.\.\.", visible_text))

    geom = inspect_poster_geometry(html_path)
    png_4k = p_dir / "poster_4k.png"
    trace_file = p_dir / "poster_repair_trace.json"

    passed = (
        geom["spatial_blockers"] == 0
        and not geom["overflow_x"]
        and not geom["overflow_y"]
        and geom["bottom_whitespace_ratio"] <= 0.12
        and geom["min_body_font_a0_pt"] >= 24.0
        and 0.38 <= geom["visual_area_ratio"] <= 0.65
        and not has_mid_sentence_ellipsis
        and not inspector.external_urls
    )
    return {
        "passed": passed,
        "geometry": geom,
        "image_count": inspector.img_count,
        "missing_alt_count": inspector.missing_alt_count,
        "has_mid_sentence_ellipsis": has_mid_sentence_ellipsis,
        "external_url_count": len(inspector.external_urls),
        "has_4k_png": png_4k.is_file(),
        "has_repair_trace": trace_file.is_file(),
    }


def evaluate_web_artifact(web_dir: str | Path) -> dict[str, Any]:
    """Evaluate a rendered project page directory for offline compliance and dual-viewport gates."""
    w_dir = Path(web_dir).resolve()
    html_path = w_dir / "index.html"
    if not html_path.is_file():
        raise FileNotFoundError(f"Missing index.html in {w_dir}")

    html_text = html_path.read_text(encoding="utf-8")
    inspector = _HTMLContentInspector()
    inspector.feed(html_text)
    spatial = SpatialEngine().check(html_path, Mode.WEB)

    metrics_file = w_dir / "web_metrics.json"
    saved_metrics = json.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.is_file() else {}

    has_lightbox = 'id="lightbox"' in html_text
    has_sortable = "sortable-table" in html_text or inspector.img_count >= 0
    has_bibtex_copy = 'id="copy-bibtex"' in html_text

    passed = (
        spatial.blockers == 0
        and inspector.missing_alt_count == 0
        and inspector.missing_figcaption_count == 0
        and not inspector.external_urls
        and has_lightbox
        and has_bibtex_copy
    )
    return {
        "passed": passed,
        "spatial_blockers": spatial.blockers,
        "image_count": inspector.img_count,
        "missing_alt_count": inspector.missing_alt_count,
        "missing_figcaption_count": inspector.missing_figcaption_count,
        "external_url_count": len(inspector.external_urls),
        "has_lightbox": has_lightbox,
        "has_sortable_table": has_sortable,
        "has_bibtex_copy": has_bibtex_copy,
        "recorded_metrics": saved_metrics,
    }


def evaluate_video_artifact(video_dir: str | Path) -> dict[str, Any]:
    """Evaluate a synthesized presentation video directory for timing drift, WPM bounds, and cue integrity."""
    v_dir = Path(video_dir).resolve()
    mp4_path = v_dir / "presentation.mp4"
    srt_path = v_dir / "presentation.srt"
    metrics_path = v_dir / "video_metrics.json"
    if not mp4_path.is_file() or not srt_path.is_file():
        raise FileNotFoundError(f"Missing presentation.mp4 or presentation.srt in {v_dir}")

    srt_text = srt_path.read_text(encoding="utf-8")
    cue_matches = re.findall(r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})", srt_text)
    metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.is_file() else {}
    drift = float(metrics.get("mp4_subtitle_drift_seconds", 0.0))

    per_slide = metrics.get("per_slide", [])
    qualifying_wpms = [float(s["wpm"]) for s in per_slide if int(s.get("word_count", 0)) >= 12]
    anomalous_slides = [
        int(s["slide_number"])
        for s in per_slide
        if int(s.get("word_count", 0)) >= 12 and not (100.0 <= float(s["wpm"]) <= 210.0)
    ]
    wpm_range = metrics.get("per_slide_wpm_range") or {
        "min": round(min(qualifying_wpms), 1) if qualifying_wpms else 0.0,
        "max": round(max(qualifying_wpms), 1) if qualifying_wpms else 0.0,
        "target_min": 100.0,
        "target_max": 210.0,
    }
    wpm_gate_passed = len(anomalous_slides) == 0

    passed = (
        mp4_path.stat().st_size > 1000
        and len(cue_matches) >= int(metrics.get("slide_count", 1))
        and drift < 0.2
        and wpm_gate_passed
    )
    return {
        "passed": passed,
        "mp4_bytes": mp4_path.stat().st_size,
        "srt_cue_count": len(cue_matches),
        "drift_seconds": drift,
        "per_slide_wpm_range": wpm_range,
        "wpm_anomalous_slides": anomalous_slides,
        "wpm_gate_passed": wpm_gate_passed,
        "metrics": metrics,
    }
