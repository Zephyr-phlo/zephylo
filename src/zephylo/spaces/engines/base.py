"""Autonomous Single-Space Engine base contract.

Architecture:
  Shared Core (L0 Extract & Purify + L1 PaperLogicGraph)
         |
         +--> SlideSpaceEngine   (L2 Slide Planner  -> L3 Slide Renderer  -> Slide Evolution Lab  -> slide rules)
         +--> PosterSpaceEngine  (L2 Poster Planner -> L3 Poster Renderer -> Poster Evolution Lab -> poster rules)
         +--> WebSpaceEngine     (L2 Web Planner    -> L3 Web Renderer    -> Web Evolution Lab    -> web rules)
         +--> VideoSpaceEngine   (L2 Video Planner  -> L3 Video Renderer  -> Video Evolution Lab  -> video rules)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from zephylo.contracts.logic_v4 import PaperLogicGraph
from zephylo.evolution import (
    BaseSpaceEvolutionFramework,
    evolved_layout_rules,
    format_evolved_rules_for_prompt,
    get_space_framework,
)


class BaseSpaceEngine(ABC):
    """Self-contained autonomous architecture for one medium space."""

    space: str = ""
    title: str = ""
    planner_contract: str = ""
    renderer_target: str = ""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else Path(__file__).resolve().parents[4]
        self.evolution: BaseSpaceEvolutionFramework = get_space_framework(self.space, root=self.root)

    def planner_rules_prompt(self) -> str:
        """Return promoted L2 rules for this space, auto-injected into planning prompts."""
        return format_evolved_rules_for_prompt(self.space, layer="layer2_planner", root=self.root)

    def layout_rules(self) -> list[dict[str, Any]]:
        """Return promoted L3 visual/layout rules for this space's renderer."""
        return evolved_layout_rules(self.space, root=self.root)

    @abstractmethod
    def plan(self, logic: PaperLogicGraph, **kwargs: Any) -> Any:
        """L2: Produce this space's structured content plan from the shared PaperLogicGraph."""

    @abstractmethod
    def render(self, plan_obj: Any, paper: dict[str, Any], out: Path, **kwargs: Any) -> dict[str, Any]:
        """L3: Render this space's deliverable using its dedicated layout grammar."""

    def diagnose(
        self,
        run_dir: Path,
        *,
        exemplar_id: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """L4: Compare this space's output against its top-venue corpus via Observer + Aesthetic Critic."""
        return self.evolution.run_diagnostic_round(run_dir, exemplar_id=exemplar_id, dry_run=dry_run)

    def promote_rule(
        self,
        *,
        rule_id: str,
        layer: str,
        title: str,
        instruction: str,
        source_gap: str,
        before_score: float,
        after_score: float,
        zero_blockers: bool = True,
    ) -> dict[str, Any]:
        """Gate and persist a distilled rule into this space's isolated rule memory."""
        return self.evolution.propose_and_gate(
            rule_id=rule_id,
            layer=layer,
            title=title,
            instruction=instruction,
            source_gap=source_gap,
            before_score=before_score,
            after_score=after_score,
            zero_blockers=zero_blockers,
        )

    def architecture_manifest(self) -> dict[str, Any]:
        """Return a structured manifest describing this space's autonomous 4-stage loop."""
        return {
            "space": self.space,
            "title": self.title,
            "shared_core": "L0 Docling Extract & Purify -> L1 PaperLogicGraph",
            "l2_planner_contract": self.planner_contract,
            "l3_renderer_target": self.renderer_target,
            "l4_evolution_benchmark": self.evolution.top_venue_benchmark_name,
            "active_planner_rules": len(self.evolution.memory.active_rules("layer2_planner")),
            "active_layout_rules": len(self.layout_rules()),
            "memory": self.evolution.memory.status(),
        }
