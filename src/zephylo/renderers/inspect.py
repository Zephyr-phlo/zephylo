"""Zephylo v3 Stage 4: Pixel-level render-inspect-repair loop (DeepPresenter-inspired).

Renders each slide HTML to PNG via headless Chromium, checks deterministic spatial overflow
(SpatialEngine), sends rendered slide PNGs to the VLM (`codex exec -i`) to detect real
perceptual defects (font_too_small, image_squeezed, legend_unreadable, bottom_whitespace,
text_overflow), applies targeted per-slide layout parameter fixes, re-renders, and logs
everything into `inspect_trace.json` (max 2 rounds, never introducing new overflow).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from zephylo.contracts.outline_v3 import OutlineV3
from zephylo.pipeline.v3 import render as R
from zephylo.pipeline.v3.codex import call_codex_json

DEFECT_TYPES = {
    "font_too_small",
    "image_squeezed",
    "legend_unreadable",
    "bottom_whitespace",
    "text_overflow",
}


def _screenshot_slides(slide_paths: list[Path], shot_dir: Path) -> dict[int, Path]:
    shot_dir.mkdir(parents=True, exist_ok=True)
    shots: dict[int, Path] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": R.SLIDE_W, "height": R.SLIDE_H})
            for idx, html_path in enumerate(slide_paths, start=1):
                if not html_path.is_file():
                    continue
                out_png = shot_dir / f"slide_{idx:02d}.png"
                page.goto(html_path.resolve().as_uri(), wait_until="load")
                page.wait_for_timeout(120)
                page.screenshot(path=str(out_png))
                shots[idx] = out_png
        finally:
            browser.close()
    return shots


def _inspect_slide_batch(
    batch: list[tuple[int, Path]],
    *,
    log: list[dict[str, Any]] | None = None,
    round_idx: int = 1,
) -> list[dict[str, Any]]:
    """Send 1..4 slide PNGs in one VLM call and return structured defects."""
    if not batch:
        return []
    slide_nums = [n for n, _ in batch]
    prompt = (
        f"You are inspecting {len(batch)} rendered 1280x720 conference slides in order: slide numbers {slide_nums}.\n"
        "Look at the ACTUAL pixels (as if sitting at the back of a lecture hall) and report ONLY real, concrete visual defects:\n"
        "- font_too_small: body bullets or title too small to read from back row\n"
        "- image_squeezed: figure/table squashed too narrow or too short to read labels\n"
        "- legend_unreadable: axis labels / table cells / diagram text unreadable\n"
        "- bottom_whitespace: large awkward empty gap (>25% height) at bottom of slide\n"
        "- text_overflow: text clipped, overlapping footer, or colliding with figure\n"
        "If a slide looks clean and well-balanced, omit it from `defects`.\n"
        "For each defect choose ONE concrete action from: "
        "increase_font | shrink_font | expand_image | switch_stack_layout | switch_split_layout.\n"
        "Return ONLY valid JSON: {\"defects\": [{\"slide_number\": 2, \"defect_type\": \"image_squeezed\", "
        "\"location\": \"right figure\", \"action\": \"switch_stack_layout\", \"note\": \"wide table needs full width\"}]}"
    )
    raw = call_codex_json(
        prompt,
        images=[p for _, p in batch],
        log=log,
        stage=f"inspect_slides_r{round_idx}",
        timeout=180,
        retries=1,
    )
    items = (raw or {}).get("defects") if isinstance(raw, dict) else []
    out: list[dict[str, Any]] = []
    valid_nums = set(slide_nums)
    for d in items or []:
        if not isinstance(d, dict):
            continue
        try:
            sn = int(d.get("slide_number", 0))
        except (TypeError, ValueError):
            continue
        if sn not in valid_nums:
            continue
        dtype = str(d.get("defect_type", "")).strip().lower()
        if dtype not in DEFECT_TYPES:
            dtype = "image_squeezed"
        out.append({
            "slide_number": sn,
            "defect_type": dtype,
            "location": str(d.get("location", "canvas"))[:80],
            "action": str(d.get("action", "expand_image"))[:40],
            "note": str(d.get("note", ""))[:180],
        })
    return out


def _apply_action(cur: dict[str, Any], action: str, has_exhibits: bool) -> dict[str, Any]:
    nxt = {**R.DEFAULT_PARAMS, **cur}
    if action == "increase_font":
        nxt["font_scale"] = round(min(1.22, float(nxt["font_scale"]) + 0.10), 2)
    elif action == "shrink_font":
        nxt["font_scale"] = round(max(0.80, float(nxt["font_scale"]) - 0.10), 2)
    elif action == "expand_image" and has_exhibits:
        nxt["img_ratio"] = round(min(0.68, float(nxt["img_ratio"]) + 0.08), 2)
    elif action == "switch_stack_layout" and has_exhibits:
        nxt["layout"] = "stack"
    elif action == "switch_split_layout" and has_exhibits:
        nxt["layout"] = "split"
        nxt["img_ratio"] = round(min(0.64, max(0.56, float(nxt["img_ratio"]))), 2)
    return nxt


def inspect_and_fix_slides(
    outline: OutlineV3,
    paper: dict[str, Any],
    out: Path,
    *,
    max_rounds: int = 2,
    log: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run up to `max_rounds` of screenshot -> SpatialEngine + VLM inspect -> targeted repair."""
    slides_dir = out / "slides"
    slide_paths = sorted(slides_dir.glob("slide_*.html"))
    params_file = slides_dir / "layout_params.json"
    params: dict[int, dict[str, Any]] = {}
    if params_file.is_file():
        try:
            params = {int(k): v for k, v in json.loads(params_file.read_text(encoding="utf-8")).items()}
        except Exception:
            params = {}

    rounds_trace: list[dict[str, Any]] = []
    final_defects: list[dict[str, Any]] = []
    final_overflow = 0

    for r_idx in range(1, max_rounds + 1):
        shot_dir = slides_dir / "screenshots" / f"round_{r_idx}"
        shots = _screenshot_slides(slide_paths, shot_dir)
        blockers_before = R.spatial_blockers(slide_paths)
        overflow_before = sum(blockers_before.values())

        # Batch 4 slides per VLM call for speed & low cost
        shot_items = sorted(shots.items())
        defects: list[dict[str, Any]] = []
        for i in range(0, len(shot_items), 4):
            defects.extend(_inspect_slide_batch(shot_items[i : i + 4], log=log, round_idx=r_idx))

        # Add deterministic spatial overflow defects if SpatialEngine caught any
        for p_idx, sp in enumerate(slide_paths, start=1):
            if blockers_before.get(sp.name, 0) > 0:
                defects.append({
                    "slide_number": p_idx,
                    "defect_type": "text_overflow",
                    "location": "spatial_engine",
                    "action": "shrink_font",
                    "note": f"SpatialEngine reported {blockers_before[sp.name]} overflow blockers",
                })

        final_defects = defects
        final_overflow = overflow_before

        applied: list[dict[str, Any]] = []
        if defects and r_idx <= max_rounds:
            by_slide: dict[int, list[dict[str, Any]]] = {}
            for d in defects:
                by_slide.setdefault(d["slide_number"], []).append(d)

            for sn, s_defects in sorted(by_slide.items()):
                if not 1 <= sn <= len(outline.slides):
                    continue
                old_p = dict(params.get(sn, R.DEFAULT_PARAMS))
                cand_p = dict(old_p)
                has_ex = bool(outline.slides[sn - 1].exhibits)
                for d in s_defects:
                    cand_p = _apply_action(cand_p, d["action"], has_ex)
                if cand_p == old_p:
                    continue
                params[sn] = cand_p
                R.render_slides(outline, paper, out, params=params, only={sn})
                # Guard: never allow a VLM repair to introduce a new SpatialEngine blocker
                sp = slides_dir / f"slide_{sn:02d}.html"
                new_b = R.spatial_blockers([sp]).get(sp.name, 0)
                if new_b > blockers_before.get(sp.name, 0):
                    params[sn] = old_p
                    R.render_slides(outline, paper, out, params=params, only={sn})
                    applied.append({"slide_number": sn, "accepted": False, "reason": "rolled_back_new_overflow"})
                else:
                    applied.append({"slide_number": sn, "accepted": True, "before": old_p, "after": cand_p})

        rounds_trace.append({
            "round": r_idx,
            "screenshots": {str(k): str(v) for k, v in shots.items()},
            "overflow_blockers": overflow_before,
            "defect_count": len(defects),
            "defects": defects,
            "repairs_applied": applied,
        })
        if not defects or not any(a.get("accepted") for a in applied):
            break

    # Final verification screenshot & overflow check after last repair
    final_shots = _screenshot_slides(slide_paths, slides_dir / "screenshots" / "final")
    final_blockers = R.spatial_blockers(slide_paths)
    final_overflow = sum(final_blockers.values())
    # Re-inspect only slides that were modified in the last round to measure true post-fix defect count
    if rounds_trace and any(a.get("accepted") for a in rounds_trace[-1]["repairs_applied"]):
        fixed_nums = [a["slide_number"] for a in rounds_trace[-1]["repairs_applied"] if a.get("accepted")]
        post_defects = _inspect_slide_batch([(n, final_shots[n]) for n in fixed_nums if n in final_shots], log=log, round_idx=99)
        final_defect_count = len(post_defects) + final_overflow
    else:
        final_defect_count = len(final_defects)

    trace = {
        "max_rounds": max_rounds,
        "rounds_executed": len(rounds_trace),
        "rounds": rounds_trace,
        "final_screenshots": {str(k): str(v) for k, v in final_shots.items()},
        "final_defect_count": final_defect_count,
        "final_overflow": final_overflow,
    }
    (out / "inspect_trace.json").write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
    return trace


