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
        **probe_context: "Any",
    ) -> "None":
        """Capture initial multi-probe state and lock retained artifact bytes."""
        self.path = Path(path)
        self.mode = Mode(mode)
        self.max_steps = max(1, min(6, max_steps))
        self.engine = engine or SpatialEngine()
        self.probe_context = probe_context
        self.spatial_report, self.report = self._observe()
        self._retained_bytes = self.path.read_bytes()
        self.history: list[dict[str, Any]] = []

    def _observe(self):
        spatial = self.engine.check(self.path, self.mode)
        report = run_all_probes(
            self.path, self.mode, spatial_report=spatial, **self.probe_context
        )
        return spatial, report

    @staticmethod
    def snapshot(report, spatial):
        return {
            **report.model_dump(mode="json"), "blockers": report.blockers,
            "measurements": spatial.measurements,
        }

    def diagnostic(self):
        return self.snapshot(self.report, self.spatial_report)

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
            spatial, observed = self._observe()
        except BaseException:
            atomic_write(self.path, original)
            raise

        before_ids = self.report.open_ids
        after_ids = observed.open_ids
        resolved = sorted(before_ids - after_ids)
        introduced = sorted(after_ids - before_ids)
        blocking_ids = {item.issue_id for item in observed.issues if item.severity == "blocker"}
        accepted = bool(resolved) and not (
            blocking_ids.intersection(introduced)
            or set(introduced)
            or observed.blockers > self.report.blockers
            or any(observed.scores.get(key, 0) < self.report.scores.get(key, 0)
                   for key in ("metric_grounding", "quiz_evidence_matches", "coherence_visual_binding",
                               "coherence_source_linkage", "image_decode_ratio"))
        )
        record = {
            "step": len(self.history) + 1,
            "decision": "retained" if accepted else "rolled_back",
            "before": self.diagnostic(),
            "candidate": self.snapshot(observed, spatial),
            "edit": edit.description,
            "blockers_before": self.report.blockers,
            "blockers_after": observed.blockers,
            "resolved_issue_ids": resolved,
            "introduced_issue_ids": introduced,
            "accepted": accepted,
            "rolled_back": not accepted,
        }
        if accepted:
            self.spatial_report, self.report = spatial, observed
            self._retained_bytes = self.path.read_bytes()
        else:
            atomic_write(self.path, original)
        self.history.append(record)
        return record

    def submission_gate(self) -> "bool":
        """Re-probe retained artifact and accept only at zero open blockers."""
        if self.path.read_bytes() != self._retained_bytes:
            return False
        _, fresh = self._observe()
        return fresh.blockers == 0


def layout_candidates(report: ProbeReport, mode: Mode):
    """Generate bounded CSS candidates for observed geometry defects."""
    kinds = {issue.kind for issue in report.issues if issue.probe == "spatial"}
    if not kinds & {"overflow", "overlap", "clipping", "footer_gap", "column_balance", "font", "contrast"}:
        return
    if mode == Mode.SLIDE:
        variants = (
            ("Fit graphics and text to their grid tracks",
             "figure{margin:0}.img-pane img{min-height:0;max-height:100%}"
             ".tpl-t4 main{grid-template-rows:minmax(0,1.45fr) minmax(0,1fr)}"
             ".tpl-t5 .img-pane,.tpl-t6 .img-pane{min-height:0}"
             ".img-row .img-pane img{max-height:205px}"),
            ("Recover vertical room through spacing and table padding",
             ".canvas{gap:12px;padding-top:25px;padding-bottom:18px}"
             "main{gap:12px}.academic-table td,.academic-table th{padding:3px 6px}"
             ".bullets{gap:6px}.img-pane{margin:0}.tpl-t4 .img-pane img{max-height:245px}"),
        )
    else:
        variants = (
            ("Allow each poster card to fit its content and align column bottoms",
             ".column .card{flex:0 0 auto}.column .card:last-child{flex:1 0 auto}"
             ".card figure{flex:0 0 auto}.card figure img{max-height:360px}"),
            ("Reduce poster spacing and limit image height while preserving captions",
             ".column{gap:10px}.column .card{padding-top:8px;gap:5px}"
             ".card p{font-size:18px;line-height:1.35}"
             ".card figure{flex:0 0 auto}.card figure img,.card.fig-secondary figure img{max-height:245px}"),
        )
    for description, css in variants:
        yield description, css
