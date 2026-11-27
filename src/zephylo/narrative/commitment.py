"""Zephylo commitment: publishing components and layer interfaces."""

from zephylo.contracts.narrative import CommitmentContract, DiscourseNode


class CommitmentError(ValueError):
    """Raised when selected content violates narrative commitments."""

    pass


def check_commitments(nodes: list[DiscourseNode], contract: CommitmentContract) -> None:
    """Reject missing required nodes and forbidden content."""
    ids = {node.id for node in nodes}
    missing = set(contract.must_include) - ids
    corpus = "\n".join(node.title + " " + node.text for node in nodes).casefold()
    avoided = [term for term in contract.must_avoid if term.casefold() in corpus or term in ids]
    if missing or avoided:
        raise CommitmentError(
            f"missing required nodes: {sorted(missing)}; forbidden content: {avoided}"
        )
