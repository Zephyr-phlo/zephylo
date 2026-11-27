"""Strict narrative contracts; source evidence remains distinct from claims."""

from enum import StrEnum
from typing import Literal, Iterator
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    """Base contract that rejects unknown fields and validates assignments."""

    model_config = ConfigDict(extra="forbid", strict=True, validate_assignment=True)


class Mode(StrEnum):
    """Supported publishing modalities."""

    SLIDE = "slide"
    POSTER = "poster"
    WEB = "web"
    VIDEO = "video"


class Source(StrictModel):
    """A cited excerpt and its source locator."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)


class SourcePack(StrictModel):
    """Paper metadata and the evidence available for grounded claims."""

    title: str = Field(min_length=1)
    sources: list[Source] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_sources(self) -> "SourcePack":
        """Reject duplicate evidence identifiers."""
        ids = [source.id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate source ids")
        return self


class CommitmentContract(StrictModel):
    """Required discourse nodes and forbidden content."""

    must_include: list[str] = Field(default_factory=list)
    must_avoid: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def disjoint(self) -> "CommitmentContract":
        """Reject empty, duplicate, or contradictory commitments."""
        if any(not term.strip() for term in self.must_include + self.must_avoid):
            raise ValueError("empty commitment")
        if len(set(self.must_include)) != len(self.must_include) or len(
            set(self.must_avoid)
        ) != len(self.must_avoid):
            raise ValueError("duplicate commitment")
        if set(self.must_include) & set(self.must_avoid):
            raise ValueError("contradictory commitments")
        return self


class DiscourseNode(StrictModel):
    """A source-grounded nucleus or satellite in the discourse tree."""

    id: str = Field(min_length=1)
    role: Literal["nucleus", "satellite"]
    relation: Literal["root", "evidence", "elaboration", "background", "limitation", "contrast"]
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)
    priority: int = Field(default=50, ge=0, le=100)
    children: list["DiscourseNode"] = Field(default_factory=list)

    def walk(self) -> "Iterator[DiscourseNode]":
        """Yield this node and its descendants in preorder."""
        yield self
        for child in self.children:
            yield from child.walk()

    @property
    def word_cost(self) -> int:
        """Count the title and body words charged to the budget."""
        return len((self.title + " " + self.text).split())


class UnifiedNarrativeIR(StrictModel):
    """Validated evidence, commitments, and hierarchical narrative."""

    source_pack: SourcePack
    commitments: CommitmentContract = Field(default_factory=CommitmentContract)
    root: DiscourseNode

    @model_validator(mode="after")
    def valid_tree(self) -> "UnifiedNarrativeIR":
        """Validate tree roles, identifiers, and source references."""
        if self.root.role != "nucleus" or self.root.relation != "root":
            raise ValueError("root must be a nucleus with root relation")
        nodes = list(self.root.walk())
        ids = [node.id for node in nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate discourse node ids")
        known = {source.id for source in self.source_pack.sources}
        for node in nodes:
            if node is not self.root and node.relation == "root":
                raise ValueError("only tree root may have root relation")
            if not set(node.source_ids) <= known:
                raise ValueError("unknown source reference")
        if not set(self.commitments.must_include) <= set(ids):
            raise ValueError("must_include references unknown nodes")
        return self


class NarrativePlan(StrictModel):
    """Budgeted, flattened discourse nodes selected for one modality."""

    mode: Mode
    title: str
    nodes: list[DiscourseNode] = Field(min_length=1)
    word_budget: int = Field(gt=0)
    used_words: int = Field(ge=0)
    omitted_ids: list[str]
    commitments: CommitmentContract
    sources: list[Source]

    @model_validator(mode="after")
    def consistent_budget(self) -> "NarrativePlan":
        """Validate word accounting and required node membership."""
        if self.used_words != sum(node.word_cost for node in self.nodes):
            raise ValueError("incorrect word accounting")
        if self.used_words > self.word_budget:
            raise ValueError("plan exceeds budget")
        ids = [node.id for node in self.nodes]
        if len(ids) != len(set(ids)) or not set(self.commitments.must_include) <= set(ids):
            raise ValueError("invalid plan membership")
        return self
