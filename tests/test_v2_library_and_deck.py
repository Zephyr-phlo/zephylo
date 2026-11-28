"""Milestone 3 tests: 14 slide templates, 18 visual primitives, HTML Deck & editable PPTX."""

import tempfile
import unittest
from pathlib import Path
from pptx import Presentation

from zephylo.library import (
    SLIDE_TEMPLATES,
    VISUAL_PRIMITIVE_TYPES,
    build_deck_blueprint,
    render_native_table,
    render_svg_bar_chart,
    render_visual_element,
)
from zephylo.renderers.deck_html import render_deck
from zephylo.renderers.pptx_exporter import export_deck_pptx


class V2LibraryAndDeckTests(unittest.TestCase):
    """Verify M3 Pattern Library, 14 templates, 18 visual primitives, and PPTX export."""

    def test_all_14_templates_and_18_visual_primitives_exist(self) -> "None":
        """Pattern Library must expose all 14 ArcDeck slide templates and 18 visual primitives."""
        self.assertEqual(len(SLIDE_TEMPLATES), 14)
        self.assertEqual(len(VISUAL_PRIMITIVE_TYPES), 18)
        for vtype in VISUAL_PRIMITIVE_TYPES:
            html = render_visual_element(
                vtype,
                [
                    {"label": "Step A", "sublabel": "40.3 GB", "tone": "negative"},
                    {"label": "Step B", "sublabel": "4.4 GB", "tone": "positive"},
                ],
                takeaway="IO-aware tiling cuts HBM traffic by 9x.",
            )
            self.assertIn("ve-box", html)

    def test_svg_bar_chart_and_native_three_line_table(self) -> "None":
        """Structured table must render both an academic 3-line table and zero-baseline SVG chart."""
        tbl = {
            "caption": "Table 1: Runtime on A100 GPU",
            "headers": ["Method", "Runtime (ms)", "HBM (GB)"],
            "rows": [["PyTorch", "41.7", "40.3"], ["FlashAttention", "7.3", "4.4"]],
        }
        table_html = render_native_table(tbl)
        svg_html = render_svg_bar_chart(tbl)
        self.assertIn("academic-table", table_html)
        self.assertIn("FlashAttention", table_html)
        self.assertIn("<svg", svg_html)
        self.assertIn("41.7", svg_html)

    def test_blueprint_t1_to_t14_pairing_deck_html_and_editable_pptx(self) -> "None":
        """DeckBlueprint must auto-pair consecutive T1 slides into T14 and export editable PPTX."""
        outline = {
            "title": "FlashAttention: IO-Aware Exact Attention",
            "slides": [
                {
                    "slide_number": 1,
                    "archetype": "title",
                    "title": "FlashAttention",
                    "takeaway": "Fast and memory-efficient exact attention.",
                    "bullets": [],
                    "source_ids": ["page_1"],
                    "speaker_notes": "Welcome to FlashAttention.",
                },
                {
                    "slide_number": 2,
                    "archetype": "problem",
                    "title": "HBM Bottleneck",
                    "takeaway": "Attention is memory-bound on GPUs.",
                    "bullets": ["Quadratic HBM reads dominate runtime.", "SRAM is 10x faster than HBM."],
                    "source_ids": ["page_1"],
                    "visual_element": "comparison",
                    "speaker_notes": "First, standard attention is memory-bound.",
                },
                {
                    "slide_number": 3,
                    "archetype": "method",
                    "title": "Blockwise Softmax",
                    "takeaway": "Tiling avoids materializing NxN matrices.",
                    "bullets": ["Track running max and sum.", "Recompute in backward pass."],
                    "source_ids": ["page_2"],
                    "visual_element": "process_flow",
                    "speaker_notes": "Second, we tile softmax blockwise.",
                },
                {
                    "slide_number": 4,
                    "archetype": "results",
                    "title": "A100 Runtime Gains",
                    "takeaway": "Runtime drops from 41.7 ms to 7.3 ms.",
                    "bullets": ["9x less HBM traffic.", "Exact outputs with zero approximation."],
                    "source_ids": ["page_6"],
                    "matched_tables": [{"id": "table_1"}],
                    "speaker_notes": "Finally, FlashAttention achieves 3x end-to-end speedup.",
                },
            ],
        }
        tables_by_id = {
            "table_1": {
                "id": "table_1",
                "caption": "Table 1: A100 GPT-2 Benchmark",
                "headers": ["Method", "HBM (GB)", "Runtime (ms)"],
                "rows": [["PyTorch", "40.3", "41.7"], ["FlashAttention", "4.4", "7.3"]],
            }
        }
        blueprint = build_deck_blueprint(outline, tables_by_id=tables_by_id)
        tpls = [s.template_id for s in blueprint.slides]
        self.assertIn("T19_TitleSection", tpls)
        self.assertIn("T14_2Text", tpls)
        self.assertIn("T4_ImageTop", tpls)
        self.assertGreaterEqual(blueprint.carp_score["overall"], 0.8)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deck_res = render_deck(blueprint, root / "slides")
            self.assertEqual(deck_res["count"], len(blueprint.slides))
            self.assertTrue((root / "slides/index.html").is_file())

            pptx_path = export_deck_pptx(
                blueprint, root / "slides/presentation.pptx", assets_root=root
            )
            self.assertTrue(pptx_path.is_file())
            reopened = Presentation(str(pptx_path))
            self.assertEqual(len(reopened.slides), len(blueprint.slides))
            self.assertIn("Welcome", reopened.slides[0].notes_slide.notes_text_frame.text)
            has_table = any(
                shape.has_table for s in reopened.slides for shape in s.shapes
            )
            self.assertTrue(has_table)


if __name__ == "__main__":
    unittest.main()
