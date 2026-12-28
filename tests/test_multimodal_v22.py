"""Comprehensive v2.2 unit and Chromium integration tests for Poster, Web, and Video modalities."""

import io
import json
from pathlib import Path
import tokenize
import xml.etree.ElementTree as ET

import pytest

from zephylo.contracts.design import DesignProgram, Palette
from zephylo.contracts.narrative import Mode
from zephylo.design.program_planner import plan_design
from zephylo.evaluation.multimodal_eval import (
    evaluate_poster_artifact,
    evaluate_video_artifact,
    evaluate_web_artifact,
)
from zephylo.narrative.rst_pruner import prune
from zephylo.renderers.multimodal_core import (
    FigureAsset,
    KPIItem,
    load_multimodal_bundle,
    render_clean_table_html,
    render_zero_baseline_chart_svg,
    truncate_sentence,
)
from zephylo.renderers.poster_html import render_and_repair_poster, render_v22_poster
from zephylo.renderers.video_synth import (
    _select_voice_and_rate,
    _synthesize_speech,
    _write_deterministic_wav,
    split_aligned_cues,
    synthesize,
    vtt_timestamp,
)
from zephylo.renderers.web_html import render_and_verify_web
from helpers import sample


def _make_synthetic_v22_run(root: Path) -> Path:
    """Create a self-contained v2.2 run directory with commitments, outline, table, figure, and slides."""
    narrative = root / "narrative"
    figures = root / "figures"
    slides = root / "slides"
    narrative.mkdir(parents=True)
    figures.mkdir(parents=True)
    slides.mkdir(parents=True)

    # Minimal valid 1x1 PNG bytes scaled via CSS or small raster created via PyMuPDF
    import fitz

    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 640, 360), False)
    pix.clear_with(240)
    pix.save(str(figures / "fig_1.png"))
    pix2 = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 600, 380), False)
    pix2.clear_with(232)
    pix2.save(str(figures / "fig_2.png"))

    (narrative / "paper_full.md").write_text(
        "<!-- page 1 -->\n"
        "A STRONGLY GROUNDED MULTIMODAL BENCHMARK STUDY\n\n"
        "Alice Researcher∗, Bob Scientist∗\n"
        " Stanford University\n\n"
        "ABSTRACT\n"
        "We present a unified architecture achieving 92.4% accuracy with 2.8× faster throughput.\n",
        encoding="utf-8",
    )
    (narrative / "metadata.json").write_text(
        json.dumps(
            {
                "title": "A S G M B S",
                "authors": ["Alice Researcher", "∗", "Bob Scientist", "Stanford University", "https://github.com/example/study"],
                "venue": "Published as a conference paper at ICLR 2025",
                "figures": [
                    {
                        "id": "fig_1",
                        "path": "figures/fig_1.png",
                        "source_id": "page_2",
                        "width": 640,
                        "height": 360,
                        "aspect_ratio": 1.777,
                        "orientation": "wide",
                        "caption": "Figure 1: Model architecture overview showing latent token routing [12] (see Sec. 3).",
                        "clean_caption": "Figure 1: Model architecture overview showing latent token routing.",
                    },
                    {
                        "id": "fig_2",
                        "path": "figures/fig_2.png",
                        "source_id": "page_4",
                        "width": 600,
                        "height": 380,
                        "aspect_ratio": 1.579,
                        "orientation": "wide",
                        "caption": "Figure 2: Accuracy versus compute scaling frontier across five benchmarks.",
                        "clean_caption": "Figure 2: Accuracy versus compute scaling frontier across five benchmarks.",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    (narrative / "tables.json").write_text(
        json.dumps(
            [
                {
                    "id": "table_1",
                    "page": 4,
                    "source_id": "page_4",
                    "extraction": "booktabs_rules",
                    "caption": "Table 1: Comparison with state-of-the-art baselines on the primary benchmark. Additional details appear in Appendix B.",
                    "headers": ["Method", "Accuracy (%)", "Speedup"],
                    "rows": [
                        ["Baseline CNN [4]", "86.1", "1.0×"],
                        ["Transformer (base model)", "89.7", "1.9×"],
                        ["Proposed (ours)", "92.4", "2.8×"],
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    (narrative / "matched_assets.json").write_text(
        json.dumps(
            [
                {
                    "section_id": "sec_method",
                    "section_kind": "method",
                    "matched_figures": [{"id": "fig_1", "match_score": 9.1}],
                    "matched_tables": [],
                },
                {
                    "section_id": "sec_exp",
                    "section_kind": "experiments",
                    "matched_figures": [{"id": "fig_2", "match_score": 8.4}],
                    "matched_tables": [{"id": "table_1", "match_score": 9.5}],
                },
            ]
        ),
        encoding="utf-8",
    )
    (narrative / "commitments.json").write_text(
        json.dumps(
            {
                "title": "A S G M B S",
                "core_claim": {
                    "text": "Latent token routing separates representation compression from sequence reasoning, improving accuracy to 92.4% while delivering a 2.8× throughput speedup.",
                    "source_ids": ["page_1", "page_4"],
                },
                "snapshot": {
                    "one_line_gist": {
                        "text": "Latent token routing reaches 92.4% benchmark accuracy at 2.8× faster inference throughput.",
                        "source_ids": ["page_1"],
                    }
                },
                "quantitative_anchors": [
                    {
                        "text": "Table 1: Comparison with state-of-the-art baselines on the primary benchmark.",
                        "source_ids": ["page_4"],
                        "source_kind": "table",
                        "table_id": "table_1",
                    },
                    {
                        "text": "Overall, we observe a speed-up of at least 2.8× while reaching 92.4% accuracy on ImageNet.",
                        "source_ids": ["page_4"],
                        "source_kind": "prose",
                    },
                ],
                "narrative_spine": [
                    {
                        "stage": "Problem",
                        "text": "Dense token attention scales quadratically with spatial resolution.",
                        "source_ids": ["page_1"],
                    },
                    {
                        "stage": "Mechanism",
                        "text": "Adaptive token routing compresses redundant patches before deep self-attention.",
                        "source_ids": ["page_2"],
                    },
                ],
                "core_content": {
                    "thesis": {
                        "text": "Latent token routing separates representation compression from sequence reasoning, improving accuracy to 92.4% while delivering a 2.8× throughput speedup.",
                        "source_ids": ["page_1", "page_4"],
                    },
                    "core_contributions": [
                        {"text": "A lightweight token router that preserves spatial boundaries without dense pixel attention.", "source_ids": ["page_2"]},
                        {"text": "Controlled scaling experiments across three compute budgets confirming 2.8× speedup.", "source_ids": ["page_4"]},
                    ],
                    "key_takeaways": [
                        {"text": "Selective token routing removes quadratic overhead on redundant background regions.", "source_ids": ["page_2"]},
                        {"text": "Controlled evaluation reaches 92.4% accuracy versus 86.1% for the dense baseline.", "source_ids": ["page_4"]},
                        {"text": "Fine-grained pixel reconstruction tasks still require high-resolution decoder features.", "source_ids": ["page_5"]},
                    ],
                    "limitations": [
                        {"text": "Routing gains diminish on tiny 32×32 inputs where patch counts are already small.", "source_ids": ["page_5"]}
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    (narrative / "deck_outline.json").write_text(
        json.dumps(
            {
                "title": "A Strongly Grounded Multimodal Benchmark Study",
                "slide_count": 3,
                "slides": [
                    {
                        "slide_number": 1,
                        "archetype": "title",
                        "role": "title",
                        "title": "A Strongly Grounded Multimodal Benchmark Study",
                        "takeaway": "Latent token routing reaches 92.4% accuracy with 2.8× faster throughput.",
                        "bullets": [],
                        "speaker_notes": "Welcome to this presentation on latent token routing. Our approach reaches 92.4 percent accuracy while achieving a 2.8 times speedup.",
                        "source_ids": ["page_1"],
                        "matched_figures": [],
                        "matched_tables": [],
                        "visual_items": [],
                    },
                    {
                        "slide_number": 2,
                        "archetype": "method",
                        "role": "method",
                        "title": "Adaptive token routing compresses redundant spatial tokens",
                        "takeaway": "Route informative patches into deep self-attention and bypass static background regions.",
                        "bullets": [
                            "**Routing:** Lightweight gating scores each patch embedding before encoder blocks.",
                            "**Compute:** Quadratic self-attention operates only on retained tokens.",
                        ],
                        "speaker_notes": "Figure 1 illustrates the routing mechanism. Informative patches enter the deep encoder blocks while background tokens take a lightweight bypass path.",
                        "source_ids": ["page_2"],
                        "matched_figures": [{"id": "fig_1", "match_score": 9.1}],
                        "matched_tables": [],
                        "visual_items": [
                            {"label": "92.4%", "sublabel": "Primary benchmark accuracy"},
                            {"label": "2.8×", "sublabel": "Measured throughput speedup"},
                            {"label": "12 ms", "sublabel": "Median batch latency"},
                        ],
                    },
                    {
                        "slide_number": 3,
                        "archetype": "results",
                        "role": "experiments",
                        "title": "Proposed routing achieves 92.4% accuracy and 2.8× speedup",
                        "takeaway": "Outperforms Baseline CNN (86.1%) and base Transformer (89.7%) under matched training epochs.",
                        "bullets": [
                            "**Accuracy:** Improves top-1 accuracy from 86.1% to 92.4%.",
                            "**Boundary:** Gains narrow on low-resolution 32×32 inputs.",
                        ],
                        "speaker_notes": "Table 1 compares our method against the 86.1 percent baseline and the 89.7 percent base model. Our model reaches 92.4 percent accuracy at 2.8 times speedup.",
                        "source_ids": ["page_4", "page_5"],
                        "matched_figures": [{"id": "fig_2", "match_score": 8.4}],
                        "matched_tables": [{"id": "table_1", "match_score": 9.5}],
                        "visual_items": [],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    for idx in range(1, 4):
        visual_block = (
            '<figure class="img-pane" data-spatial="block"><img src="../figures/fig_1.png" alt="Fig 1"><figcaption>Figure 1</figcaption></figure>'
            if idx == 2
            else '<div class="native-table-wrap" data-spatial="block"><table class="academic-table"><tr><th>Method</th><th>Acc</th></tr><tr><td>Proposed</td><td>92.4%</td></tr></table></div>'
            if idx == 3
            else '<div class="cover-box"><h1>A Strongly Grounded Multimodal Benchmark Study</h1></div>'
        )
        (slides / f"slide_{idx:02}.html").write_text(
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<style>*{box-sizing:border-box}body{margin:0}.canvas{width:1280px;height:720px;padding:40px;background:#F8FAFC;color:#0F172A;font-family:sans-serif}"
            ".img-pane img{max-width:480px;max-height:300px}.native-table-wrap{padding:16px;background:#FFF;border:1px solid #CBD5E1}</style>"
            f"</head><body><div class='canvas' data-canvas='slide'><h2>Slide {idx}</h2>{visual_block}</div></body></html>",
            encoding="utf-8",
        )
    return root


def test_complete_clause_truncation_and_chart_labels() -> None:
    """Verify complete-clause compression never emits ellipsis and preserves chart labels."""
    long_text = (
        "Table 3. Comparison of a class-conditional ImageNet LDM with recent state-of-the-art methods "
        "for class-conditional image generation on ImageNet [12] (see Appendix D.4). "
        "A more detailed comparison with additional baselines can be found in Supplement F."
    )
    short = truncate_sentence(long_text, 120)
    assert "…" not in short
    assert not short.endswith("...")
    assert short.endswith(".")

    clause_text = (
        "Moderate spatial compression improves the quality-compute tradeoff over pixel-space diffusion, "
        "while cross-attention extends the same framework to flexible conditional synthesis across modalities."
    )
    compressed = truncate_sentence(clause_text, 110)
    assert "…" not in compressed
    assert compressed.endswith(".")


def test_poster_without_exhibits_preserves_results_and_real_zero_metrics() -> None:
    plan = prune(sample(), Mode.POSTER)
    bundle = load_multimodal_bundle(plan=plan)
    result = bundle.beats[0]
    result.role = "results"
    result.takeaway = "相同工况下，换热系数提升了百分之八。"
    result.bullets = [result.takeaway, "在相同流量下，压降保持稳定。"]
    program = plan_design(plan)
    html = render_v22_poster(bundle, program)
    assert html.count("Method workflow diagram") == 1
    assert html.count(result.takeaway) == 1
    assert result.bullets[1] in html
    assert 'class="kpi-card"' not in html
    assert "0 Figs" not in html and "0 Tables" not in html

    result.takeaway = "The experiments test the proposed approach."
    result.bullets = [
        "Table 1", "Figure 3 shows the training curve.",
        "Table 2 reports a change of -1.5 dB.", "Table 2 reports a change of 1.5 dB.",
    ]
    html = render_v22_poster(bundle, program)
    assert result.takeaway not in html and "Table 1" not in html and "Figure 3" not in html
    assert all(s in html for s in result.bullets[2:])

    bundle.kpis = [KPIItem("0%", "Error rate", "Held-out split"), KPIItem("", "Missing", "")]
    bundle.beats = []
    html = render_v22_poster(bundle, program)
    assert html.count('class="kpi-card"') == 1
    assert "0%" in html and "Missing" not in html
    assert "Experimental Results" not in html


def test_poster_checks_statistics_against_sections_and_formats_paper_metadata(tmp_path: Path) -> None:
    plan = prune(sample(), Mode.POSTER)
    bundle = load_multimodal_bundle(plan=plan)
    bundle.source_dir = tmp_path
    bundle.authors = ["Jianhong Zhou", "Received August", "Revised February", "Accepted February"]
    bundle.figures = [FigureAsset(
        "fig_4", "figure.png", tmp_path / "figure.png",
        "Fig. 4. Channel layouts for four designs.", "Fig.", source_id="page_6",
    )]
    prior = "The earlier study saved 50.9% in pumping power."
    current = "The new design improved the coefficient by 56%."
    bundle.takeaways = [prior, current]
    program = plan_design(plan)
    assert prior in render_v22_poster(bundle, program)  # No sections for legacy inputs.
    narrative = tmp_path / "narrative"
    narrative.mkdir()
    comparison = "Compared with baseline, heat transfer increased by 42%."
    (narrative / "sections.json").write_text(json.dumps([
        {"kind": "intro", "text": prior + " " + current},
        {"kind": "conclusion", "text": current},
        {"kind": "abstract", "text": comparison},
    ]), encoding="utf-8")
    html = render_v22_poster(bundle, program)
    assert current in html and prior not in html
    assert comparison in html
    assert "Jianhong Zhou" in html and all(a not in html for a in bundle.authors[1:])
    assert "Fig. 4. Channel layouts for four designs. (p. 6)" in html


def test_results_template_exports_full_page_table_and_figures(tmp_path):
    import pymupdf
    from zephylo.exemplars.hub import RESULTS_FOCUS

    bundle = load_multimodal_bundle(run_dir=_make_synthetic_v22_run(tmp_path / "paper"))
    folder = tmp_path / "poster"
    program = plan_design(prune(sample(), Mode.POSTER))
    trace = render_and_repair_poster(bundle, program, folder, style_spec=RESULTS_FOCUS)
    assert trace["final_metrics"]["spatial_blockers"] == 0
    html = (folder / "poster.html").read_text(encoding="utf-8")
    assert '<table' in html and '<figure' in html and 'data-template="results_focus"' in html
    with pymupdf.open(folder / "poster_A0.pdf") as pdf:
        assert len(pdf) == 1
        page = pdf[0]
        words = page.get_text("words")
        assert max(word[2] for word in words) > page.rect.width * .8
        assert max(word[3] for word in words) > page.rect.height * .8


def test_results_template_prioritizes_subject_over_secondary_caption_mentions():
    from zephylo.renderers.results_poster import _select_figures

    captions = [
        "Fig. 1. Performance comparison.",
        "Fig. 2. Model architecture.",
        "Fig. 3. Numerical validation. Panel B shows flow patterns.",
        "Fig. 4. Flow patterns under three conditions.",
    ]
    figures = [FigureAsset(str(i), f"fig{i}.png", Path(f"fig{i}.png"), c, c)
               for i, c in enumerate(captions)]
    assert _select_figures(figures)[3] == figures[3]


def test_results_template_available_with_or_without_corpus(tmp_path, monkeypatch):
    from zephylo.exemplars import hub

    monkeypatch.setattr(hub, "PAPER2X_DATA", tmp_path)
    monkeypatch.delenv("ZEPHYLO_POSTER_TEMPLATE", raising=False)
    assert hub.list_modality_exemplars()[0]["exemplar_id"] == "results_focus"
    assert hub.match_poster_exemplar(None, {}).layout_mode == "neurips_editorial"
    monkeypatch.setenv("ZEPHYLO_POSTER_TEMPLATE", "results_focus")
    assert hub.match_poster_exemplar(None, {}).layout_mode == "results_focus"
    assert hub.match_poster_exemplar(None, {}, exemplar_id="icml_2024_33861").layout_mode == "icml_bento"
    assert all(p["conference"] == "CVPR" for p in hub.list_modality_exemplars(conference="CVPR"))
    corpus = tmp_path / "poster_corpus"
    corpus.mkdir()
    (corpus / "manifest.json").write_text('{"posters":[]}', encoding="utf-8")
    assert hub.list_modality_exemplars()[0]["exemplar_id"] == "results_focus"
    assert hub.match_poster_exemplar(None, {}, exemplar_id="results_focus").layout_mode == "results_focus"


def test_results_template_uses_explicit_ordered_ranges_only(tmp_path):
    from zephylo.exemplars.hub import RESULTS_FOCUS
    from zephylo.renderers.results_poster import _ranges

    plan = prune(sample(), Mode.POSTER)
    bundle = load_multimodal_bundle(plan=plan)
    bundle.source_dir = tmp_path
    bundle.title = "Cooling <test> & flow"
    claim = "Transfer increased by 11–17%, 25–32% and 43–51% in A, B and C, respectively."
    assert not _ranges(claim.replace("respectively", "on average"))
    assert not _ranges(claim.replace("25–32", "32–25"))
    assert not _ranges(claim.replace("A, B and C", "A, B and B"))
    assert not _ranges(claim.replace("increased", "decreased"))
    html = render_v22_poster(bundle, plan_design(plan), style_spec=RESULTS_FOCUS)
    assert "Reported gain ranges" not in html
    assert html.count("data-column=") == 3 and "Cooling &lt;test&gt; &amp; flow" in html
    (tmp_path / "extracted_v3.json").write_text(json.dumps({"sections": [
        {"kind": "experiments", "paragraphs": [{"text": claim}]},
        {"kind": "conclusion", "text": "Compared to baseline, the coefficient of C is increased by 43% –51%."},
    ]}), encoding="utf8")
    html = render_v22_poster(bundle, plan_design(plan), style_spec=RESULTS_FOCUS)
    assert "Reported gain ranges" in html and "<strong>43–51%</strong>" in html
    assert "56–87%" not in html and "TOC-III" not in html


def test_poster_uses_four_distinct_figures_when_there_is_no_table() -> None:
    plan = prune(sample(), Mode.POSTER)
    bundle = load_multimodal_bundle(plan=plan)
    bundle.figures = [
        FigureAsset(str(i), f"fig{i}.png", Path(f"fig{i}.png"), f"Figure {i}", f"Figure {i}")
        for i in range(1, 5)
    ]
    bundle.beats[0].role = "experiments"
    bundle.beats[0].takeaway = "Figure 99 describes a different experiment."
    html = render_v22_poster(bundle, plan_design(plan))
    assert "Figure 99" not in html
    assert all(html.count(fig.rel_path) == 1 for fig in bundle.figures)
    assert '<img ' in html.split('data-column="2">')[1]


def test_v22_bundle_recovery_and_poster_web_video_end_to_end(tmp_path: Path) -> None:
    """Exercise MultimodalBundle title recovery, Poster closed-loop repair, Web dual-viewport interactions, and Video synthesis."""
    src_run = _make_synthetic_v22_run(tmp_path / "src_run")
    out_run = tmp_path / "out_run"
    bundle = load_multimodal_bundle(run_dir=src_run)

    # Small-caps corrupted title 'A S G M B S' recovered from paper_full.md
    assert bundle.title == "A Strongly Grounded Multimodal Benchmark Study"
    assert "Alice Researcher" in bundle.authors
    assert bundle.venue == "ICLR 2025"
    assert len(bundle.kpis) == 3

    palette = Palette(paper="#FFFFFF", ink="#18181B", accent="#0F766E", muted="#516269", rule="#D1D5DB")
    poster_prog = plan_design(prune(sample(), Mode.POSTER), palette)
    web_prog = plan_design(prune(sample(), Mode.WEB), palette)

    # 1. Poster closed-loop render & evaluation
    poster_trace = render_and_repair_poster(bundle, poster_prog, out_run / "poster")
    assert poster_trace["converged"] is True
    poster_eval = evaluate_poster_artifact(out_run / "poster")
    assert poster_eval["passed"] is True
    assert poster_eval["has_mid_sentence_ellipsis"] is False
    poster_html = (out_run / "poster/poster.html").read_text(encoding="utf-8")
    assert "Background &amp; Research Significance" in poster_html
    for svg in __import__("re").findall(r"<svg.*?</svg>", poster_html, flags=__import__("re").S):
        ET.fromstring(svg)

    # 2. Video synthesis with deterministic TTS fallback + focus highlights
    mp4_path = synthesize(
        None,
        out_run / "video/presentation.mp4",
        run_dir=src_run,
        deterministic_tts=True,
    )
    assert mp4_path.is_file()
    assert (out_run / "video/presentation.vtt").is_file()
    video_eval = evaluate_video_artifact(out_run / "video")
    assert video_eval["passed"] is True
    assert video_eval["wpm_gate_passed"] is True
    assert 100.0 <= video_eval["per_slide_wpm_range"]["min"] <= 210.0
    assert 100.0 <= video_eval["per_slide_wpm_range"]["max"] <= 210.0
    assert video_eval["metrics"]["focus_highlighted_slides"] >= 2
    assert video_eval["drift_seconds"] < 0.2

    # 3. Web project page render & dual-viewport + interaction verification (with embedded video!)
    web_report = render_and_verify_web(bundle, web_prog, out_run / "web")
    assert web_report["passed"] is True
    assert all(web_report["interactions"].values())
    web_eval = evaluate_web_artifact(out_run / "web")
    assert web_eval["passed"] is True
    assert "narrated-video" in (out_run / "web/index.html").read_text(encoding="utf-8")


def test_voice_auto_selection_and_anti_truncation_fallback(tmp_path: Path) -> None:
    """Verify English narration selects English voice at 160 WPM and recovers from truncated TTS audio."""
    from unittest.mock import patch

    en_voice, en_rate = _select_voice_and_rate("The Transformer replaces recurrence with attention.")
    assert en_rate == "160"
    if en_voice is not None:
        assert en_voice in ("Samantha", "Daniel", "Alex")

    zh_voice, zh_rate = _select_voice_and_rate("本文提出了一种全新的注意力序列建模架构，显著提升了并行训练效率。")
    assert zh_voice is None
    assert zh_rate == "175"

    # Simulate first full-paragraph TTS call truncating early (0.8s for 20 words -> 1500 WPM),
    # then sentence-level retry producing full-duration WAV segments.
    narration = "Attention connects distant positions directly; parallel training becomes practical. Translation reaches state of the art."
    calls: list[Path] = []

    def fake_run(cmd: list[str], **kwargs: object) -> object:
        if cmd and cmd[0] == "say" and "-o" in cmd:
            out_wav = Path(cmd[cmd.index("-o") + 1])
            in_txt = Path(cmd[cmd.index("-f") + 1]).read_text(encoding="utf-8")
            calls.append(out_wav)
            if len(calls) == 1:
                _write_deterministic_wav(out_wav, "tiny", wpm=900.0)
            else:
                _write_deterministic_wav(out_wav, in_txt, wpm=150.0)

        class _Res:
            stdout = "Samantha en_US # Hello\nDaniel en_GB # Hello\n"

        return _Res()

    with patch("zephylo.renderers.video_synth.subprocess.run", side_effect=fake_run), \
         patch("zephylo.renderers.video_synth._active_tts_engine", return_value="say"), \
         patch("zephylo.renderers.video_synth._detect_english_voice", return_value="Samantha"):
        dur = _synthesize_speech(narration, tmp_path / "001.txt", tmp_path / "001.wav")
    assert len(calls) >= 3
    wpm = len(narration.split()) / (dur / 60.0)
    assert 100.0 <= wpm <= 210.0


def test_tts_cross_platform_engines_and_fallback(tmp_path: Path) -> None:
    """Every platform yields a valid narration WAV: real engines build the right
    command, and with no engine installed we fall back to a deterministic WAV."""
    import wave
    from unittest.mock import patch

    from zephylo.renderers import video_synth as vs

    # 1) No engine anywhere -> deterministic constant-duration WAV, never an error.
    with patch.object(vs, "_active_tts_engine", return_value=None):
        dur = vs._synthesize_speech("Hello world.", tmp_path / "a.txt", tmp_path / "a.wav")
    assert dur > 0
    with wave.open(str(tmp_path / "a.wav"), "rb") as wav:
        assert wav.getnframes() > 0

    # 2) Engine dispatch: each engine produces the expected command prefix.
    captured: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        captured.append(cmd)

    sample = "The model improves accuracy."
    for engine in ("say", "sapi", "espeak"):
        captured.clear()
        with patch.object(vs, "_active_tts_engine", return_value=engine), \
             patch.object(vs, "_detect_english_voice", return_value="Samantha"), \
             patch.object(vs.shutil, "which", side_effect=lambda c: "/usr/bin/pwsh" if c == "pwsh" else "/usr/bin/" + c), \
             patch.object(vs.subprocess, "run", side_effect=fake_run):
            vs._run_tts_engine(engine, tmp_path / f"{engine}.txt", tmp_path / f"{engine}.wav", sample, None)
        assert captured, engine
        head = captured[0][0]
        if engine == "say":
            assert head == "say"
        elif engine == "sapi":
            assert "powershell" in head.lower() or "pwsh" in head.lower()
        else:
            assert "espeak" in head


def test_cue_alignment_and_zero_semicolons() -> None:
    """Verify proportional cue splitting hits exact end timestamp and new modules have zero semicolons."""
    cues = split_aligned_cues("First sentence has five words. Second sentence is slightly longer than the first.", 10.0, 8.345)
    assert len(cues) == 2
    assert cues[0][0] == pytest.approx(10.0)
    assert cues[-1][1] == pytest.approx(18.345)
    assert vtt_timestamp(61.5) == "00:01:01.500"

    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src/zephylo/renderers/multimodal_core.py",
        repo_root / "src/zephylo/renderers/poster_html.py",
        repo_root / "src/zephylo/renderers/web_html.py",
        repo_root / "src/zephylo/renderers/video_synth.py",
        repo_root / "src/zephylo/evaluation/multimodal_eval.py",
    ]
    for path in targets:
        tokens = tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
        assert not any(tok.type == tokenize.OP and tok.string == ";" for tok in tokens), f"Semicolon in {path}"
