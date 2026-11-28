"""Unified Issue Identity contracts across spatial, visual, content, and narrative probes."""

import hashlib
from typing import Literal
from pydantic import Field
from zephylo.contracts.narrative import StrictModel


def make_issue_id(artifact: "str", probe: "str", kind: "str", selector: "str") -> "str":
    """Compute a stable, deterministic Issue Identity token."""
    digest = hashlib.sha1(f"{artifact}|{probe}|{kind}|{selector}".encode("utf-8")).hexdigest()[:8]
    safe_art = artifact.replace("/", "_").replace(".", "_")[:24]
    return f"{safe_art}:{probe}:{kind}:{digest}"


class Issue(StrictModel):
    """One tracked defect emitted by any evaluation probe."""

    issue_id: str = Field(min_length=1)
    artifact: str = Field(min_length=1)
    probe: Literal["spatial", "visual", "content", "coherence"]
    scope: Literal["layout", "visual", "content", "typography"]
    kind: str = Field(min_length=1)
    severity: Literal["blocker", "advisory"] = "blocker"
    selector: str = ""
    message: str = Field(min_length=1)
    status: Literal["open", "fixed", "rolled_back"] = "open"


class ProbeReport(StrictModel):
    """Unified multi-probe report for one rendered artifact."""

    artifact: str = Field(min_length=1)
    issues: list[Issue] = Field(default_factory=list)
    scores: dict[str, float] = Field(default_factory=dict)

    @property
    def blockers(self) -> "int":
        """Count open blocking issues."""
        return sum(1 for item in self.issues if item.severity == "blocker" and item.status == "open")

    @property
    def open_ids(self) -> "set[str]":
        """Return the set of currently open issue IDs."""
        return {item.issue_id for item in self.issues if item.status == "open"}
