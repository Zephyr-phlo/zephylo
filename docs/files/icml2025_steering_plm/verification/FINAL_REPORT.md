# Final audit summary

All four requested modalities were produced and inspected. The package is offline.

## Acceptance metrics

- 12 slides: 1280 × 720, each with official CLI blockers = 0.
- Poster: 2000 × 1415 design canvas; 4000 × 2830 PNG; 400 prose words; column bottom delta = 0 px; footer gap = 25 px; blockers = 0.
- Web: 1440 × 1000 and 390 × 844, Executive and Audit states; 4 official observations; blockers = 0.
- Video: H.264/AAC, 1920 × 1080, 30 fps; actual container duration 258.221354 s; entire video decoded successfully.
- Single-file portal: embedded slide navigation, web Audit toggle and video metadata tested; zero JavaScript errors and zero external network requests.

## Main quantitative anchors

| Setting | Original / before | Comparison | Steering / ASPO |
|---|---:|---:|---:|
| ESM2 generation temperature (°C) | 56.48 (12.04) | Fine-tuning 63.56 (14.87) | 82.20 (12.92) |
| ESM3 generation solubility | 0.257 (0.177) | Fine-tuning 0.318 (0.215) | 0.582 (0.264) |
| ESM3 hard temperature (°C) | 46.38 (3.11) | AdaLead 55.16 (9.29) | 86.43 (9.02) |
| ESM3 hard solubility | 0.085 (0.011) | AdaLead **0.530 (0.283)** | 0.397 (0.247) |
| ESM2 hard GFP log brightness | 1.325 (0.279) | GWG 1.510 (0.545) | 3.907 (0.247) |
| ESM2 hard GFP diversity | 0.560 (0.002) | GWG 0.568 (0.004) | 0.406 (0.006) |

All values are source-reported mean (standard deviation), using predictors for property fitness. Full tables and their other metrics remain in narrative/tables_verbatim.md. Default contrast sets contain 100 positive and 100 negative proteins, alpha = 1, and generation uses 1000 sequences per method. Thermostability optimization uses R=8,T=4; solubility/GFP use R=4,T=2.

## Limits

No secondary-structure, perplexity or success-rate observations exist in the supplied paper. Those requested charts were explicitly marked unreported. The supplied source identifies an arXiv v2 manuscript; ICML acceptance is not established. The EpisodeTrace is an evidence-rich extension, without invented native RSI quiz/fidelity scores.
