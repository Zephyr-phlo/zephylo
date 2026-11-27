"""Transactional one-edit / one-observation repair with fail-closed submission."""

import os
import stat
import tempfile
from pathlib import Path
from zephylo.contracts.narrative import StrictModel, Mode
from zephylo.contracts.telemetry import RepairStep, SpatialReport
from zephylo.spatial.engine import SpatialEngine


class AtomicEdit(StrictModel):
    """Replace exactly one fragment of a rendered artifact."""

    old: str
    new: str
    description: str

    def apply(self, text: str) -> str:
        """Replace the unique target fragment or reject an invalid edit."""
        if not self.old or text.count(self.old) != 1 or self.old == self.new:
            raise ValueError("atomic edit must replace exactly one unique, nonempty fragment")
        return text.replace(self.old, self.new, 1)


def atomic_write(path: Path, data: bytes) -> "None":
    """Replace artifact bytes atomically while preserving file permissions."""
    permissions = stat.S_IMODE(path.stat().st_mode)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".zephylo-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, permissions)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class RepairController:
    """Apply edits transactionally and retain only nonworsening results."""

    def __init__(
        self, path: str | Path, mode: Mode | str, engine: "SpatialEngine | None" = None
    ) -> "None":
        """Initialize the instance and its local resources."""
        self.path = Path(path)
        self.mode = Mode(mode)
        self.engine = engine or SpatialEngine()
        self.report = self.engine.check(self.path, self.mode)
        self._retained_bytes = self.path.read_bytes()
        self.steps: list[RepairStep] = []

    def step(self, edit: AtomicEdit) -> RepairStep:
        """Measure one edit and roll back if its blocker count increases."""
        original = self.path.read_bytes()
        if original != self._retained_bytes:
            raise ValueError(
                "artifact changed outside the repair controller; create a fresh controller"
            )
        changed = edit.apply(original.decode("utf-8"))
        atomic_write(self.path, changed.encode("utf-8"))
        try:
            observed = self.engine.check(self.path, self.mode)
        except BaseException:
            atomic_write(self.path, original)
            raise
        delta = observed.blockers - self.report.blockers
        accepted = delta <= 0
        step = RepairStep(
            edit=edit.description,
            before=self.report.blockers,
            after=observed.blockers,
            delta_viol=delta,
            accepted=accepted,
            rolled_back=not accepted,
        )
        if accepted:
            self.report = observed
            self._retained_bytes = self.path.read_bytes()
        else:
            atomic_write(self.path, original)
        self.steps.append(step)
        return step

    def submission_gate(self) -> bool:
        """Reinspect the retained artifact before accepting submission."""
        # Reobserve to catch out-of-band mutations before submission.
        current = self.engine.check(self.path, self.mode)
        return current.blockers == 0 and current.blockers - self.report.blockers <= 0
