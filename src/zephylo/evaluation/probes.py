"""Measured spatial, visual, evidence and coherence checks for rendered artifacts."""

from html.parser import HTMLParser
from zephylo.evaluation.rendered_deck import measure_deck

from zephylo.narrative.slide_quality import visible_issues
from zephylo.library.visual_primitives import table_caption
from pathlib import Path
import re
import unicodedata

from zephylo.contracts.issues import Issue, ProbeReport, make_issue_id
from zephylo.contracts.narrative import Mode
from zephylo.pipeline.brains import evaluate_aesthetic_visual
from zephylo.spatial.engine import SpatialEngine


class _BodyEvidence(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_body = False
        self.in_footer = False
        self.text = []
        self.takeaways = []
        self.in_takeaway = False

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.in_body = True
        if tag == "footer":
            self.in_footer = True
        if tag == "p" and "takeaway" in dict(attrs).get("class", "").split():
            self.in_takeaway = True

    def handle_endtag(self, tag):
        if tag == "body":
            self.in_body = False
        if tag == "footer":
            self.in_footer = False
        if tag == "p":
            self.in_takeaway = False

    def handle_data(self, data):
        if self.in_body and not self.in_footer:
            self.text.append(data)
        if self.in_takeaway:
            self.takeaways.append(data)


def _metrics(text):
    values = re.findall(
        r"(?<![\w.])(\d+(?:\.\d+)?)\s*(%|×|x\b|ms\b|GB\b|s\b|seconds?\b|minutes?\b)",
        unicodedata.normalize("NFKC", text).casefold(),
    )
    return {(value, "s" if unit.startswith("second") else unit) for value, unit in values}


def _table_metrics(table):
    """Associate numeric cells with the units in their source header or row label."""
    found = set()
    headers = table.get("headers", [])
    for row in table.get("rows", []):
        if not row:
            continue
        for index, cell in enumerate(row):
            if index == 0 or not re.fullmatch(r"\d+(?:\.\d+)?", str(cell).strip()):
                continue
            header = headers[index] if index < len(headers) else ""
            unit = re.search(r"\((ms|s|GB|seconds?)\)", str(header) + " " + str(row[0]), re.I)
            if unit:
                found.update(_metrics(f"{cell} {unit[1]}"))
    return found


def run_all_probes(
    html_path: Path, mode: Mode | str, *, source_text=None, quiz=None,
    screenshot_path=None, references=None, client=None, slide_blueprint=None,
    engine=None, spatial_report=None,
) -> ProbeReport:
    """Measure local checks on every observation and optionally add a model review."""
    mode = Mode(mode)
    artifact = html_path.name
    issues = {}

    def add(probe, scope, kind, selector, message, severity="advisory", identity=None):
        issue_id = make_issue_id(artifact, probe, kind, identity or selector)
        issues[issue_id] = Issue(
            issue_id=issue_id, artifact=artifact, probe=probe, scope=scope,
            kind=kind, severity=severity, selector=selector, message=message,
        )

    spatial = spatial_report if spatial_report is not None else (engine or SpatialEngine()).check(html_path, mode)
    for violation in spatial.violations:
        scope = "typography" if violation.kind in ("font", "contrast") else "layout"
        peer = violation.message if violation.kind == "overlap" else ""
        add("spatial", scope, violation.kind, violation.selector, violation.message,
            "blocker" if violation.severity == "blocker" else "advisory",
            f"{violation.viewport}|{violation.selector}|{peer}")

    def measured(name, default=0.0):
        return min((value for key, value in spatial.measurements.items() if key.endswith(":" + name)), default=default)

    cover = slide_blueprint is not None and slide_blueprint.archetype == "title"
    expected_graphic = bool(slide_blueprint and (
        slide_blueprint.figure_paths or slide_blueprint.table_data or slide_blueprint.visual_element
    ))
    graphics = measured("visible_graphics")
    asset_ratio = measured("decoded_image_ratio", 1.0)
    occupied = measured("occupied_area_ratio")
    scores = {
        "spatial_clean_rate": float(spatial.blockers == 0),
        "visible_graphics": graphics,
        "image_decode_ratio": asset_ratio,
        "occupied_area_ratio": occupied,
    }
    if expected_graphic and not graphics:
        add("visual", "visual", "missing_graphic", "main", "Assigned graphic is absent from the rendered page.", "blocker")
    if occupied < (0.06 if cover else 0.10):
        add("visual", "visual", "low_occupancy", "[data-canvas]", f"Measured content area is {occupied:.1%}.")

    if slide_blueprint is not None and not cover:
        for code, selector in visible_issues(
            slide_blueprint.title, slide_blueprint.takeaway, slide_blueprint.bullets,
            slide_blueprint.visual_items, table_caption(slide_blueprint.table_data or {}),
        ):
            add("visual" if code == "repeated_visual_copy" else "content", "content", code, selector,
                f"Visible slide quality violation: {code}.", "blocker")
        card_ink = measured("visual_card_ink_ratio", 1.0)
        if card_ink < .045:
            add("visual", "layout", "empty_visual_card", ".ve-box",
                f"Minimum card text area is {card_ink:.1%}.", "blocker")
        if slide_blueprint.visual_element and occupied < .18 and card_ink < .10:
            add("visual", "layout", "underfilled_visual_page", "main",
                f"Measured visual page occupancy is {occupied:.1%}.", "blocker")

    document = _BodyEvidence()
    document.feed(html_path.read_text(encoding="utf-8"))
    text = " ".join(document.text)
    claimed = _metrics(text)
    if source_text is not None:
        source_metrics = _metrics(source_text)
        if slide_blueprint is not None and slide_blueprint.table_data:
            source_metrics |= _table_metrics(slide_blueprint.table_data)
        unsupported = claimed - source_metrics
        scores["metric_grounding"] = (len(claimed) - len(unsupported)) / max(1, len(claimed)) if claimed else 1.0
        scores["quantitative_claims_checked"] = float(len(claimed))
        for value, unit in sorted(unsupported):
            claim = f"{value} {unit}"
            add("content", "content", "unlocated_metric", "body",
                f"Could not locate the rendered metric {claim} in the source text.", identity=claim)
    if not text.strip():
        add("content", "content", "empty_content", "body", "No rendered textual content.", "blocker")
    if quiz:
        # Quiz scope differs by slide, so count matching evidence instead of grading every page against the entire paper.
        folded = " ".join(text.casefold().split())
        scores["quiz_evidence_matches"] = float(sum(" ".join(item.answer.casefold().split()) in folded for item in quiz))

    locators = measured("source_locators")
    scores["coherence_source_linkage"] = float(bool(locators))
    scores["coherence_visual_binding"] = float(not expected_graphic or bool(graphics))
    if not locators:
        add("coherence", "content", "missing_source", "footer", "No visible source locator.")
    if slide_blueprint is not None and not cover:
        if not expected_graphic:
            add("coherence", "visual", "text_only_slide", "main",
                "Slide has neither paper asset nor programmatic visual element.", "blocker")
        if not slide_blueprint.source_ids:
            add("coherence", "content", "missing_source_ids", "footer", "Slide blueprint has no source IDs.")
        if slide_blueprint.takeaway and slide_blueprint.takeaway not in text:
            add("coherence", "content", "missing_takeaway", "main", "The blueprint takeaway is missing from the page.", "blocker")

    if screenshot_path and screenshot_path.is_file() and client is not None and not client.offline:
        aesthetic = evaluate_aesthetic_visual(screenshot_path, references or [], mode, client)
        if aesthetic["status"] == "online":
            scores["aesthetic_score"] = float(aesthetic["aesthetic_score"])
        for message in aesthetic.get("critiques", [])[:3]:
            add("visual", "visual", "aesthetic_critique", "canvas", message, identity=message)

    return ProbeReport(artifact=artifact, issues=list(issues.values()), scores=scores)
