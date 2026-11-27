"""Offline video synthesis with macOS say, FFmpeg, and aligned SRT cues."""

from typing import TYPE_CHECKING
import json
import wave
import shutil
import subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
from zephylo.contracts.narrative import Mode
from zephylo.design.program_planner import plan_design
from zephylo.renderers.slide_html import render
from zephylo.spatial.engine import SpatialEngine

if TYPE_CHECKING:
    from zephylo.contracts.narrative import NarrativePlan


def timestamp(seconds: float) -> str:
    """Format seconds as a subtitle timestamp."""
    if seconds < 0:
        raise ValueError("negative subtitle time")
    ms = round(seconds * 1000)
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def synthesize(plan: "NarrativePlan", output: str | Path, voice: str | None = None) -> Path:
    """Render measured video frames, narration, and subtitle artifacts."""
    if plan.mode != Mode.VIDEO:
        raise ValueError("video plan required")
    ffmpeg = "ffmpeg" if shutil.which("ffmpeg") else None
    if not ffmpeg:
        try:
            import imageio_ffmpeg

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError as exc:
            raise RuntimeError("Install imageio-ffmpeg or FFmpeg to render video") from exc
    if not shutil.which("say"):
        raise RuntimeError("Narrated video currently requires macOS say")
    if not plan.nodes:
        raise ValueError("video plan has no nodes")
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    work = output.parent / (output.stem + "_assets")
    work.mkdir(exist_ok=True)
    cues, clips, elapsed = [], [], 0.0
    frame_reports = []
    for index, node in enumerate(plan.nodes):
        narration = work / f"{index:03}.txt"
        narration.write_text(node.title + ". " + node.text, encoding="utf-8")
        audio, image = work / f"{index:03}.wav", work / f"{index:03}.png"
        command = [
            "say",
            "-f",
            str(narration),
            "-o",
            str(audio),
            "--file-format=WAVE",
            "--data-format=LEI16@22050",
        ]
        if voice:
            command += ["-v", voice]
        subprocess.run(command, check=True, capture_output=True)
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
                        str(audio),
                    ]
                )
            )
            duration = float(probe["format"]["duration"])
        else:
            with wave.open(str(audio), "rb") as wav:
                duration = wav.getnframes() / wav.getframerate()
        if duration <= 0:
            raise ValueError("speech audio has nonpositive duration")
        single = plan.model_copy(
            update={
                "mode": Mode.SLIDE,
                "nodes": [node],
                "used_words": node.word_cost,
                "commitments": plan.commitments.model_copy(update={"must_include": []}),
            }
        )
        html = work / f"{index:03}.html"
        html.write_text(render(single, plan_design(single)))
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
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-loop",
                "1",
                "-i",
                str(image),
                "-i",
                str(audio),
                "-t",
                str(duration),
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
                str(clip),
            ],
            check=True,
        )
        clips.append(clip)
        cues.append(
            f"{index+1}\n{timestamp(elapsed)} --> {timestamp(elapsed+duration)}\n"
            f"{node.title}. {node.text}\n"
        )
        elapsed += duration
    manifest = work / "concat.txt"
    manifest.write_text("".join("file '" + path.name + "'\n" for path in clips))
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
    )
    output.with_suffix(".srt").write_text("\n".join(cues), encoding="utf-8")
    output.with_suffix(".frames.json").write_text(json.dumps(frame_reports, indent=2))
    return output
