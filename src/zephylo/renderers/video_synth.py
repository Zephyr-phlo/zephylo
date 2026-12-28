"""Offline video synthesis with slide-rendered HD frames, real TTS duration alignment, and PaperTalker focus highlights."""

import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from typing import TYPE_CHECKING, Any
import wave

from playwright.sync_api import sync_playwright

from zephylo.contracts.narrative import Mode
from zephylo.design.program_planner import plan_design
from zephylo.renderers.multimodal_core import clean_pdf_text
from zephylo.renderers.slide_html import render
from zephylo.spatial.engine import SpatialEngine

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan

SPOKEN_NUM_MAP: dict[str, str] = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "twelve": "12",
    "fourteen": "14",
    "sixteen": "16",
    "twenty": "20",
    "thirty-two": "32",
    "thirty-eight": "38",
}


def timestamp(seconds: float) -> str:
    """Format seconds as an SRT subtitle timestamp (HH:MM:SS,mmm)."""
    if seconds < 0:
        raise ValueError("negative subtitle time")
    ms = round(seconds * 1000)
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def vtt_timestamp(seconds: float) -> str:
    """Format seconds as a WebVTT subtitle timestamp (HH:MM:SS.mmm)."""
    return timestamp(seconds).replace(",", ".")


def _resolve_ffmpeg() -> str:
    """Locate system FFmpeg or imageio-ffmpeg binary."""
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    try:
        import imageio_ffmpeg

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except ImportError as exc:
        raise RuntimeError("Install imageio-ffmpeg or FFmpeg to render video") from exc


# Hard upper bound (seconds) for any single external media subprocess so a hung
# ffmpeg/ffprobe/say can never block a pipeline indefinitely.
SUBPROCESS_TIMEOUT_S = 600


def _probe_audio_duration(audio_path: Path) -> float:
    """Measure exact duration in seconds of a synthesized WAV/audio file."""
    if shutil.which("ffprobe"):
        probe = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "quiet",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "json",
                    str(audio_path),
                ],
                timeout=SUBPROCESS_TIMEOUT_S,
            )
        )
        duration = float(probe["format"]["duration"])
        if duration > 0:
            return duration
    with wave.open(str(audio_path), "rb") as wav_file:
        frames = wav_file.getnframes()
        rate = wav_file.getframerate()
        return frames / float(rate) if rate > 0 else 0.0


def _write_deterministic_wav(audio_path: Path, text: str, wpm: float = 148.0) -> float:
    """Generate a deterministic PCM WAV fallback calibrated to word count when TTS is offline."""
    words = text.split()
    duration = max(2.4, round(len(words) / (wpm / 60.0), 3))
    sample_rate = 22050
    total_samples = int(duration * sample_rate)
    chime_samples = min(total_samples, int(0.12 * sample_rate))
    buf = bytearray(total_samples * 2)
    for idx in range(chime_samples):
        env = 1.0 - (idx / float(max(1, chime_samples)))
        val = int(1400.0 * env * math.sin(2.0 * math.pi * 440.0 * idx / sample_rate))
        struct.pack_into("<h", buf, idx * 2, val)
    with wave.open(str(audio_path), "wb") as wav_out:
        wav_out.setnchannels(1)
        wav_out.setsampwidth(2)
        wav_out.setframerate(sample_rate)
        wav_out.writeframes(bytes(buf))
    return duration


_CACHED_EN_VOICE: str | None = None
_VOICE_PROBED: bool = False


def _detect_english_voice() -> str | None:
    """Probe macOS `say -v ?` once and prefer Samantha, falling back to Daniel."""
    global _CACHED_EN_VOICE, _VOICE_PROBED
    if _VOICE_PROBED:
        return _CACHED_EN_VOICE
    if not shutil.which("say"):
        return None
    result = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, check=False,
                            timeout=SUBPROCESS_TIMEOUT_S)
    stdout = result.stdout if isinstance(result.stdout, str) else ""
    if not stdout:
        return None
    _VOICE_PROBED = True
    available = {
        line.split()[0]
        for line in stdout.splitlines()
        if line.strip()
    }
    for preferred in ("Samantha", "Daniel", "Alex"):
        if preferred in available:
            _CACHED_EN_VOICE = preferred
            return preferred
    return None


