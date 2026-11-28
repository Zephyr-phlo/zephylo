"""Four-probe unified evaluator (ReDeck-inspired): spatial, visual, content, coherence."""

from pathlib import Path
from typing import Any, TYPE_CHECKING

from zephylo.contracts.issues import Issue, ProbeReport, make_issue_id
from zephylo.contracts.narrative import Mode
from zephylo.pipeline.brains import evaluate_aesthetic_visual
from zephylo.rsi.quiz_judge import evaluate_deliverable
from zephylo.spatial.engine import SpatialEngine

if TYPE_CHECKING:
    from zephylo.contracts.blueprint import SlideBlueprint
    from zephylo.contracts.telemetry import QuizItem
    from zephylo.pipeline.llm_client import LLMClient


def run_all_probes(
    html_path: "Path",
    mode: "Mode | str",
    *,
    source_text: "str | None" = None,
    quiz: "list[QuizItem] | None" = None,
    screenshot_path: "Path | None" = None,
    references: "list[Path] | None" = None,
    client: "LLMClient | None" = None,
    slide_blueprint: "SlideBlueprint | None" = None,
    engine: "SpatialEngine | None" = None,
) -> "ProbeReport":
    """Run deterministic spatial, content, coherence, and optional VLM aesthetic probes."""
    resolved_mode = Mode(mode)
    artifact = html_path.name
    issues: list[Issue] = []
    scores: dict[str, float] = {}

    # Probe 1: Deterministic Chromium Spatial Geometry
    spatial = (engine or SpatialEngine()).check(html_path, resolved_mode)
    scores["spatial_clean_rate"] = 1.0 if spatial.blockers == 0 else 0.0
    for violation in spatial.violations:
        scope = "typography" if violation.kind in ("font", "contrast") else "layout"
        issues.append(
            Issue(
                issue_id=make_issue_id(artifact, "spatial", violation.kind, violation.selector),
                artifact=artifact,
                probe="spatial",
                scope=scope,
                kind=violation.kind,
                severity=violation.severity,
                selector=violation.selector,
                message=violation.message,
            )
        )

    # Probe 2: Source Grounding & Closed-Book Content Fidelity
    html_text = html_path.read_text(encoding="utf-8", errors="ignore")
    if quiz:
        credit = evaluate_deliverable(
            html_text, quiz, spatial, 0, source_text=source_text, client=client
        )
        scores["scientific_rigor"] = credit.scientific_rigor
        scores["quiz_retention"] = credit.quiz_retention
        for stage, msgs in credit.stage_gradients.items():
            for idx, msg in enumerate(msgs[:3]):
                issues.append(
                    Issue(
                        issue_id=make_issue_id(artifact, "content", f"{stage}_{idx}", stage),
                        artifact=artifact,
                        probe="content",
                        scope="content",
                        kind=f"content_{stage}",
                        severity="advisory",
                        selector=stage,
                        message=msg,
                    )
                )

    # Probe 3: Visual Aesthetic Probe (VLM when online + screenshot available)
    if screenshot_path and screenshot_path.is_file() and client is not None and not client.offline:
        aesthetic = evaluate_aesthetic_visual(
            screenshot_path, references or [], resolved_mode, client
        )
        scores["aesthetic_score"] = float(aesthetic["aesthetic_score"])
        for idx, critique in enumerate(aesthetic.get("critiques", [])[:3]):
            issues.append(
                Issue(
                    issue_id=make_issue_id(artifact, "visual", f"aesthetic_{idx}", "canvas"),
                    artifact=artifact,
                    probe="visual",
                    scope="visual",
                    kind="aesthetic_critique",
                    severity="advisory",
                    selector="canvas",
                    message=critique,
                )
            )

    # Probe 4: Narrative & Visual-Gap Coherence Probe
    if slide_blueprint is not None and slide_blueprint.template_id != "T19_TitleSection":
        has_visual = bool(
            slide_blueprint.figure_paths
            or slide_blueprint.table_data
            or slide_blueprint.visual_element
        )
        if not has_visual:
            issues.append(
                Issue(
                    issue_id=make_issue_id(artifact, "coherence", "text_only_slide", "main"),
                    artifact=artifact,
                    probe="coherence",
                    scope="visual",
                    kind="text_only_slide",
                    severity="blocker",
                    selector="main",
                    message="Slide has neither paper asset nor programmatic visual element",
                )
            )
        if not slide_blueprint.source_ids:
            issues.append(
                Issue(
                    issue_id=make_issue_id(artifact, "coherence", "missing_source", "footer"),
                    artifact=artifact,
                    probe="coherence",
                    scope="content",
                    kind="missing_source",
                    severity="advisory",
                    selector="footer",
                    message="Slide lacks explicit source_ids attribution",
                )
            )

    return ProbeReport(artifact=artifact, issues=issues, scores=scores)
