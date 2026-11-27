"""Tests for offline batch RSI pre-evolution and 5th-dim VLM aesthetic judging."""

import tempfile
import unittest
from pathlib import Path

import fitz

from zephylo.pipeline.brains import evaluate_aesthetic_visual
from zephylo.rsi.pre_evolver import pre_evolve_modality, should_promote


class StubVLMClient:
    """Deterministic test double for VLM aesthetic judging."""

    def __init__(self) -> "None":
        """Configure online stub status."""
        self.offline = False
        self.provider = "codex"
        self.last_status = "online"

    def complete_json(self, prompt, fallback, *, role="general", images=None, schema=None, timeout=90):
        """Return structured aesthetic scores and critiques."""
        assert images and len(images) == 2
        return {
            "subscores": {
                "whitespace": 0.85,
                "hierarchy": 0.90,
                "alignment": 0.95,
                "focus": 0.80,
                "color_restraint": 0.90,
            },
            "critiques": ["左栏留白可再加大", "重点结论字号可更突出"],
        }


class PreEvolverTests(unittest.TestCase):
    """Verify VLM aesthetic judge, promotion gate, and offline pre-evolution."""

    def _make_pdf(self, path: "Path", title: "str", body: "str") -> "None":
        """Write a small valid PDF with extractable scientific text."""
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 60), f"{title}\n\n{body}", fontsize=11)
        doc.save(str(path))
        doc.close()

    def test_vlm_aesthetic_judge_scores_two_images(self) -> "None":
        """Reference-guided VLM judge must send candidate + reference images."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cand = root / "cand.png"
            ref = root / "ref.png"
            cand.write_bytes(b"\x89PNG\r\n\x1a\n")
            ref.write_bytes(b"\x89PNG\r\n\x1a\n")
            res = evaluate_aesthetic_visual(cand, [ref], "poster", StubVLMClient())
            self.assertAlmostEqual(res["aesthetic_score"], 0.88, places=2)
            self.assertEqual(len(res["critiques"]), 2)

    def test_promotion_gate_blocks_regression(self) -> "None":
        """Promotion gate must reject candidates that regress on spatial cleanliness."""
        champ = {
            "scientific_rigor": 1.0,
            "quiz_retention": 0.8,
            "spatial_clean_rate": 1.0,
            "aesthetic_score": 0.75,
            "efficiency_score": 1.0,
        }
        better = dict(champ, aesthetic_score=0.88)
        regressed_spatial = dict(champ, aesthetic_score=0.95, spatial_clean_rate=0.5)
        self.assertTrue(should_promote(better, champ))
        self.assertFalse(should_promote(regressed_spatial, champ))

    def test_offline_pre_evolve_runs_train_val_loop(self) -> "None":
        """Offline pre-evolve must complete Gen 0 -> Gen 1 and write a report."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_pdf(
                root / "train/p1.pdf",
                "Paper One",
                "Abstract: Our method achieves 91.5% accuracy over baseline. Limitations include latency.",
            )
            self._make_pdf(
                root / "val/v1.pdf",
                "Paper Val",
                "Abstract: We improve F1 by 8.2% on benchmark tasks. Limitations include memory cost.",
            )
            report = pre_evolve_modality(
                "slide",
                train_dir=root / "train",
                val_dir=root / "val",
                out_dir=root / "out",
                generations=1,
                train_sample_size=1,
                offline=True,
                commit_to_space=False,
                root=root,
            )
            self.assertEqual(report["modality"], "slide")
            self.assertEqual(len(report["curve"]), 2)
            self.assertTrue((root / "out/pre_evolve_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
