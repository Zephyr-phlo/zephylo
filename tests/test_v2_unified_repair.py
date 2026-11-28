"""Milestone 4 tests: 4-probe evaluator & Issue Identity bounded unified repair."""

import tempfile
import unittest
from pathlib import Path

from zephylo.contracts.blueprint import SlideBlueprint
from zephylo.evaluation.probes import run_all_probes
from zephylo.spatial.repair_loop import AtomicEdit
from zephylo.spatial.unified_repair import UnifiedRepairController


class V2UnifiedRepairTests(unittest.TestCase):
    """Verify M4 Issue Identity tracking, 4-probe diagnostics, and rollback."""

    def test_unified_repair_resolves_issue_id_and_rolls_back_regression(self) -> "None":
        """Controller must resolve targeted issue_id and roll back worsening edits."""
        broken_html = """<!doctype html><html><head><meta charset="utf-8"><style>
        body{margin:0}.canvas{width:1280px;height:720px;position:relative;background:#fff}
        .box{position:absolute;left:1220px;top:40px;width:240px;font-size:18px;color:#111}
        </style></head><body><div class="canvas" data-canvas="slide">
        <div class="box" data-spatial="block">Overflowing scientific claim</div>
        </div></body></html>"""

        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "slide_01.html"
            html_path.write_text(broken_html, encoding="utf-8")
            ctrl = UnifiedRepairController(html_path, "slide", max_steps=6)
            self.assertGreater(ctrl.report.blockers, 0)
            initial_ids = set(ctrl.report.open_ids)

            # First apply a good edit that brings the box inside the 1280px canvas
            step1 = ctrl.step(
                AtomicEdit(
                    old="left:1220px;",
                    new="left:60px;",
                    description="Move overflowing block inside canvas",
                )
            )
            self.assertTrue(step1["accepted"])
            self.assertTrue(step1["resolved_issue_ids"])
            self.assertTrue(set(step1["resolved_issue_ids"]).issubset(initial_ids))
            self.assertTrue(ctrl.submission_gate())

            # Next apply a bad edit that drops font size below 12px -> must roll back!
            step2 = ctrl.step(
                AtomicEdit(
                    old="font-size:18px;",
                    new="font-size:9px;",
                    description="Shrink font below readable floor",
                )
            )
            self.assertFalse(step2["accepted"])
            self.assertTrue(step2["rolled_back"])
            self.assertIn("font-size:18px;", html_path.read_text(encoding="utf-8"))

    def test_coherence_probe_flags_text_only_slide(self) -> "None":
        """Coherence probe must emit a blocker issue for a text-only content slide."""
        clean_html = """<!doctype html><html><head><meta charset="utf-8"><style>
        body{margin:0}.canvas{width:1280px;height:720px;padding:40px;background:#fff;color:#111;font-size:18px}
        </style></head><body><div class="canvas" data-canvas="slide"><div data-spatial="block">Text</div></div></body></html>"""
        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "slide_02.html"
            html_path.write_text(clean_html, encoding="utf-8")
            bp = SlideBlueprint(
                slide_number=2,
                archetype="method",
                template_id="T1_TextOnly",
                title="Bare Text Slide",
                bullets=["Only text, no visual element"],
                source_ids=["page_1"],
            )
            report = run_all_probes(html_path, "slide", slide_blueprint=bp)
            self.assertTrue(any(i.kind == "text_only_slide" for i in report.issues))


if __name__ == "__main__":
    unittest.main()
