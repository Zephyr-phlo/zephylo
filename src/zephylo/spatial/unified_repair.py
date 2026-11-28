"""Bounded 6-step Unified Joint Repair Controller with Issue Identity tracking."""

from pathlib import Path
from typing import Any

from zephylo.contracts.issues import ProbeReport
from zephylo.contracts.narrative import Mode
from zephylo.evaluation.probes import run_all_probes
from zephylo.spatial.engine import SpatialEngine
from zephylo.spatial.repair_loop import AtomicEdit, atomic_write


class UnifiedRepairController:
    """Single-writer transactional repair tracking exact Issue Identity resolution."""

    def __init__(
        self,
        path: "str | Path",
        mode: "Mode | str",
        *,
        max_steps: "int" = 6,
        engine: "SpatialEngine | None" = None,
    ) -> "None":
        """Capture initial multi-probe state and lock retained artifact bytes."""
        self.path = Path(path)
        self.mode = Mode(mode)
        self.max_steps = max(1, min(6, max_steps))
        self.engine = engine or SpatialEngine()
        self.report: ProbeReport = run_all_probes(self.path, self.mode, engine=self.engine)
        self._retained_bytes = self.path.read_bytes()
        self.history: list[dict[str, Any]] = []

    def step(self, edit: "AtomicEdit") -> "dict[str, Any]":
        """Apply one atomic edit, re-probe Issue IDs, and roll back any blocker regression."""
        if len(self.history) >= self.max_steps:
            raise ValueError(f"Bounded repair budget of {self.max_steps} steps exhausted")
        original = self.path.read_bytes()
        if original != self._retained_bytes:
            raise ValueError("Artifact mutated outside UnifiedRepairController")

        changed = edit.apply(original.decode("utf-8"))
        atomic_write(self.path, changed.encode("utf-8"))
        try:
            observed = run_all_probes(self.path, self.mode, engine=self.engine)
        except BaseException:
            atomic_write(self.path, original)
            raise

        before_ids = self.report.open_ids
        after_ids = observed.open_ids
        resolved = sorted(before_ids - after_ids)
        introduced = sorted(after_ids - before_ids)
        accepted = observed.blockers <= self.report.blockers and (
            observed.blockers < self.report.blockers or bool(resolved)
        )
        record = {
            "step": len(self.history) + 1,
            "edit": edit.description,
            "blockers_before": self.report.blockers,
            "blockers_after": observed.blockers,
            "resolved_issue_ids": resolved,
            "introduced_issue_ids": introduced,
            "accepted": accepted,
            "rolled_back": not accepted,
        }
        if accepted:
            self.report = observed
            self._retained_bytes = self.path.read_bytes()
        else:
            atomic_write(self.path, original)
        self.history.append(record)
        return record

    def submission_gate(self) -> "bool":
        """Re-probe retained artifact and accept only at zero open blockers."""
        fresh = run_all_probes(self.path, self.mode, engine=self.engine)
        return fresh.blockers == 0
