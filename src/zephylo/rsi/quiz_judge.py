"""Source-grounded lexical verification with explicit stage critiques.

These deterministic proxy scores are not human scientific validation.
"""

from typing import Any, TYPE_CHECKING
import re
from html import unescape
from zephylo.contracts.telemetry import QuizItem, CreditScores
from zephylo.pipeline.brains import build_llm_paper_quiz, evaluate_closed_book_quiz

if TYPE_CHECKING:
    from zephylo.contracts.narrative import UnifiedNarrativeIR
    from zephylo.contracts.telemetry import SpatialReport, RepairStep
    from zephylo.pipeline.llm_client import LLMClient

CATEGORIES = [
    ("Core Thesis", "What is the core thesis?", r"abstract|introduc|thesis"),
    (
        "Primary Metric/Comparator",
        "What metric and comparator are actually reported?",
        r"accuracy|auc|baseline|improv|metric|%",
    ),
    (
        "Key Mechanism",
        "What mechanism is supported by the source?",
        r"method|mechanism|model|approach",
    ),
    (
        "Ablation/Trade-off",
        "What ablation or trade-off is reported?",
        r"ablat|trade.off|cost|efficien",
    ),
    ("Failure Boundary", "What limitation bounds the claim?", r"limit|fail|boundary|future"),
]


def build_paper_quiz(
    narrative_or_commitments: "UnifiedNarrativeIR | str",
    *,
    client: "LLMClient | None" = None,
) -> "list[QuizItem]":
    """Build grounded PaperQuiz items via Brain 4 or deterministic lexical fallback."""
    ir = narrative_or_commitments
    if hasattr(ir, "root"):
        evidence = [(node.text, ",".join(node.source_ids)) for node in ir.root.walk()]
    else:
        evidence = [
            (excerpt.strip(), "commitments")
            for excerpt in re.split(r"\n|(?<=[.!?])\s+", str(ir))
            if excerpt.strip()
        ]
    result = []
    for category, question, pattern in CATEGORIES:
        match = next(
            ((text, sid) for text, sid in evidence if re.search(pattern, text, re.I)), None
        )
        answer, sid = match or ("Not reported in extracted evidence", "")
        result.append(QuizItem(category=category, question=question, answer=answer, source_id=sid))
    if hasattr(ir, "root") and client is not None and not client.offline:
        return build_llm_paper_quiz(ir, client, result)
    return result


def evaluate_deliverable(
    artifact_text: "str",
    quiz: "list[QuizItem]",
    spatial_report: "SpatialReport | list[dict[str, Any]]",
    repair_steps: "list[RepairStep] | int",
    source_text: "str | None" = None,
    *,
    client: "LLMClient | None" = None,
) -> "CreditScores":
    """Score closed-book/lexical retention, numeric support, geometry, and repair cost."""
    visible = re.sub(
        r"<(?:style|script)\b[^>]*>.*?</(?:style|script)>", " ", artifact_text, flags=re.S | re.I
    )
    text = unescape(re.sub(r"<[^>]+>", " ", visible)).casefold()
    tokens = set(re.findall(r"\w+", text))
    gradients = {"extract": [], "plan": [], "render": []}
    retained = []
    for quiz_item in quiz:
        if not quiz_item.source_id:
            gradients["extract"].append(
                f"{quiz_item.category}: no grounded answer found; "
                "retain an explicit unreported boundary and inspect source pages."
            )
            retained.append(float("not reported" in text))
        else:
            words = set(re.findall(r"\w+", quiz_item.answer.casefold()))
            fraction = len(words & tokens) / max(1, len(words))
            retained.append(fraction)
            if fraction < 0.8:
                gradients["plan"].append(
                    f"{quiz_item.category}: only {fraction:.0%} lexical evidence retained; "
                    "protect its source-backed nucleus before pruning."
                )
    reports = spatial_report if isinstance(spatial_report, list) else [spatial_report]
    blockers = [
        report.blockers if hasattr(report, "blockers") else report.get("blockers", 0)
        for report in reports
    ]
    clean = sum(blocker_count == 0 for blocker_count in blockers) / max(1, len(blockers))
    steps = repair_steps if isinstance(repair_steps, int) else len(repair_steps)
    if any(blockers):
        gradients["render"].append(
            f"{sum(blockers)} measured blockers: reduce density, paginate, "
            "and remeasure after each atomic edit."
        )
    if steps:
        gradients["render"].append(
            f"{steps} repair attempts: lower initial word budget "
            "and use measured column balance before rendering."
        )
    # Unsupported numbers are caught only relative to quiz evidence, not inferred true.
    supported_numbers = set(
        re.findall(
            r"\b\d+(?:\.\d+)?%?",
            (
                source_text
                if source_text is not None
                else " ".join(quiz_item.answer for quiz_item in quiz)
            ),
        )
    )
    claimed_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%", text))
    unsupported = claimed_numbers - supported_numbers
    if unsupported:
        gradients["extract"].append(
            "Verify numeric claims against source: " + ", ".join(sorted(unsupported))
        )
    lexical_retention = sum(retained) / max(1, len(retained))
    quiz_retention, llm_critiques = evaluate_closed_book_quiz(
        artifact_text, quiz, client, lexical_retention
    )
    if llm_critiques:
        gradients["plan"].extend(llm_critiques)
    return CreditScores(
        scientific_rigor=max(0.0, 1.0 - len(unsupported) / max(1, len(claimed_numbers))),
        quiz_retention=quiz_retention,
        spatial_clean_rate=clean,
        efficiency_score=1 / (1 + steps),
        stage_gradients=gradients,
    )


class QuizCreditJudge:
    """Expose deterministic source-grounded quiz and credit helpers."""

    build_paper_quiz = staticmethod(build_paper_quiz)
    evaluate_deliverable = staticmethod(evaluate_deliverable)
