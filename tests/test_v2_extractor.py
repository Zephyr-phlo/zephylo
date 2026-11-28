"""Milestone 1 tests: structured PDF sections, tables, figure orientation, and semantic matcher."""

import json
import tempfile
import unittest
from pathlib import Path

import fitz

from zephylo.narrative.figure_matcher import filter_assets, match_assets_to_sections
from zephylo.narrative.pdf_extractor import extract_source_pack


class V2ExtractorTests(unittest.TestCase):
    """Verify M1 structured academic extraction and semantic asset matching."""

    def _build_academic_pdf(self, path: "Path") -> "None":
        """Create a 2-page synthetic academic PDF with sections and a bordered table."""
        doc = fitz.open()
        p1 = doc.new_page()
        p1.insert_text((50, 50), "Fast Exact Attention for Long Sequences", fontsize=18)
        p1.insert_text(
            (50, 95),
            "Abstract\nWe introduce an IO-aware tiling algorithm achieving 3x speedup.\n\n"
            "1 Introduction\nStandard attention suffers quadratic HBM memory overhead.\n\n"
            "2 Method\nWe tile Q, K, V blocks into SRAM and fuse softmax statistics.",
            fontsize=11,
        )
        p2 = doc.new_page()
        p2.insert_text(
            (50, 50),
            "3 Experiments\nTable 1: Runtime comparison on A100 GPU.",
            fontsize=11,
        )
        # Draw a crisp 3x3 bordered table on page 2
        x0, y0, cw, ch = 50, 95, 130, 26
        rows = [
            ["Method", "HBM (GB)", "Runtime (ms)"],
            ["PyTorch", "40.3", "41.7"],
            ["FlashAttention", "4.4", "7.3"],
        ]
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                rect = fitz.Rect(
                    x0 + c_idx * cw, y0 + r_idx * ch, x0 + (c_idx + 1) * cw, y0 + (r_idx + 1) * ch
                )
                p2.draw_rect(rect, color=(0, 0, 0), width=0.8)
                p2.insert_text((rect.x0 + 6, rect.y0 + 17), val, fontsize=10)
        p2.insert_text(
            (50, 210),
            "4 Limitations\nSparse masks require predefined sparsity patterns.",
            fontsize=11,
        )
        doc.save(str(path))
        doc.close()

    def test_extracts_sections_tables_and_matches_visual_gaps(self) -> "None":
        """M1 extractor must emit sections.json, tables.json, and semantic asset assignments."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "paper.pdf"
            self._build_academic_pdf(pdf)
            out = root / "run"
            pack = extract_source_pack(pdf, out)
            self.assertEqual(len(pack.sources), 2)

            sections = json.loads((out / "narrative/sections.json").read_text())
            tables = json.loads((out / "narrative/tables.json").read_text())
            kinds = [sec["kind"] for sec in sections]
            self.assertIn("intro", kinds)
            self.assertIn("method", kinds)
            self.assertIn("experiments", kinds)
            self.assertIn("limitations", kinds)
            self.assertGreaterEqual(len(tables), 1)
            self.assertEqual(tables[0]["headers"], ["Method", "HBM (GB)", "Runtime (ms)"])
            self.assertEqual(len(tables[0]["rows"]), 2)

            matched = match_assets_to_sections(
                sections,
                [],
                tables,
                out_path=out / "narrative/matched_assets.json",
            )
            self.assertTrue((out / "narrative/matched_assets.json").is_file())
            exp = next(m for m in matched if m["section_kind"] == "experiments")
            self.assertFalse(exp["visual_gap"])
            self.assertEqual(len(exp["matched_tables"]), 1)

            method = next(m for m in matched if m["section_kind"] == "method")
            self.assertTrue(method["visual_gap"])
            self.assertIn(
                method["recommended_visual_element"],
                ("process_flow", "equation_highlight", "cycle"),
            )

    def test_filter_assets_drops_tiny_noise_and_extreme_strips(self) -> "None":
        """Tiny icon crops and ultra-thin strips must be filtered out."""
        filtered = filter_assets(
            [
                {"id": "fig_1", "width": 80, "height": 40, "aspect_ratio": 2.0, "quality_ok": False},
                {"id": "fig_2", "width": 900, "height": 500, "aspect_ratio": 1.8, "quality_ok": True, "page": 1, "clean_caption": "Fig 1"},
                {"id": "fig_3", "width": 1000, "height": 50, "aspect_ratio": 20.0, "quality_ok": True, "page": 1, "clean_caption": "Strip"},
            ],
            [{"id": "t1", "headers": ["A", "B"], "rows": [["1", "2"]]}],
        )
        self.assertEqual([f["id"] for f in filtered["figures"]], ["fig_2"])
        self.assertEqual(len(filtered["tables"]), 1)


if __name__ == "__main__":
    unittest.main()
