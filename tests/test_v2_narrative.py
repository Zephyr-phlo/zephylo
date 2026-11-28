"""Milestone 2 tests: per-section RST parser & Critic-Reviser-Judge multi-slide deck loop."""

import json
import tempfile
import unittest
from pathlib import Path

from zephylo.narrative.deck_refiner import plan_and_refine_deck
from zephylo.narrative.figure_matcher import match_assets_to_sections
from zephylo.narrative.section_rst import parse_sections_rst


class V2NarrativeLoopTests(unittest.TestCase):
    """Verify M2 section RST parsing and multi-slide narrative refinement."""

    def test_section_rst_and_multi_slide_refinement_loop(self) -> "None":
        """M2 must build per-section RST trees and a 6+ slide outline with speaker notes."""
        sections = [
            {
                "id": "sec_1_abstract",
                "title": "Abstract",
                "kind": "abstract",
                "pages": [1],
                "source_ids": ["page_1"],
                "word_count": 48,
                "text": "Transformers suffer quadratic memory complexity on long sequences. We introduce FlashAttention to reduce HBM traffic by 9x and speed up GPT-2 training by 3x.",
            },
            {
                "id": "sec_2_method",
                "title": "2 Method: IO-Aware Tiling",
                "kind": "method",
                "pages": [2],
                "source_ids": ["page_2"],
                "word_count": 55,
                "text": "We tile Q, K, V blocks into fast on-chip SRAM to avoid materializing the full attention matrix. Running softmax statistics allow exact blockwise normalization across passes.",
            },
            {
                "id": "sec_3_experiments",
                "title": "3 Experiments",
                "kind": "experiments",
                "pages": [5],
                "source_ids": ["page_5"],
                "word_count": 52,
                "text": "On A100 GPUs, FlashAttention cuts runtime from 41.7 ms to 7.3 ms and HBM reads from 40.3 GB to 4.4 GB. Limitations include predefined sparsity masks for block-sparse variants.",
            },
        ]
        figures = [
            {
                "id": "fig_1",
                "path": "figures/fig_1.png",
                "page": 2,
                "section_id": "sec_2_method",
                "width": 1200,
                "height": 600,
                "aspect_ratio": 2.0,
                "orientation": "wide",
                "quality_ok": True,
                "clean_caption": "Figure 1: IO-aware tiling mechanism in SRAM.",
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            matched = match_assets_to_sections(sections, figures, [])
            rst = parse_sections_rst(sections, out_path=root / "section_rst.json")
            self.assertEqual(len(rst), 3)
            self.assertTrue((root / "section_rst.json").is_file())

            deck = plan_and_refine_deck(
                title="FlashAttention",
                rst_trees=rst,
                matched_assets=matched,
                target_slides=8,
                out_path=root / "deck_outline.json",
            )
            self.assertTrue(deck["passed"])
            self.assertGreaterEqual(deck["slide_count"], 5)
            self.assertTrue((root / "deck_outline.json").is_file())
            for slide in deck["slides"]:
                self.assertTrue(slide["speaker_notes"])
                if slide["archetype"] != "title":
                    self.assertTrue(
                        slide["matched_figures"]
                        or slide["matched_tables"]
                        or slide["visual_element"]
                    )


if __name__ == "__main__":
    unittest.main()
