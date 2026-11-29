"""Per-space evolutionary rule memory and regression gate.

Each medium space (slide / poster / web / video) owns an isolated memory folder
under ``data/evolution/<space>/`` storing:
- ``rules.json``: Active distilled rules grouped by layer (L1 logic, L2 planner, L3 layout).
- ``history.jsonl``: Append-only record of every benchmark round & gate decision.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class EvolvedRule:
    rule_id: str
    space: str
    layer: str  # "layer1_logic" | "layer2_planner" | "layer3_layout"
    title: str
    instruction: str
    source_gap: str
    score_delta: float = 0.0
    created_at: float = field(default_factory=time.time)
    active: bool = True


class SpaceRuleMemory:
    """Isolated rule store + regression gate for one medium space."""

    def __init__(self, space: str, root: Path | None = None) -> None:
        self.space = space
        base = Path(root) if root is not None else Path(__file__).resolve().parents[3]
        self.dir = base / "data" / "evolution" / space
        self.rules_path = self.dir / "rules.json"
        self.history_path = self.dir / "history.jsonl"

    def ensure_dir(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)

    def load_rules(self) -> list[dict[str, Any]]:
        if not self.rules_path.is_file():
            return []
        try:
            data = json.loads(self.rules_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def active_rules(self, layer: str | None = None) -> list[dict[str, Any]]:
        rules = [r for r in self.load_rules() if r.get("active", True)]
        if layer:
            rules = [r for r in rules if r.get("layer") == layer]
        return rules

    def load_history(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.history_path.is_file():
            return []
        lines = [ln for ln in self.history_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        out: list[dict[str, Any]] = []
        for ln in lines[-limit:]:
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
        return out

    def gate_and_record(
        self,
        candidate: EvolvedRule,
        before_score: float,
        after_score: float,
        zero_blockers: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Promote candidate rule ONLY if after_score improves with zero layout blockers."""
        self.ensure_dir()
        delta = round(after_score - before_score, 4)
        accepted = bool(zero_blockers and delta > 0.0)
        candidate.score_delta = delta
        candidate.active = accepted

        if accepted:
            rules = self.load_rules()
            rules = [r for r in rules if r.get("rule_id") != candidate.rule_id]
            rules.append(asdict(candidate))
            self.rules_path.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")

        event = {
            "timestamp": time.time(),
            "space": self.space,
            "rule_id": candidate.rule_id,
            "layer": candidate.layer,
            "title": candidate.title,
            "before_score": before_score,
            "after_score": after_score,
            "delta": delta,
            "zero_blockers": zero_blockers,
            "accepted": accepted,
            "metadata": metadata or {},
        }
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def status(self) -> dict[str, Any]:
        rules = self.load_rules()
        history = self.load_history(limit=50)
        return {
            "space": self.space,
            "active_rule_count": sum(1 for r in rules if r.get("active", True)),
            "total_rounds": len(history),
            "accepted_rounds": sum(1 for h in history if h.get("accepted")),
            "rules_path": str(self.rules_path),
            "recent_rules": [r for r in rules if r.get("active", True)][-5:],
        }