def inspect_poster(
    outline: OutlineV3,
    paper: dict[str, Any],
    out: Path,
    *,
    log: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run exemplar-calibrated VLM inspection on the rendered 4K A0 poster PNG."""
    png = out / "poster/poster_4k.png"
    if not png.is_file():
        return {"skipped": True, "defect_count": 0, "defects": []}

    exemplar_meta: dict[str, Any] = {}
    em_file = out / "poster/exemplar_match.json"
    if em_file.is_file():
        try:
            exemplar_meta = json.loads(em_file.read_text(encoding="utf-8"))
        except Exception:
            exemplar_meta = {}

    images = [png]
    ref_note = ""
    crops = exemplar_meta.get("reference_crops") or {}
    ref_crop = crops.get("03_method_architecture") or crops.get("04_experiments_results") or next(iter(crops.values()), "")
    if ref_crop and Path(ref_crop).is_file():
        images.append(Path(ref_crop))
        ref_note = (
            f"\nImage 2 is a real {exemplar_meta.get('conference', 'top-venue')} {exemplar_meta.get('year', '')} "
            f"reference section crop ({exemplar_meta.get('exemplar_id', '')}). Calibrate your visual density, "
            "figure prominence, and typography judgement against that real conference standard."
        )

    prompt = (
        "Image 1 is our rendered A0 academic poster PNG. Inspect it for real perceptual defects:\n"
        "- font_too_small | image_squeezed | legend_unreadable | bottom_whitespace | text_overflow"
        f"{ref_note}\n"
        "Return ONLY valid JSON: {\"overall_score\": 0-100, \"defects\": [{\"defect_type\": \"...\", "
        "\"location\": \"panel 01..06 or banner\", \"note\": \"...\"}], \"summary_zh\": \"1 concise Chinese sentence\"}"
    )
    raw = call_codex_json(prompt, images=images, log=log, stage="inspect_poster", timeout=150, retries=1)
    result = {
        "png": str(png),
        "exemplar_id": exemplar_meta.get("exemplar_id", ""),
        "conference": exemplar_meta.get("conference", ""),
        "overall_score": (raw or {}).get("overall_score"),
        "defect_count": len((raw or {}).get("defects") or []),
        "defects": (raw or {}).get("defects") or [],
        "summary_zh": (raw or {}).get("summary_zh", ""),
    }
    (out / "poster/poster_inspect.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