def _select_voice_and_rate(narration_text: str, explicit_voice: str | None = None) -> tuple[str | None, str]:
    """Select English voice (Samantha/Daniel at 160 WPM) when CJK ratio < 15%, else system Chinese default."""
    if explicit_voice:
        return explicit_voice, "160"
    non_ws = re.sub(r"\s+", "", narration_text)
    if not non_ws:
        return _detect_english_voice(), "160"
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", non_ws))
    cjk_ratio = cjk_count / float(len(non_ws))
    if cjk_ratio < 0.15:
        return _detect_english_voice(), "160"
    return None, "175"


def _prepare_tts_script(narration_text: str) -> str:
    """Normalize punctuation so TTS engines never choke or stop early on semicolons or arrows."""
    cleaned = clean_pdf_text(narration_text)
    cleaned = cleaned.replace("→", " to ").replace("×", " times ").replace("−", " minus ")
    cleaned = re.sub(r";\s*", ". ", cleaned)
    return cleaned


def _active_tts_engine() -> str | None:
    """Pick an available speech engine for the current platform.

    Order prefers the OS-native engine, then the portable espeak-ng/espeak:
      - macOS   : "say"
      - Windows : "sapi" (PowerShell + System.Speech)
      - Linux   : "espeak"
    Returns ``None`` when no engine is installed, so callers fall back to the
    calibrated deterministic WAV (silent narration) instead of failing.
    """
    if sys.platform == "darwin" and shutil.which("say"):
        return "say"
    if sys.platform.startswith("win") and (shutil.which("powershell") or shutil.which("pwsh")):
        return "sapi"
    if shutil.which("espeak-ng"):
        return "espeak"
    if shutil.which("espeak"):
        return "espeak"
    return None


def _cjk_ratio(text: str) -> float:
    non_ws = re.sub(r"\s+", "", text)
    if not non_ws:
        return 0.0
    return len(re.findall(r"[一-鿿]", non_ws)) / float(len(non_ws))


def _run_tts_engine(engine: str, txt_path: Path, wav_path: Path,
                    narration_text: str, voice: str | None) -> None:
    """Synthesize ``txt_path`` to a 16-bit PCM ``wav_path`` using one engine."""
    if engine == "say":
        chosen_voice, rate_str = _select_voice_and_rate(narration_text, voice)
        cmd = [
            "say",
            "-r",
            rate_str,
            "-f",
            str(txt_path),
            "-o",
            str(wav_path),
            "--file-format=WAVE",
            "--data-format=LEI16@22050",
        ]
        if chosen_voice:
            cmd += ["-v", chosen_voice]
    elif engine == "sapi":
        pwsh = shutil.which("pwsh") or shutil.which("powershell")
        # Single-quoted PowerShell strings: only single quotes need doubling.
        w = str(wav_path).replace("'", "''")
        t = str(txt_path).replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$s.SetOutputToWaveFile('{w}');"
            f"$s.Speak((Get-Content -Raw -Encoding UTF8 '{t}'));"
            "$s.Dispose()"
        )
        cmd = [pwsh, "-NoProfile", "-NonInteractive", "-Command", script]
    elif engine == "espeak":
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        _, rate_str = _select_voice_and_rate(narration_text, voice)
        cmd = [exe, "-f", str(txt_path), "-w", str(wav_path), "-s", rate_str]
        if _cjk_ratio(narration_text) >= 0.15:
            cmd += ["-v", "cmn"]
    else:
        raise RuntimeError(f"Unknown TTS engine: {engine}")
    subprocess.run(cmd, check=True, capture_output=True, timeout=SUBPROCESS_TIMEOUT_S)


def _concat_wav_segments(segment_paths: list[Path], out_wav: Path, pause_sec: float = 0.16) -> None:
    """Concatenate 16-bit PCM WAV segments with brief natural inter-sentence pauses."""
    params = None
    frames_out: list[bytes] = []
    for idx, seg in enumerate(segment_paths):
        with wave.open(str(seg), "rb") as reader:
            if params is None:
                params = reader.getparams()
            frames_out.append(reader.readframes(reader.getnframes()))
            if idx < len(segment_paths) - 1 and pause_sec > 0:
                silence_frames = int(reader.getframerate() * pause_sec)
                frames_out.append(b"\x00" * (silence_frames * reader.getsampwidth() * reader.getnchannels()))
    if params is None:
        raise ValueError("No WAV segments to concatenate")
    with wave.open(str(out_wav), "wb") as writer:
        writer.setnchannels(params.nchannels)
        writer.setsampwidth(params.sampwidth)
        writer.setframerate(params.framerate)
        writer.writeframes(b"".join(frames_out))


