"""Deterministic budget-aware, ancestor-preserving RST pruning."""

from zephylo.contracts.narrative import Mode, NarrativePlan, UnifiedNarrativeIR
from zephylo.narrative.commitment import CommitmentError, check_commitments

DEFAULT_BUDGETS = {Mode.SLIDE: 170, Mode.POSTER: 650, Mode.WEB: 2400, Mode.VIDEO: 320}


def prune(
    ir: UnifiedNarrativeIR,
    mode: Mode,
    word_budget: int | None = None,
    failure_priors: dict[str, float] | None = None,
) -> NarrativePlan:
    """Select an ancestor-preserving narrative within the word budget."""
    budget = DEFAULT_BUDGETS[mode] if word_budget is None else word_budget
    if budget <= 0:
        raise ValueError("word budget must be positive")
    fixed_content = (
        ir.source_pack.title
        + " "
        + " ".join(source.title + " " + source.locator for source in ir.source_pack.sources)
    ).casefold()
    if any(term.casefold() in fixed_content for term in ir.commitments.must_avoid):
        raise CommitmentError("forbidden phrase in required title or source attribution")
    nodes = list(ir.root.walk())
    by_id = {node.id: node for node in nodes}
    parents = {}
    for discourse_node in nodes:
        for child in discourse_node.children:
            parents[child.id] = discourse_node.id

    def ancestors(node_id: "str") -> "set[str]":
        """Collect the node and all required ancestor identifiers."""
        result = {node_id}
        while node_id in parents:
            node_id = parents[node_id]
            result.add(node_id)
        return result

    required = {ir.root.id}
    for node_id in ir.commitments.must_include:
        required |= ancestors(node_id)
    selected = set(required)

    def cost(ids: "set[str]") -> "int":
        """Sum the word costs for selected node identifiers."""
        return sum(by_id[index].word_cost for index in ids)

    if cost(selected) > budget:
        raise CommitmentError("required nuclei/commitments exceed budget; increase budget")
    check_commitments([by_id[index] for index in selected], ir.commitments)
    priors = failure_priors or {}
    ranked = sorted(
        nodes,
        key=lambda n: (n.role == "nucleus", n.priority - 100 * priors.get(n.relation, 0)),
        reverse=True,
    )
    for node in ranked:
        candidate = selected | ancestors(node.id)
        if cost(candidate) <= budget:
            try:
                check_commitments([by_id[index] for index in candidate], ir.commitments)
            except CommitmentError:
                continue
            selected = candidate
    # Flat render sequence: ancestry is encoded in source IR, never duplicated as children.
    kept = [node.model_copy(update={"children": []}) for node in nodes if node.id in selected]
    check_commitments(kept, ir.commitments)
    return NarrativePlan(
        mode=mode,
        title=ir.source_pack.title,
        nodes=kept,
        word_budget=budget,
        used_words=cost(selected),
        omitted_ids=[node.id for node in nodes if node.id not in selected],
        commitments=ir.commitments,
        sources=ir.source_pack.sources,
    )
