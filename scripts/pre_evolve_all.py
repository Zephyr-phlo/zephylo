#!/usr/bin/env python3
"""Reusable offline RSI Pre-Evolution workflow across registered Zephylo spaces.

Runs Train/Val batch evolution with Playwright spatial verification, closed-book
PaperQuiz judging, and Reference-Guided VLM aesthetic scoring across one or more
modalities, writing a unified summary report to benchmarks/runs/summary.json.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from zephylo.rsi.pre_evolver import pre_evolve_modality  # noqa: E402


def main() -> int:
    """Execute batch offline pre-evolution across requested modalities."""
    parser = argparse.ArgumentParser(
        description="Run Zephylo offline RSI pre-evolution workflow across modalities"
    )
    parser.add_argument(
        "--modalities",
        nargs="+",
        default=["poster", "slide"],
        choices=["poster", "slide", "web"],
    )
    parser.add_argument("--generations", type=int, default=2)
    parser.add_argument("--train-batch", type=int, default=2)
    parser.add_argument("--train-dir", type=Path, default=ROOT / "benchmarks/papers/train")
    parser.add_argument("--val-dir", type=Path, default=ROOT / "benchmarks/papers/val")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--no-commit", action="store_true")
    args = parser.parse_args()

    summary: dict[str, object] = {}
    for modality in args.modalities:
        report = pre_evolve_modality(
            modality,
            train_dir=args.train_dir,
            val_dir=args.val_dir,
            references_dir=ROOT / "benchmarks/references" / modality,
            out_dir=ROOT / "benchmarks/runs" / f"{modality}_pre_evolve",
            generations=args.generations,
            train_sample_size=args.train_batch,
            offline=args.offline,
            commit_to_space=not args.no_commit,
            root=ROOT,
        )
        summary[modality] = {
            "promoted_any": report["promoted_any"],
            "champion_policy_id": report["champion_policy_id"],
            "champion_val_scores": report["champion_val_scores"],
            "champion_val_composite": report["champion_val_composite"],
        }

    out = ROOT / "benchmarks/runs/summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
