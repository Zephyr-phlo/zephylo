"""Measured geometry, repair outcomes, credit, and evolution contracts."""

from typing import Literal, Any
from pydantic import Field, model_validator
from zephylo.contracts.narrative import StrictModel, Mode


class Violation(StrictModel):
    """One measured spatial or accessibility defect."""

    kind: Literal[
        "overflow",
        "overlap",
        "clipping",
        "font",
        "contrast",
        "asset",
        "canvas",
        "column_balance",
        "footer_gap",
    ]
    selector: str
    message: str
    severity: Literal["blocker", "warning"] = "blocker"
    viewport: str = ""


class SpatialReport(StrictModel):
    """Measured violations and geometry for a publishing modality."""

    mode: Mode
    violations: list[Violation] = Field(default_factory=list)
    measurements: dict[str, float] = Field(default_factory=dict)
    observations: int = Field(default=1, ge=1)

    @property
    def blockers(self) -> int:
        """Count violations whose severity blocks submission."""
        return sum(value.severity == "blocker" for value in self.violations)

    def as_dict(self) -> "dict[str, Any]":
        """Serialize the report with its derived blocker count."""
        return {**self.model_dump(mode="json"), "blockers": self.blockers}


class RepairStep(StrictModel):
    """Outcome of a single measured, reversible edit."""

    edit: str
    before: int = Field(ge=0)
    after: int = Field(ge=0)
    delta_viol: int
    accepted: bool
    rolled_back: bool


class EpisodeTrace(StrictModel):
    """Evidence and credit from one publishing episode."""

    episode_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    paper_id: str = Field(min_length=1)
    mode: Mode
    spatial_blockers: int = Field(ge=0)
    quiz_score: float = Field(ge=0, le=1)
    fidelity: float = Field(ge=0, le=1)
    cost: float = Field(ge=0)
    scores: dict[str, float] = Field(default_factory=dict)
    stage_gradients: dict[str, list[str]] = Field(default_factory=dict)
    policy_id: str | None = None
    failure_stage: Literal["extract", "plan", "render"] | None = None
    failure_relation: str | None = None
    evidence: list[str] = Field(default_factory=list)
    repairs: list[RepairStep] = Field(default_factory=list)

    @model_validator(mode="after")
    def evidence_required(self) -> "EpisodeTrace":
        """Require supporting evidence for attributed failures."""
        if self.failure_stage is not None and not self.evidence:
            raise ValueError("stage attribution requires evidence")
        return self


class CreditScores(StrictModel):
    """Bounded lexical, spatial, and efficiency proxy scores."""

    scientific_rigor: float = Field(ge=0, le=1)
    quiz_retention: float = Field(ge=0, le=1)
    spatial_clean_rate: float = Field(ge=0, le=1)
    efficiency_score: float = Field(ge=0, le=1)
    stage_gradients: dict[str, list[str]] = Field(default_factory=dict)


class QuizItem(StrictModel):
    """A source-grounded question and expected evidence."""

    category: str
    question: str
    answer: str
    source_id: str = ""


class EvolutionPolicy(StrictModel):
    """Versioned pruning rules and design priors with evaluation status."""

    policy_id: str
    generation: int = Field(ge=0)
    archetype: Literal["cv_3d", "ai4science_bio", "llm_systems", "general"]
    layer1_pruning_rules: dict = Field(default_factory=dict)
    layer2_design_priors: dict = Field(default_factory=dict)
    scores: dict[str, float] = Field(default_factory=dict)
    parent_id: str | None = None
    mutation_rationale: str = ""
    evaluation_status: str = "baseline"
    evaluation_dataset: str = ""


class EvolutionRound(StrictModel):
    """Recorded proposals, accepted policies, and evaluation evidence."""

    generation: int
    timestamp: str
    traces_analyzed: int
    stage_gradients: dict[str, list[str]]
    proposed_mutations: list[dict]
    accepted_policies: list[str]
    pareto_frontier_ids: list[str]
    delta_summary: str