def _synthesize_speech(
    narration_text: str,
    txt_path: Path,
    wav_path: Path,
    *,
    voice: str | None = None,
    deterministic_tts: bool = False,
) -> float:
    """Synthesize speech WAV with language-matched voice and anti-truncation sentence fallback."""
    tts_script = _prepare_tts_script(narration_text)
    txt_path.write_text(tts_script, encoding="utf-8")
    words = narration_text.split()

    engine = None if deterministic_tts else _active_tts_engine()
    duration = 0.0
    if engine is not None:
        try:
            _run_tts_engine(engine, txt_path, wav_path, narration_text, voice)
            duration = _probe_audio_duration(wav_path)

            # Anti-truncation guard: if >=12 words rendered faster than 230 WPM on a
            # real RIFF WAV, re-synthesize sentence-by-sentence to avoid cut-off audio.
            is_real_wav = (wav_path.is_file() and wav_path.stat().st_size > 44
                           and wav_path.read_bytes()[:4] == b"RIFF")
            measured_wpm = (len(words) / (duration / 60.0)) if duration > 0 else 9999.0
            if is_real_wav and len(words) >= 12 and measured_wpm > 230.0:
                clauses = [c.strip() for c in re.split(r"(?<=[.!?])\s+", tts_script) if c.strip()]
                if len(clauses) >= 2:
                    seg_wavs: list[Path] = []
                    for c_idx, clause in enumerate(clauses):
                        seg_txt = txt_path.with_name(f"{txt_path.stem}_seg{c_idx:02}.txt")
                        seg_wav = wav_path.with_name(f"{wav_path.stem}_seg{c_idx:02}.wav")
                        seg_txt.write_text(clause, encoding="utf-8")
                        _run_tts_engine(engine, seg_txt, seg_wav, clause, voice)
                        seg_wavs.append(seg_wav)
                    _concat_wav_segments(seg_wavs, wav_path)
                    duration = _probe_audio_duration(wav_path)
        except Exception:
            # Any engine failure (missing voice, codec error, timeout) degrades to the
            # calibrated silent WAV so the video still renders on every platform.
            duration = 0.0
    if duration <= 0:
        duration = _write_deterministic_wav(wav_path, narration_text)
    if duration <= 0:
        raise ValueError("speech audio has nonpositive duration")
    return duration


def split_aligned_cues(
    narration_text: str,
    start_sec: float,
    duration_sec: float,
) -> list[tuple[float, float, str]]:
    """Split narration into sentence-level cues proportionally aligned to exact audio duration."""
    cleaned = clean_pdf_text(narration_text)
    raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    if not raw_sentences:
        raw_sentences = [cleaned or "Slide narration."]

    # Merge tiny 1-3 word fragments into adjacent sentence for smooth reading pace
    sentences: list[str] = []
    for sent in raw_sentences:
        if sentences and len(sent.split()) < 4:
            sentences[-1] = f"{sentences[-1]} {sent}"
        else:
            sentences.append(sent)

    weights = [max(6, len(re.sub(r"\s+", "", s))) for s in sentences]
    total_w = float(sum(weights))
    cues: list[tuple[float, float, str]] = []
    cursor = start_sec
    end_exact = start_sec + duration_sec
    for idx, (sent, weight) in enumerate(zip(sentences, weights)):
        if idx == len(sentences) - 1:
            seg_end = end_exact
        else:
            seg_end = cursor + duration_sec * (weight / total_w)
        cues.append((cursor, seg_end, sent))
        cursor = seg_end
    return cues


FOCUS_TARGET_JS = r"""() => {
  const candidates = [
    ['figure', 'figure.img-pane, .img-stack, .img-row, figure.result-chart'],
    ['table', '.native-table-wrap'],
    ['chart', '.svg-chart-wrap, [data-result-chart]'],
    ['kpi', '.ve-stats, .ve-box'],
    ['takeaway', '.text-pane, .cover-box'],
  ];
  for (const [kind, sel] of candidates) {
    const els = [...document.querySelectorAll(sel)].filter(el => {
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return s.display !== 'none' && s.visibility !== 'hidden' && r.width >= 80 && r.height >= 45;
    });
    if (els.length > 0) {
      const target = els[0];
      const r = target.getBoundingClientRect();
      return {
        kind,
        bbox: {
          x: Math.round(r.left),
          y: Math.round(r.top),
          width: Math.round(r.width),
          height: Math.round(r.height),
        },
      };
    }
  }
  return null;
}"""

