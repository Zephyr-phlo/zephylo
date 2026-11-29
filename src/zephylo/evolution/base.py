"""Base class for per-space top-venue benchmark evolution frameworks.

Each medium space (Slide / Poster / Web / Video) subclasses this contract with
its own:
- Layer-specific Observer rubric (L1 logic & L2 content plan vs top-venue truth)
- Layer-3 Aesthetic Critic rubric (rendered PNG vs top-venue reference PNG)
- Concrete artifact collectors & evolvable rule slots
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .corpus_index import CorpusBenchmarkIndex
from .critic import FreeCriticClient
from .memory import EvolvedRule, SpaceRuleMemory


@dataclass(frozen=True)
class RubricDimension:
    key: str
    label_zh: str
    layer: str  # "layer1_logic" | "layer2_planner" | "layer3_layout"
    description: str
    weight: float = 1.0


class BaseSpaceEvolutionFramework(ABC):
    """Independent evolution engine for one medium space."""

    space: str = ""
    display_name: str = ""
    top_venue_benchmark_name: str = ""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else Path(__file__).resolve().parents[3]
        self.corpus = CorpusBenchmarkIndex(repo_root=self.root)
        self.memory = SpaceRuleMemory(self.space, root=self.root)

    @abstractmethod
    def observer_rubric(self) -> list[RubricDimension]:
        """Dimensions checked by the text Observer (L1 LogicGraph + L2 ContentPlan)."""

    @abstractmethod
    def aesthetic_rubric(self) -> list[RubricDimension]:
        """Dimensions checked by the vision Aesthetic Critic (L3 rendered output)."""

    @abstractmethod
    def collect_run_artifacts(self, run_dir: Path) -> dict[str, Any]:
        """Extract this space's L1, L2, and L3 artifacts from a Zephylo run directory."""

    def load_json_safe(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def build_observer_prompt(self, our_artifacts: dict[str, Any], ref_exemplar: dict[str, Any]) -> tuple[str, str]:
        rubric_lines = "\n".join(
            f"- {d.key} ({d.label_zh}, {d.layer}): {d.description}" for d in self.observer_rubric()
        )
        system = (
            f"You are the Structural Observer for Zephylo's {self.display_name} evolution loop. "
            "Compare our system's Layer-1/Layer-2 outputs against top-venue ground-truth practices "
            "and distill reusable rules (never paper-specific hacks). Return strict JSON with keys: "
            "scores (dict 0-10), overall_score (float 0-10), gaps (list of strings), "
            "candidate_rules (list of {rule_id, layer, title, instruction, source_gap})."
        )
        user = (
            f"=== Space ===\n{self.space} ({self.display_name})\n\n"
            f"=== Observer Rubric ===\n{rubric_lines}\n\n"
            f"=== Active Evolved Rules ===\n{json.dumps(self.memory.active_rules(), ensure_ascii=False)}\n\n"
            f"=== Top-Venue Reference ===\n{json.dumps(ref_exemplar, ensure_ascii=False)[:2500]}\n\n"
            f"=== Our System L1/L2 Output ===\n{json.dumps(our_artifacts.get('structured_summary', {}), ensure_ascii=False)[:4500]}"
        )
        return system, user

    def build_aesthetic_prompt(self, our_artifacts: dict[str, Any], ref_exemplar: dict[str, Any]) -> tuple[str, str]:
        rubric_lines = "\n".join(
            f"- {d.key} ({d.label_zh}, {d.layer}): {d.description}" for d in self.aesthetic_rubric()
        )
        system = (
            f"You are the Visual Aesthetic Critic for Zephylo's {self.display_name} evolution loop. "
            "Image 1 is our rendered output; Image 2 (if provided) is a curated top-venue reference. "
            "Score visual hierarchy, whitespace, typography, figure prominence, and layout cleanliness. "
            "Return strict JSON with keys: scores (dict 0-10), overall_score (float 0-10), "
            "visual_defects (list of strings), candidate_rules (list of {rule_id, layer, title, instruction, source_gap})."
        )
        user = (
            f"=== Space ===\n{self.space} ({self.display_name})\n\n"
            f"=== Aesthetic Rubric ===\n{rubric_lines}\n\n"
            f"=== Reference Metadata ===\n{json.dumps({'id': ref_exemplar.get('id'), 'venue': ref_exemplar.get('venue')}, ensure_ascii=False)}\n\n"
            f"=== Our Render Metadata ===\n{json.dumps(our_artifacts.get('render_meta', {}), ensure_ascii=False)}"
        )
        return system, user

    def run_diagnostic_round(
        self,
        run_dir: Path,
        exemplar_id: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Run one Observer + Aesthetic Critic comparison round for this space."""
        our = self.collect_run_artifacts(run_dir)
        exemplars = self.corpus.list_exemplars(self.space, limit=30)
        ref = next((e for e in exemplars if e["id"] == exemplar_id), exemplars[0] if exemplars else {})

        obs_sys, obs_usr = self.build_observer_prompt(our, ref)
        aes_sys, aes_usr = self.build_aesthetic_prompt(our, ref)

        if dry_run:
            return {
                "space": self.space,
                "mode": "dry_run",
                "run_id": run_dir.name,
                "reference_id": ref.get("id", ""),
                "our_artifacts_found": bool(our.get("structured_summary")),
                "our_preview_path": our.get("preview_path", ""),
                "reference_preview_path": ref.get("preview_path", ""),
                "observer_rubric_count": len(self.observer_rubric()),
                "aesthetic_rubric_count": len(self.aesthetic_rubric()),
                "memory_status": self.memory.status(),
            }

        observer = FreeCriticClient("observer", root=self.root)
        aesthetic = FreeCriticClient("aesthetic", root=self.root)
        obs_res = observer.call_json(obs_sys, obs_usr)

        imgs: list[Path] = []
        if our.get("preview_path") and Path(our["preview_path"]).is_file():
            imgs.append(Path(our["preview_path"]))
        if ref.get("preview_path") and Path(ref["preview_path"]).is_file():
            imgs.append(Path(ref["preview_path"]))
        aes_res = aesthetic.call_json(aes_sys, aes_usr, images=imgs)

        return {
            "space": self.space,
            "run_id": run_dir.name,
            "reference_id": ref.get("id", ""),
            "observer_endpoint": f"{observer.endpoint.provider}:{observer.endpoint.model}",
            "aesthetic_endpoint": f"{aesthetic.endpoint.provider}:{aesthetic.endpoint.model}",
            "observer_verdict": obs_res,
            "aesthetic_verdict": aes_res,
            "memory_status": self.memory.status(),
        }

    def framework_summary(self) -> dict[str, Any]:
        """Public status card consumed by each single-medium Space UI."""
        obs_ep = FreeCriticClient("observer", root=self.root).endpoint
        aes_ep = FreeCriticClient("aesthetic", root=self.root).endpoint
        return {
            "space": self.space,
            "display_name": self.display_name,
            "top_venue_benchmark_name": self.top_venue_benchmark_name,
            "corpus": self.corpus.summary(self.space),
            "memory": self.memory.status(),
            "observer_rubric": [
                {"key": d.key, "label_zh": d.label_zh, "layer": d.layer, "description": d.description}
                for d in self.observer_rubric()
            ],
            "aesthetic_rubric": [
                {"key": d.key, "label_zh": d.label_zh, "layer": d.layer, "description": d.description}
                for d in self.aesthetic_rubric()
            ],
            "critics": {
                "observer": {"provider": obs_ep.provider, "model": obs_ep.model},
                "aesthetic": {"provider": aes_ep.provider, "model": aes_ep.model},
            },
        }

    def propose_and_gate(
        self,
        rule_id: str,
        layer: str,
        title: str,
        instruction: str,
        source_gap: str,
        before_score: float,
        after_score: float,
        zero_blockers: bool = True,
    ) -> dict[str, Any]:
        """Helper to pass a candidate rule through this space's regression gate."""
        rule = EvolvedRule(
            rule_id=rule_id,
            space=self.space,
            layer=layer,
            title=title,
            instruction=instruction,
            source_gap=source_gap,
        )
        return self.memory.gate_and_record(
            rule,
            before_score=before_score,
            after_score=after_score,
            zero_blockers=zero_blockers,
        )
