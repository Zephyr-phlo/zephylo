# Zephylo · Steering Protein Language Models

Open **showcase.html**: the single-file offline portal embeds the 12-slide HTML deck, 4K poster, fully interactive research page, and narrated MP4. It can be copied by itself. No CDN, external fonts, or network services are needed.

## Deliverables

- `slides/index.html`: 12-slide viewer; arrow-key navigation. Native 1280 × 720 HTML/CSS/SVG slides, publication tables, and original paper figures.
- `slides/slides_sheet.png`: 3-column visual overview; individual PNGs under `slides/png/`.
- `poster/poster.html`: 2000 × 1415 design canvas, 27:41:32 columns, 400-word nucleus prose.
- `poster/poster_4k.png`: 4000 × 2830 PNG.
- `poster/poster_A0.pdf`: actual 1189 × 841 mm landscape PDF. The HTML/PNG canvas ratio approximates ISO A0; full artwork is preserved when fitted.
- `web/index.html`: responsive 1440/390 px research site. Reviewer Audit opens satellites; Executive Read closes them. Figure dialogs, property chart tabs, native benchmark filtering.
- `video/presentation.mp4`: 1920 × 1080, H.264/AAC, 30 fps; 258.22 s container duration. Samantha, 182 words/minute; 12 measured speech segments.
- `video/presentation.srt`: sentence-level captions. Sentence timing is proportional within each measured speech segment, not forced alignment.
- `video/storyboard.json`, `video/video_sheet.png`: timing, oral scripts, actual MP4 frame contact sheet.
- `narrative/`: main-body Markdown, commitments, connected strict UnifiedNarrativeIR, numeric anchors, exact table extractions, official plans and per-frame pagination contracts.
- `figures/`: all four main-body figures, rendered at 4× PDF resolution; crop/page provenance in `manifest.json`.
- `episode_trace.json`: final CLI metrics, repair history, outputs and hashes, limitations and visual review.
- `verification/`: raw CLI JSON, transactional repair steps, complete video decode log and interaction checks.

## Final verified geometry

| Modality | Official CLI observations | Blockers | Additional metrics |
|---|---:|---:|---|
| Slides | 12, one per slide | 0 each | 1280 × 720 |
| Poster | 1 | 0 | Column bottom delta 0 px; footer gap 25 px |
| Web | 4 | 0 | 1440 × 1000 and 390 × 844, executive and audit |

The poster was repaired using Zephylo `RepairController` and unique-fragment `AtomicEdit` operations. Positive blocker deltas were rolled back and are retained in the repair history. Final reports were rerun through the public `zephylo spatial` CLI. The narrative was validated with the official planner. Its slide/video word capacity is per canvas, so those modalities are planned as 12 segments; the CLI does not directly produce a bespoke multi-slide deck from a single whole-paper plan.

The extended episode trace does not fabricate quiz/fidelity scores. Zephylo's native RSI `EpisodeTrace` requires those externally supplied scores; no native RSI ranking is claimed here. Geometry passing is separate from scientific validity and publication acceptance.

## Scientific boundaries

The supplied PDF identifies **arXiv:2509.07983v2, 12 September 2025**. The task's ICML batch label is preserved in provenance, but conference acceptance is not established by this PDF. Outcomes are property-predictor estimates. The generated sequences are not established as experimentally validated. Secondary structure, perplexity, and a threshold-based steering success rate are unreported; no numerical charts were invented for them. Strong-steering sensitivity is shown using original figures rather than falsely precise digitization.

Hard solubility is a real exception: AdaLead 0.530 exceeds ESM3+ASPO 0.397. Hard GFP improves predicted fitness while ESM2+ASPO diversity drops to 0.406 from 0.560. Standard deviations describe sequence variability, not confidence intervals. The tables label a baseline GWG while the prose refers to GGS; the table label is retained.

## Rebuild and verify

Use the existing environments; no installation is required:

```sh
../../.venv/bin/python build.py
../../.venv/bin/python render.py
../paper2x/.venv/bin/python video/make_video.py
../../.venv/bin/python finalize.py
../../.venv/bin/python qa_portal.py
```

`build.py` replays the accepted final poster layout changes. Historical repairs remain evidence of the original run, not fresh measurements. `finalize.py` repeats all final public CLI checks, validates the complete MP4 decode and regenerates the self-contained portal; `qa_portal.py` verifies embedded interactions and marks the already performed visual review. New design changes require a fresh human/agent visual inspection.