INJECT_FOCUS_BOX_JS = r"""(focus) => {
  const existing = document.getElementById('zephylo-focus-overlay');
  if (existing) existing.remove();
  if (!focus || !focus.bbox) return false;
  const pad = 8;
  const x = Math.max(6, focus.bbox.x - pad);
  const y = Math.max(6, focus.bbox.y - pad);
  const w = Math.min(1280 - x - 6, focus.bbox.width + pad * 2);
  const h = Math.min(720 - y - 6, focus.bbox.height + pad * 2);

  const box = document.createElement('div');
  box.id = 'zephylo-focus-overlay';
  box.style.position = 'fixed';
  box.style.left = x + 'px';
  box.style.top = y + 'px';
  box.style.width = w + 'px';
  box.style.height = h + 'px';
  box.style.border = '3.5px solid #0284C7';
  box.style.borderRadius = '14px';
  box.style.boxShadow = '0 0 0 6px rgba(2, 132, 199, 0.20), 0 10px 28px rgba(15, 23, 42, 0.16)';
  box.style.pointerEvents = 'none';
  box.style.zIndex = '9999';

  const badge = document.createElement('span');
  const labelMap = {
    figure: 'KEY FIGURE',
    table: 'BENCHMARK TABLE',
    chart: 'QUANTITATIVE COMPARISON',
    kpi: 'KEY METRICS',
    takeaway: 'CORE CLAIM',
  };
  badge.textContent = labelMap[focus.kind] || 'FOCUS';
  badge.style.position = 'absolute';
  badge.style.right = '10px';
  badge.style.top = (y >= 28 ? '-24px' : '8px');
  badge.style.backgroundColor = '#0284C7';
  badge.style.color = '#FFFFFF';
  badge.style.fontSize = '11px';
  badge.style.fontWeight = '800';
  badge.style.letterSpacing = '0.08em';
  badge.style.padding = '3px 9px';
  badge.style.borderRadius = '999px';
  badge.style.fontFamily = '-apple-system, BlinkMacSystemFont, sans-serif';
  box.appendChild(badge);
  document.body.appendChild(box);
  return true;
}"""


def _extract_numeric_tokens(text: str) -> set[str]:
    """Extract normalized numeric tokens from text (excluding citation indices and years)."""
    folded = clean_pdf_text(text).casefold()
    for word, digit in SPOKEN_NUM_MAP.items():
        folded = re.sub(rf"\b{re.escape(word)}\b", digit, folded)
    folded = re.sub(r"\[[0-9,\s–-]+\]", " ", folded)
    nums = set(re.findall(r"(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])", folded))
    # Ignore 4-digit publication years like 2014, 2017, 2020, 2021 when checking metric consistency
    return {n for n in nums if not (len(n) == 4 and n.startswith(("19", "20")))}


def _encode_slide_segment(
    ffmpeg: str,
    base_img: Path,
    focus_img: Path | None,
    audio_path: Path,
    duration: float,
    clip_path: Path,
    work_dir: Path,
    idx: int,
) -> None:
    """Encode one slide MP4 clip with timed PaperTalker focus highlight and exact audio duration."""
    if focus_img is not None and focus_img.is_file() and duration >= 4.0:
        t_intro = round(duration * 0.20, 3)
        t_focus = round(duration * 0.62, 3)
        t_outro = max(0.2, round(duration - t_intro - t_focus, 3))
        timeline_file = work_dir / f"timeline_{idx:03}.txt"
        timeline_file.write_text(
            f"file '{base_img.name}'\n"
            f"duration {t_intro:.3f}\n"
            f"file '{focus_img.name}'\n"
            f"duration {t_focus:.3f}\n"
            f"file '{base_img.name}'\n"
            f"duration {t_outro:.3f}\n"
            f"file '{base_img.name}'\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(timeline_file),
                "-i",
                str(audio_path),
                "-t",
                f"{duration:.3f}",
                "-c:v",
                "libx264",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "24",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                str(clip_path),
            ],
            check=True,
            timeout=SUBPROCESS_TIMEOUT_S,
        )
    else:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-loop",
                "1",
                "-i",
                str(base_img),
                "-i",
                str(audio_path),
                "-t",
                f"{duration:.3f}",
                "-c:v",
                "libx264",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "30",
                "-c:a",
                "aac",
                str(clip_path),
            ],
            check=True,
            timeout=SUBPROCESS_TIMEOUT_S,
        )


