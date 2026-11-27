"""Tests for Zephylo v1.2 4-Provider LLMClient, 5 Brains, and Brain Settings API."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zephylo.contracts.narrative import (
    CommitmentContract,
    DiscourseNode,
    Mode,
    Source,
    SourcePack,
    UnifiedNarrativeIR,
)
from zephylo.contracts.telemetry import SpatialReport, Violation
from zephylo.design.program_planner import plan_design
from zephylo.narrative.rst_pruner import prune
from zephylo.pipeline.brains import (
    propose_visual_repairs,
    validate_narrative_grounding,
)
from zephylo.pipeline.llm_client import (
    LLMClient,
    load_brain_settings,
    save_brain_settings,
)
from zephylo.rsi.quiz_judge import build_paper_quiz, evaluate_deliverable
from zephylo.spaces.manager import SpaceManager


class StubBrainClient:
    """Deterministic test double simulating an online multi-brain LLMClient."""

    def __init__(self, responses: "dict[str, object]", provider: "str" = "codex") -> "None":
        """Store per-role canned responses and record all brain invocations."""
        self.responses = responses
        self.provider = provider
        self.offline = False
        self.last_status = "online"
        self.call_log: list[dict[str, object]] = []

    def complete_json(
        self,
        prompt: "str",
        fallback,
        *,
        role: "str" = "general",
        images=None,
        schema=None,
        timeout: "int" = 90,
    ):
        """Return canned response for role while logging vision attachments."""
        self.call_log.append(
            {"role": role, "images": [str(p) for p in (images or [])], "schema": bool(schema)}
        )
        value = self.responses.get(role)
        if callable(value):
            return value(prompt)
        return value if value is not None else fallback()


class MultiBrainTests(unittest.TestCase):
    """Verify 4-provider routing, secret masking, and all 5 specialized brains."""

    def _sample_ir(self) -> "UnifiedNarrativeIR":
        """Build a small valid UnifiedNarrativeIR for brain tests."""
        pack = SourcePack(
            title="Test Scientific Paper",
            sources=[
                Source(
                    id="p1",
                    title="Page 1",
                    locator="p.1",
                    excerpt="Our method achieves 94.2% accuracy with 2x speedup. Limitations include high memory.",
                )
            ],
        )
        root = DiscourseNode(
            id="root",
            role="nucleus",
            relation="root",
            title="Core Result",
            text="Our method achieves 94.2% accuracy with 2x speedup.",
            source_ids=["p1"],
            priority=100,
            children=[
                DiscourseNode(
                    id="lim",
                    role="satellite",
                    relation="limitation",
                    title="Boundary",
                    text="Limitations include high memory.",
                    source_ids=["p1"],
                    priority=80,
                )
            ],
        )
        return UnifiedNarrativeIR(
            source_pack=pack,
            root=root,
            commitments=CommitmentContract(must_include=["root"]),
        )

    def test_brain_settings_masks_api_key_and_persists(self) -> "None":
        """Saved API keys must be masked on read and never echoed in plaintext."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            "os.environ", {"ZEPHYLO_PROVIDER": ""}, clear=False
        ):
            root = Path(tmp)
            saved = save_brain_settings(
                {
                    "provider": "openai",
                    "base_url": "https://api.example.com/v1",
                    "api_key": "sk-test-1234567890abcdef",
                    "model": "gpt-4o",
                },
                root=root,
            )
            self.assertEqual(saved["provider"], "openai")
            self.assertEqual(saved["effective_provider"], "openai")
            self.assertTrue(saved["has_api_key"])
            self.assertNotIn("1234567890", saved["api_key_masked"])
            self.assertIn("••••", saved["api_key_masked"])

            loaded = load_brain_settings(root=root)
            self.assertEqual(loaded["model"], "gpt-4o")
            self.assertEqual(loaded["api_key_masked"], saved["api_key_masked"])

    def test_codex_bridge_builds_vision_and_schema_command(self) -> "None":
        """Codex provider must run read-only ephemeral exec with -i image and --output-schema."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = root / "poster.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n")

            def fake_run(cmd, **kwargs):
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_text('{"ok": true}', encoding="utf-8")
                self.assertIn("--ephemeral", cmd)
                self.assertIn("-s", cmd)
                self.assertIn("read-only", cmd)
                self.assertIn("-i", cmd)
                self.assertIn(str(img), cmd)
                self.assertIn("--output-schema", cmd)
                return mock.Mock(returncode=0, stderr="")

            with (
                mock.patch("zephylo.pipeline.llm_client.detect_local_bridges") as bridges,
                mock.patch("subprocess.run", side_effect=fake_run),
            ):
                bridges.return_value = {
                    "codex_cli": True,
                    "antigravity_sdk": False,
                    "antigravity_cli": False,
                }
                client = LLMClient(offline=False, root=root, provider="codex")
                result = client.complete_json(
                    "Inspect this image",
                    lambda: {"ok": False},
                    role="vision_repair",
                    images=[img],
                    schema={"type": "object"},
                )
            self.assertEqual(result, {"ok": True})
            self.assertEqual(client.call_log[0]["role"], "vision_repair")
            self.assertTrue(client.call_log[0]["used_vision"])
            self.assertEqual(client.call_log[0]["status"], "online")

    def test_all_five_brains_with_stub_client(self) -> "None":
        """All 5 specialized brains must integrate cleanly and validate outputs."""
        ir = self._sample_ir()
        validate_narrative_grounding(ir, ir.source_pack)

        # Brain 1 must reject fabricated percentages not in source
        bad_ir = ir.model_copy(
            update={
                "root": ir.root.model_copy(
                    update={"text": "Our method achieves 99.9% accuracy."}
                )
            }
        )
        with self.assertRaises(ValueError):
            validate_narrative_grounding(bad_ir, ir.source_pack)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shot = root / "audit.png"
            shot.write_bytes(b"\x89PNG\r\n\x1a\n")

            quiz_calls = {"count": 0}

            def quiz_router(prompt: "str"):
                quiz_calls["count"] += 1
                if quiz_calls["count"] == 1:
                    return {
                        "items": [
                            {
                                "category": "Primary Metric",
                                "question": "What accuracy is reported?",
                                "answer": "94.2% accuracy with 2x speedup",
                                "source_id": "p1",
                            },
                            {
                                "category": "Failure Boundary",
                                "question": "What limitation is noted?",
                                "answer": "High memory usage",
                                "source_id": "p1",
                            },
                            {
                                "category": "Core Thesis",
                                "question": "What is achieved?",
                                "answer": "94.2% accuracy",
                                "source_id": "p1",
                            },
                        ]
                    }
                return {
                    "results": [
                        {"category": "Primary Metric", "retained": 1.0, "missing_detail": ""},
                        {"category": "Failure Boundary", "retained": 0.9, "missing_detail": ""},
                        {"category": "Core Thesis", "retained": 1.0, "missing_detail": ""},
                    ]
                }

            stub = StubBrainClient(
                {
                    "design": {
                        "layout_directives": ["突出 94.2% 主指标", "保留局限专栏"],
                        "visual_focus": "Accuracy vs Speedup",
                    },
                    "vision_repair": {
                        "edits": [
                            {
                                "old": "header h1{font-size:48px}",
                                "new": "header h1{font-size:40px}",
                                "description": "Prevent title wrap overflow",
                            }
                        ]
                    },
                    "quiz_judge": quiz_router,
                    "rsi_evolver": {
                        "reflection": "用户希望突出核心指标并保持留白，适当收紧正文预算。",
                        "rules": ["正文控制在 440 词内", "优先突出核心量化对比", "保留失败边界"],
                        "prompt_patch": "Highlight key metric first and keep footer clean.",
                        "word_cap_factor": 0.92,
                    },
                }
            )

            # Brain 2: Design Art Director
            plan = prune(ir, Mode.POSTER, 500)
            program = plan_design(plan, client=stub)
            self.assertEqual(program.priors["visual_focus"], "Accuracy vs Speedup")
            self.assertEqual(len(program.priors["layout_directives"]), 2)

            # Brain 3: Vision-Spatial Repair Critic (VLM)
            html = "<style>header h1{font-size:48px}</style><h1>Test</h1>"
            report = SpatialReport(
                mode=Mode.POSTER,
                violations=[
                    Violation(
                        kind="overflow",
                        selector="header h1",
                        severity="blocker",
                        message="Title overflows",
                    )
                ],
            )
            edits = propose_visual_repairs(html, report, shot, Mode.POSTER, stub)
            self.assertEqual(len(edits), 1)
            self.assertEqual(edits[0].new, "header h1{font-size:40px}")

            # Brain 4: PaperQuiz & Closed-Book Judge
            quiz = build_paper_quiz(ir, client=stub)
            self.assertEqual(len(quiz), 3)
            credit = evaluate_deliverable(
                "Our method achieves 94.2% accuracy with 2x speedup. High memory limitation.",
                quiz,
                SpatialReport(mode=Mode.POSTER),
                0,
                source_text=ir.source_pack.sources[0].excerpt,
                client=stub,
            )
            self.assertGreater(credit.quiz_retention, 0.9)

            # Brain 5: Reflective GEPA-RSI + User Feedback
            manager = SpaceManager(root=root)
            fb = manager.save_feedback("poster", "图表标题再大一点，留白更清爽")
            self.assertEqual(len(fb), 1)
            evolved = manager.evolve_space("poster", client=stub)
            self.assertEqual(evolved["round"]["brain_provider"], "codex")
            self.assertIn("留白", evolved["round"]["reflection"])
            self.assertEqual(evolved["policies"][0]["prompt_patch"], "Highlight key metric first and keep footer clean.")
            self.assertEqual(evolved["policies"][0]["evaluation_status"], "candidate")


if __name__ == "__main__":
    unittest.main()
