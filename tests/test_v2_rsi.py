"""Tests for RSI v2.0 structured genome evolution (14 templates, 18 visuals, CARP+, Issues)."""

import tempfile
import unittest
from pathlib import Path

from zephylo.library import build_deck_blueprint
from zephylo.spaces.manager import SpaceManager


class StubRSIv2Client:
    """Stub online client returning a structured RSI v2.0 genome mutation."""

    def __init__(self) -> "None":
        """Configure stub client."""
        self.offline = False
        self.provider = "codex"
        self.last_status = "online"

    def provider_for_role(self, role: "str") -> "str":
        """Return active provider."""
        return "codex"

    def complete_json(self, prompt, fallback, *, role="general", images=None, schema=None, timeout=90):
        """Return validated RSI v2.0 v2_genes mutation."""
        return {
            "reflection": "连续出现相同模板导致 CARP+ variety 偏低，启用相邻轮换并强化方法页流程图组件。",
            "rules": ["相邻页禁止重复同一模板", "方法页优先 process_flow 组件", "结果页优先 stats_callout"],
            "prompt_patch": "Rotate T4/T2/T3 across consecutive visual slides.",
            "word_cap_factor": 0.95,
            "v2_genes": {
                "dialect": "swiss_editorial",
                "avoid_consecutive_same": True,
                "preferred_templates": ["T2_ImageRight", "T3_ImageLeft", "T4_ImageTop"],
                "visual_element_overrides": {
                    "method": "process_flow",
                    "ablation": "comparison",
                },
                "poster_chart_preference": "table_and_svg",
            },
        }


class RSIv2GenomeTests(unittest.TestCase):
    """Verify RSI v2.0 evolves structured design genes and boosts CARP+ variety."""

    def test_v2_genes_eliminate_consecutive_duplicates_and_boost_variety(self) -> "None":
        """RSI v2.0 avoid_consecutive_same gene must rotate consecutive wide-figure slides."""
        outline = {
            "title": "FlashAttention",
            "slides": [
                {"slide_number": 1, "archetype": "title", "title": "Title", "source_ids": ["page_1"]},
                {
                    "slide_number": 2,
                    "archetype": "overview",
                    "title": "Overview",
                    "bullets": ["Point 1"],
                    "source_ids": ["page_1"],
                    "matched_figures": [{"path": "figures/fig_1.png", "aspect_ratio": 2.1, "caption": "Fig 1"}],
                },
                {
                    "slide_number": 3,
                    "archetype": "method",
                    "title": "Mechanism",
                    "bullets": ["Point 2"],
                    "source_ids": ["page_2"],
                    "matched_figures": [{"path": "figures/fig_2.png", "aspect_ratio": 2.3, "caption": "Fig 2"}],
                },
                {
                    "slide_number": 4,
                    "archetype": "method",
                    "title": "Algorithm Flow",
                    "bullets": ["Step 1", "Step 2"],
                    "source_ids": ["page_3"],
                    "visual_element": "callout_cards",
                },
            ],
        }
        bp = build_deck_blueprint(
            outline,
            rsi_priors={
                "v2_genes": {
                    "dialect": "swiss_editorial",
                    "avoid_consecutive_same": True,
                    "visual_element_overrides": {"method": "process_flow"},
                }
            },
        )
        self.assertEqual(bp.intent.dialect, "swiss_editorial")
        self.assertEqual(bp.slides[1].template_id, "T4_ImageTop")
        self.assertEqual(bp.slides[2].template_id, "T2_ImageRight")
        self.assertEqual(bp.slides[3].visual_element, "process_flow")
        self.assertEqual(bp.carp_score["consecutive_duplicates"], 0)
        self.assertGreaterEqual(bp.carp_score["principles"]["variety"], 0.99)

    def test_space_manager_persists_evolved_v2_genes(self) -> "None":
        """SpaceManager.evolve_space must persist and serve mutated v2_genes."""
        with tempfile.TemporaryDirectory() as tmp:
            mgr = SpaceManager(root=Path(tmp))
            res = mgr.evolve_space("slide", client=StubRSIv2Client())
            self.assertEqual(res["policies"][0]["v2_genes"]["dialect"], "swiss_editorial")
            rt = mgr.runtime_policy("slide")
            self.assertEqual(rt["v2_genes"]["dialect"], "swiss_editorial")
            self.assertEqual(rt["v2_genes"]["visual_element_overrides"]["method"], "process_flow")


if __name__ == "__main__":
    unittest.main()
