"""Evidence-backed stage attribution and cross-paper empirical priors."""

from collections import Counter
from zephylo.contracts.telemetry import EpisodeTrace


class ParetoArchive:
    """Retain nondominated episodes within comparable modalities."""

    def __init__(self) -> "None":
        """Initialize the instance and its local resources."""
        self.frontier: list[EpisodeTrace] = []

    @staticmethod
    def dominates(a: "EpisodeTrace", b: "EpisodeTrace") -> "bool":
        """Return whether the first candidate Pareto-dominates the second."""
        left_scores = (-a.spatial_blockers, a.quiz_score, a.fidelity, -a.cost)
        right_scores = (-b.spatial_blockers, b.quiz_score, b.fidelity, -b.cost)
        return all(
            left_score >= right_score for left_score, right_score in zip(left_scores, right_scores)
        ) and any(
            left_score > right_score for left_score, right_score in zip(left_scores, right_scores)
        )

    def add(self, candidate: EpisodeTrace) -> bool:
        """Add a nondominated episode and remove dominated comparable peers."""
        if any(episode.episode_id == candidate.episode_id for episode in self.frontier):
            raise ValueError("duplicate episode")
        # Only comparable canvas modes compete on the frontier.
        peers = [episode for episode in self.frontier if episode.mode == candidate.mode]
        if any(self.dominates(episode, candidate) for episode in peers):
            return False
        self.frontier = [
            episode
            for episode in self.frontier
            if episode.mode != candidate.mode or not self.dominates(candidate, episode)
        ] + [candidate]
        return True


def attribute_failure(
    *,
    spatial_blockers: int,
    quiz_score: float,
    extraction_error: bool = False,
    omitted_required: bool = False,
) -> str | None:
    """Attribute observed failures to extraction, planning, or rendering."""
    if spatial_blockers < 0 or not 0 <= quiz_score <= 1:
        raise ValueError("invalid observation")
    # TextGrad-style local critique, not an unverified causal or gradient claim.
    if extraction_error:
        return "extract"
    if omitted_required or quiz_score < 0.8:
        return "plan"
    if spatial_blockers:
        return "render"
    return None


def summarize(traces: list[EpisodeTrace]) -> dict:
    """Aggregate failure evidence and the empirical Pareto frontier."""
    counts = Counter(trace.failure_stage for trace in traces if trace.failure_stage)
    relations = Counter(
        trace.failure_relation
        for trace in traces
        if trace.failure_relation and trace.failure_stage == "plan"
    )
    episode_count = len(traces)
    archive = ParetoArchive()
    for trace in traces:
        archive.add(trace)
    return {
        "episodes": episode_count,
        "papers": len({trace.paper_id for trace in traces}),
        "failure_counts": dict(counts),
        "design_priors": {key: value / max(episode_count, 1) for key, value in counts.items()},
        "pruning_priors": {key: value / max(episode_count, 1) for key, value in relations.items()},
        "pareto_episode_ids": [trace.episode_id for trace in archive.frontier],
    }