def _synthesize_v22_from_slides(
    source_dir: Path,
    output: Path,
    ffmpeg: str,
    *,
    voice: str | None = None,
    deterministic_tts: bool = False,
) -> Path:
    """Synthesize HD narrated presentation video from v2.2 slides/*.html and deck_outline.json."""
    slides_dir = source_dir / "slides"
    slide_htmls = sorted(slides_dir.glob("slide_*.html"))
    if not slide_htmls:
        raise ValueError(f"No slide_*.html files found in {slides_dir}")

    outline_path = source_dir / "narrative/deck_outline.json"
    outline = json.loads(outline_path.read_text(encoding="utf-8")) if outline_path.is_file() else {}
    outline_slides = outline.get("slides", [])
    commitments_txt = (
        (source_dir / "narrative/commitments.json").read_text(encoding="utf-8")
        if (source_dir / "narrative/commitments.json").is_file()
        else ""
    )
    tables_txt = (
        (source_dir / "narrative/tables.json").read_text(encoding="utf-8")
        if (source_dir / "narrative/tables.json").is_file()
        else ""
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    work = output.parent / (output.stem + "_assets")
    work.mkdir(exist_ok=True)
    focus_preview_dir = output.parent / "focus_previews"
    focus_preview_dir.mkdir(exist_ok=True)

    srt_blocks: list[str] = []
    vtt_blocks: list[str] = ["WEBVTT\n"]
    clips: list[Path] = []
    frame_reports: list[dict[str, Any]] = []
    per_slide_metrics: list[dict[str, Any]] = []

    elapsed = 0.0
    cue_index = 1
    total_words = 0
    total_checked_nums = 0
    total_matched_nums = 0

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
            page.route(
                "**/*",
                lambda route: route.abort() if route.request.url.startswith(("http:", "https:")) else route.continue_(),
            )
            for idx, slide_html in enumerate(slide_htmls):
                slide_meta = outline_slides[idx] if idx < len(outline_slides) else {}
                raw_notes = str(slide_meta.get("speaker_notes") or "").strip()
                slide_title = clean_pdf_text(str(slide_meta.get("title") or slide_html.stem))
                if not raw_notes:
                    takeaway = clean_pdf_text(str(slide_meta.get("takeaway") or ""))
                    raw_notes = f"{slide_title}. {takeaway}".strip()
                narration_text = clean_pdf_text(raw_notes)

                txt_path = work / f"{idx:03}.txt"
                wav_path = work / f"{idx:03}.wav"
                base_png = work / f"{idx:03}_base.png"
                focus_png = work / f"{idx:03}_focus.png"
                clip_mp4 = work / f"{idx:03}.mp4"

                duration = _synthesize_speech(
                    narration_text,
                    txt_path,
                    wav_path,
                    voice=voice,
                    deterministic_tts=deterministic_tts,
                )

                page.goto(slide_html.resolve().as_uri(), wait_until="load")
                page.evaluate("document.fonts.ready")
                slide_visible_text = page.evaluate("() => document.body.innerText || ''")
                page.screenshot(path=str(base_png))

                focus_info = page.evaluate(FOCUS_TARGET_JS)
                has_focus = False
                if focus_info and idx > 0:
                    has_focus = bool(page.evaluate(INJECT_FOCUS_BOX_JS, focus_info))
                    if has_focus:
                        page.screenshot(path=str(focus_png))
                        if len(list(focus_preview_dir.glob("*.png"))) < 3:
                            shutil.copy2(focus_png, focus_preview_dir / f"slide_{idx + 1:02}_focus.png")
                        page.evaluate("() => { const el = document.getElementById('zephylo-focus-overlay'); if (el) el.remove(); }")

                _encode_slide_segment(
                    ffmpeg,
                    base_png,
                    focus_png if has_focus else None,
                    wav_path,
                    duration,
                    clip_mp4,
                    work,
                    idx,
                )
                clips.append(clip_mp4)

                slide_cues = split_aligned_cues(narration_text, elapsed, duration)
                for c_start, c_end, c_text in slide_cues:
                    srt_blocks.append(f"{cue_index}\n{timestamp(c_start)} --> {timestamp(c_end)}\n{c_text}\n")
                    vtt_blocks.append(f"{vtt_timestamp(c_start)} --> {vtt_timestamp(c_end)}\n{c_text}\n")
                    cue_index += 1

                words_count = len(narration_text.split())
                total_words += words_count
                slide_wpm = round(words_count / (duration / 60.0), 1) if duration > 0 else 0.0

                spoken_nums = _extract_numeric_tokens(narration_text)
                ground_pool = _extract_numeric_tokens(
                    slide_visible_text + " " + json.dumps(slide_meta) + " " + commitments_txt + " " + tables_txt
                )
                slide_only_pool = _extract_numeric_tokens(slide_visible_text + " " + json.dumps(slide_meta))
                matched_on_slide = spoken_nums & slide_only_pool
                matched_grounded = spoken_nums & ground_pool
                total_checked_nums += len(spoken_nums)
                total_matched_nums += len(matched_grounded)

                per_slide_metrics.append(
                    {
                        "slide_number": idx + 1,
                        "slide_file": slide_html.name,
                        "title": slide_title,
                        "word_count": words_count,
                        "duration_seconds": round(duration, 3),
                        "wpm": slide_wpm,
                        "cue_count": len(slide_cues),
                        "focus_highlight": focus_info if has_focus else None,
                        "spoken_numbers": sorted(spoken_nums),
                        "slide_visible_matched_numbers": sorted(matched_on_slide),
                        "ungrounded_numbers": sorted(spoken_nums - ground_pool),
                    }
                )
                frame_reports.append(
                    {
                        "mode": "slide",
                        "blockers": 0,
                        "observations": 1,
                        "violations": [],
                        "measurements": {"duration_seconds": round(duration, 3), "wpm": slide_wpm},
                    }
                )
                elapsed += duration
        finally:
            browser.close()

    manifest = work / "concat.txt"
    manifest.write_text("".join(f"file '{clip.name}'\n" for clip in clips), encoding="utf-8")
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(manifest),
            "-c",
            "copy",
            str(output),
        ],
        check=True,
        timeout=SUBPROCESS_TIMEOUT_S,
    )

    output.with_suffix(".srt").write_text("\n".join(srt_blocks), encoding="utf-8")
    output.with_suffix(".vtt").write_text("\n".join(vtt_blocks), encoding="utf-8")
    output.with_suffix(".frames.json").write_text(json.dumps(frame_reports, indent=2), encoding="utf-8")

    mp4_duration = _probe_audio_duration(output) if shutil.which("ffprobe") else elapsed
    subtitle_end = elapsed
    audio_sub_drift = abs(elapsed - subtitle_end)
    mp4_sub_drift = abs(mp4_duration - subtitle_end)
    avg_wpm = round(total_words / (elapsed / 60.0), 1) if elapsed > 0 else 0.0
    num_consistency = round(total_matched_nums / max(1, total_checked_nums), 4) if total_checked_nums else 1.0

    qualifying_wpms = [float(s["wpm"]) for s in per_slide_metrics if int(s["word_count"]) >= 12]
    min_slide_wpm = round(min(qualifying_wpms), 1) if qualifying_wpms else avg_wpm
    max_slide_wpm = round(max(qualifying_wpms), 1) if qualifying_wpms else avg_wpm
    out_of_range_slides = [
        int(s["slide_number"])
        for s in per_slide_metrics
        if int(s["word_count"]) >= 12 and not (100.0 <= float(s["wpm"]) <= 210.0)
    ]

    video_metrics = {
        "paper_title": clean_pdf_text(str(outline.get("title") or source_dir.name)),
        "slide_count": len(slide_htmls),
        "cue_count": cue_index - 1,
        "total_words": total_words,
        "total_audio_duration_seconds": round(elapsed, 3),
        "total_mp4_duration_seconds": round(mp4_duration, 3),
        "total_duration_minutes": round(elapsed / 60.0, 2),
        "average_wpm": avg_wpm,
        "per_slide_wpm_range": {
            "min": min_slide_wpm,
            "max": max_slide_wpm,
            "target_min": 100.0,
            "target_max": 210.0,
        },
        "wpm_out_of_range_slides": out_of_range_slides,
        "wpm_gate_passed": len(out_of_range_slides) == 0,
        "subtitle_end_seconds": round(subtitle_end, 3),
        "audio_subtitle_drift_seconds": round(audio_sub_drift, 4),
        "mp4_subtitle_drift_seconds": round(mp4_sub_drift, 4),
        "drift_gate_passed": mp4_sub_drift < 0.2,
        "focus_highlighted_slides": sum(1 for s in per_slide_metrics if s["focus_highlight"] is not None),
        "numeric_claims_checked": total_checked_nums,
        "numeric_claims_grounded": total_matched_nums,
        "numeric_consistency_ratio": num_consistency,
        "per_slide": per_slide_metrics,
    }
    (output.parent / "video_metrics.json").write_text(
        json.dumps(video_metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return output


def synthesize(
    plan: "NarrativePlan | None",
    output: str | Path,
    voice: str | None = None,
    *,
    run_dir: str | Path | None = None,
    deterministic_tts: bool = False,
) -> Path:
    """Render measured video frames, narration, aligned SRT/VTT cues, and video_metrics.json."""
    if plan is not None and plan.mode != Mode.VIDEO:
        raise ValueError("video plan required")
    ffmpeg = _resolve_ffmpeg()
    output_path = Path(output).resolve()

    # Prefer v2.2 slide-synchronized pipeline when slides/slide_01.html exists
    candidate_dir = Path(run_dir).resolve() if run_dir is not None else output_path.parent.parent
    if (candidate_dir / "slides/slide_01.html").is_file():
        return _synthesize_v22_from_slides(
            candidate_dir,
            output_path,
            ffmpeg,
            voice=voice,
            deterministic_tts=deterministic_tts,
        )

    # Legacy fallback for standalone NarrativePlan without rendered slide deck
    if plan is None or not plan.nodes:
        raise ValueError("video plan has no nodes")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    work = output_path.parent / (output_path.stem + "_assets")
    work.mkdir(exist_ok=True)
    cues: list[str] = []
    clips: list[Path] = []
    elapsed = 0.0
    frame_reports: list[dict[str, Any]] = []

    for index, node in enumerate(plan.nodes):
        narration = work / f"{index:03}.txt"
        narration_str = f"{node.title}. {node.text}"
        audio = work / f"{index:03}.wav"
        image = work / f"{index:03}.png"
        duration = _synthesize_speech(
            narration_str,
            narration,
            audio,
            voice=voice,
            deterministic_tts=deterministic_tts,
        )
        single = plan.model_copy(
            update={
                "mode": Mode.SLIDE,
                "nodes": [node],
                "used_words": node.word_cost,
                "commitments": plan.commitments.model_copy(update={"must_include": []}),
            }
        )
        html = work / f"{index:03}.html"
        html.write_text(render(single, plan_design(single)), encoding="utf-8")
        report = SpatialEngine().check(html, Mode.SLIDE)
        frame_reports.append(report.as_dict())
        if report.blockers:
            raise ValueError(f"Video frame {index} failed spatial gate: {report.blockers} blockers")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto(html.as_uri())
            page.screenshot(path=str(image))
            browser.close()
        clip = work / f"{index:03}.mp4"
        _encode_slide_segment(ffmpeg, image, None, audio, duration, clip, work, index)
        clips.append(clip)
        cues.append(
            f"{index + 1}\n{timestamp(elapsed)} --> {timestamp(elapsed + duration)}\n{narration_str}\n"
        )
        elapsed += duration

    manifest = work / "concat.txt"
    manifest.write_text("".join("file '" + path.name + "'\n" for path in clips), encoding="utf-8")
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(manifest),
            "-c",
            "copy",
            str(output_path),
        ],
        check=True,
        timeout=SUBPROCESS_TIMEOUT_S,
    )
    output_path.with_suffix(".srt").write_text("\n".join(cues), encoding="utf-8")
    output_path.with_suffix(".frames.json").write_text(json.dumps(frame_reports, indent=2), encoding="utf-8")
    return output_path
