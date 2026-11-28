"""Source-linked evidence selection for the paper's narrative commitments."""

import json
import re
from pathlib import Path

from zephylo.narrative.talk_preferences import DEFAULT_AUDIENCE, DEFAULT_DURATION, DEFAULT_SLIDE_COUNT

METRIC = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:[%×]|x\b|ms\b|s\b|GB\b|points?\b|minutes?\b|seconds?\b)"
    r"|\b\d+\.\d+\b)", re.I
)
COMPARISON = re.compile(r"compar|baseline|versus|outperform|faster|speedup|improv|reduc|from .+ to ", re.I)
LIMIT = re.compile(
    r"\b(?:only|fail\w*|cannot|does not|do not|limited|restrict\w*|challeng\w*|bottleneck|scaled? beyond|prohibitive|single GPU|may also not)\b",
    re.I,
)
ASSUMPTION = re.compile(
    r"\b(?:assum\w*|given|inputs?|requires?|prerequisit\w*|under the|hardware)\b", re.I,
)


def source_sentences(text):
    """Join PDF wraps while retaining decimal points and source wording."""
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    text = " ".join(text.split())
    return [
        sentence for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z“])", text)
        if 7 <= len(sentence.split()) <= 95
    ]


def build_commitments(pack, sections, tables, out_dir: Path, client=None, *, target=DEFAULT_SLIDE_COUNT, audience=DEFAULT_AUDIENCE, duration=DEFAULT_DURATION, trees=None, figures=()):
    """Build a five-part contract grounded in extracted evidence."""
    records = {}
    groups = {name: [] for name in ("claims", "anchors", "assumptions", "boundaries")}

    def add(group, description, source_ids, **fields):
        key = f"{group}_{len(groups[group]) + 1}"
        records[key] = {"text": description, "source_ids": source_ids, **fields}
        groups[group].append(key)

    page_sentences = {
        source.id: source_sentences(source.excerpt) for source in pack.sources
    }
    for section in sections:
        if section["title"] == "Abstract & Overview":
            continue
        kind = section["kind"]
        for sentence in source_sentences(section["text"]):
            sources = section["source_ids"]
            sentence_head = " ".join(sentence.split()[:7])
            matching = [sid for sid in sources if any(
                sentence_head in item for item in page_sentences.get(sid, [])
            )]
            sources = matching or sources
            if kind in ("abstract", "intro", "conclusion") and re.match(
                r"We (?:present|introduce|propose|develop|show)|This (?:paper|work)", sentence
            ):
                add("claims", sentence, sources)
            if METRIC.search(sentence) and COMPARISON.search(sentence):
                add("anchors", sentence, sources, source_kind="prose")
            if kind == "method" and ASSUMPTION.search(sentence):
                add("assumptions", sentence, sources)
            source_requirement = re.match(r"^(?:Our (?:current |present )?(?:method|model|approach)|This)\b",
                                          sentence, re.I) and re.search(r"\brequires?\b", sentence, re.I)
            if kind in ("limitations", "conclusion") and (LIMIT.search(sentence) or source_requirement):
                add("boundaries", sentence, sources)
    for table in tables:
        rows = [
            row for row in table["rows"]
            if row[0] and any(re.fullmatch(r"[<>~≈∼]?\s*\d+(?:\.\d+)?%?s?", cell) for cell in row[1:])
        ]
        if len(rows) >= 2:
            add(
                "anchors", table["caption"], [table["source_id"]],
                source_kind="table", table_id=table["id"], headers=table["headers"],
                comparison_rows=rows,
            )

    if not groups["claims"]:
        abstract = next((section for section in sections if section["kind"] == "abstract"), sections[0])
        sentences = source_sentences(abstract["text"])
        if sentences:
            add("claims", sentences[0], abstract["source_ids"])
    assumptions = sorted(
        groups["assumptions"],
        key=lambda key: not bool(re.search(
            r"\b(?:given the inputs|we assume|we require|under the assumption)\b",
            records[key]["text"], re.I,
        )),
    )
    defaults = {
        "claims": groups["claims"][:2],
        "anchors": (
            [key for key in groups["anchors"] if records[key]["source_kind"] == "table"][:3]
            + [key for key in groups["anchors"] if records[key]["source_kind"] == "prose"][:5]
        ),
        "assumptions": assumptions[:4],
        "boundaries": groups["boundaries"][:4],
    }
    mode = "deterministic"
    reason = "offline_requested_or_provider_unavailable"
    abstract = next((s for s in sections if s["title"] == "Abstract"), sections[0])
    abstract_sentences = source_sentences(abstract["text"])
    core = (
        records[defaults["claims"][0]] if defaults["claims"]
        else {"text": next(iter(abstract_sentences), abstract["text"]), "source_ids": abstract["source_ids"]}
    )
    spine = []
    for label, kinds in (
        ("Problem", ("intro", "related")),
        ("Claim", ("abstract",)),
        ("Mechanism", ("method",)),
        ("Evidence", ("experiments", "ablation")),
        ("Scope and close", ("limitations", "conclusion")),
    ):
        matching = [s for s in sections if s["kind"] in kinds]
        best = next((s for s in matching if s["word_count"] >= 35), None)
        evidence = core if label == "Claim" else None
        if label == "Evidence" and defaults["anchors"]:
            evidence = records[defaults["anchors"][0]]
        if label == "Mechanism" and defaults["assumptions"]:
            evidence = records[defaults["assumptions"][0]]
        if label == "Scope and close" and defaults["boundaries"]:
            evidence = records[defaults["boundaries"][0]]
        if not evidence and best:
            sentences = source_sentences(best["text"])
            evidence = {"text": next(iter(sentences), best["text"]), "source_ids": best["source_ids"]}
        spine.append({"stage": label, **(evidence or {"text": "", "source_ids": []}),
                      "section_ids": [s["id"] for s in matching]})
    transitions = (
        "The research gap motivates the central claim.",
        "The claim raises the question of how the method works.",
        "The mechanism identifies what the evaluation needs to test.",
        "The observations define where the claim can be carried.",
        "Close by returning to the claim within its supported scope.",
    )
    for entry, transition in zip(spine, transitions):
        entry["handoff"] = transition
    result = {
        "title": pack.title, "mode": mode, "selection_status": reason,
        "core_claim": core,
        "quantitative_anchors": [records[key] for key in defaults["anchors"]],
        "method_assumptions": [records[key] for key in defaults["assumptions"]],
        "must_avoid": [
            {"text": "Do not extend the finding beyond this reported boundary. " + records[key]["text"],
             "source_ids": records[key]["source_ids"]}
            for key in defaults["boundaries"]
        ],
        "narrative_spine": spine,
        "missing_evidence": [group for group, keys in defaults.items() if not keys],
    }
    from zephylo.narrative.talk_contract import assemble_contract, contract_markdown

    assemble_contract(result, pack, sections, records, client, target, audience, duration)
    if trees is not None:
        from zephylo.narrative.commitment_coverage import bind_requirements
        bind_requirements(result, trees, tables, figures)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "commitments.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "commitments.md").write_text(contract_markdown(result), encoding="utf-8")
    return result
