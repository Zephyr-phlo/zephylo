"""Automatic evolved-rule injector closing the loop from SpaceRuleMemory -> L2/L3.

Each space's promoted rules in ``data/evolution/<space>/rules.json`` are
automatically formatted into prompt constraints for that space's L2 ContentPlanner
and exposed as structured layout hints for that space's L3 Renderer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .memory import SpaceRuleMemory


def format_evolved_rules_for_prompt(
    space: str,
    layer: str = "layer2_planner",
    root: Path | None = None,
    max_rules: int = 8,
) -> str:
    """Return a prompt block containing active promoted rules for ``space`` + ``layer``."""
    rules = SpaceRuleMemory(space, root=root).active_rules(layer=layer)[-max_rules:]
    if not rules:
        return ""
    lines = [f"EVOLVED TOP-VENUE RULES FOR {space.upper()} ({layer}, MUST FOLLOW):"]
    for idx, r in enumerate(rules, 1):
        title = str(r.get("title") or r.get("rule_id") or f"Rule {idx}").strip()
        instr = str(r.get("instruction") or "").strip()
        if instr:
            lines.append(f"- [{title}] {instr}")
    return "\n".join(lines) + "\n" if len(lines) > 1 else ""


def evolved_layout_rules(
    space: str,
    root: Path | None = None,
    max_rules: int = 8,
) -> list[dict[str, Any]]:
    """Return active Layer-3 layout/aesthetic rules for ``space``."""
    return SpaceRuleMemory(space, root=root).active_rules(layer="layer3_layout")[-max_rules:]
