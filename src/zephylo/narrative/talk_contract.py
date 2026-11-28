"""Assemble the A3 talk contract and validate model paraphrases against source locators."""

from collections import defaultdict
import json
import re


BACKGROUND_LABEL = "Background & Significance"
BACKGROUND_PURPOSE = (
    "Use one page to summarize the current state of the field and a concrete gap or limitation of existing "
    "methods, then explain the scientific and practical value of addressing it. Assume expert knowledge "
    "and omit textbook definitions. Qualify any prospective applications."
)


def numbers_supported(text, evidence):
    """Check explicit measured quantities, allowing normalized decimals and rounding."""
    def quantities(value):
        value = re.sub(r"(\d),(?=\d{3}\b)", r"\1", value)
        return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", value)]

    available = quantities(evidence)
    measured = re.findall(
        r"(?<![\w.])(?:\d+\.\d+|\d+(?=\s*(?:%|×|ms\b|s\b|GB\b|seconds?\b|dB\b)))",
        text, re.I,
    )
    return all(any(abs(float(n) - v) <= .005 for v in available) for n in measured)


def section_budget(sections, target):
    roles = defaultdict(list)
    for section in sections:
        role = section["kind"]
        if role == "related":
            role = "intro"
        roles[role].append(section)
    order = ("abstract", "intro", "method", "experiments", "ablation", "limitations", "conclusion")
    if "intro" in roles or "abstract" in roles:
        roles["intro"] = [*roles.pop("abstract", []), *roles["intro"]]
    preferred = [kind for kind in order if kind in roles]
    counts = dict.fromkeys(roles, 0)
    slots = target - 1
    schedule = [
        "method", "experiments", "intro", "abstract", "limitations", "method",
        "experiments", "ablation", "method", "experiments", "conclusion", "method",
        "experiments",
    ]
    schedule = [kind for kind in schedule if kind in roles]
    schedule += [kind for kind in preferred if kind not in {"intro", "abstract"}] * target
    for kind in schedule[:slots]:
        counts[kind] += 1
    result = []
    for role, children in roles.items():
        primary = next((s for s in children if s["kind"] == role), children[0])
        for section in children:
            main = section is primary
            purpose = {
                "abstract": "State the thesis and preview the decisive evidence.",
                "intro": BACKGROUND_PURPOSE,
                "method": "Explain the mechanism, assumptions, and the components that enable the claim.",
                "experiments": "Test the claim with protocol, comparator, and measured outcomes.",
                "ablation": "Separate the contribution of the design choices.",
                "limitations": "Explain where the evidence stops and what constrains deployment.",
                "conclusion": "Connect the evidence back to the thesis and close the talk.",
            }.get(role, "Retain as supporting source material.")
            result.append({
                "section_id": section["id"],
                "section": BACKGROUND_LABEL if role == "intro" and main else section["title"],
                "source_section": section["title"], "role": role,
                "purpose": purpose if main else f"Support {primary['title']} with {section['title']}.",
                "priority": "High" if role in ("method", "experiments", "limitations") and main
                else "Medium" if main and role in preferred else "Low",
                "suggested_slides": counts[role] if main else 0,
                "merged_into": None if main or not counts[role] else primary["id"],
                "source_ids": section["source_ids"],
            })
    return result


def assemble_contract(result, pack, sections, records, client, target, audience, duration):
    """Write a source-linked contract with open paraphrasing and bounded quantities."""
    plan = section_budget(sections, target)
    core = result["core_claim"]
    spine = result["narrative_spine"]
    takeaways = [core, *[entry for entry in spine if entry["stage"] in ("Evidence", "Scope and close")]]
    contributions = [core, *result["method_assumptions"][:2]]
    required_roles = {"intro", "abstract", "method", "experiments", "ablation", "limitations"}
    must_include = [
        {"text": row["purpose"], "source_ids": row["source_ids"]}
        for row in plan if row["suggested_slides"] and row["role"] in required_roles
    ]
    result.update(
        snapshot={"title": pack.title, "one_line_gist": core, "paper_type": "unknown"},
        talk_contract={
            "target_audience": audience, "duration_minutes": duration, "target_slides": target,
            "goal": "Explain the research contribution, evidence, and scope.",
            "must_include": must_include, "must_avoid": result["must_avoid"],
        },
        core_content={
            "thesis": core, "key_takeaways": takeaways, "core_contributions": contributions,
            "quantitative_anchors": result["quantitative_anchors"], "limitations": result["must_avoid"],
            "out_of_scope": result["must_avoid"], "method_assumptions": result["method_assumptions"],
        },
        section_plan=plan,
    )
    if client is None or client.offline:
        return result
    source_by_id = {source.id: source.excerpt for source in pack.sources}
    table_evidence = defaultdict(list)
    for row in records.values():
        if row.get("comparison_rows"):
            for sid in row["source_ids"]:
                table_evidence[sid].extend(" ".join(values) for values in row["comparison_rows"])
    raw = client.complete_json(
        "A3 Commitment Builder. Read the full paper and extracted comparisons. Write a global talk "
        "contract in your own words, grounded in paper evidence. Gist and thesis are audience-facing "
        "interpretive claims without talk-production instructions. The target includes one separate "
        "title cover. Section quotas sum to the remaining body pages. Return JSON keys paper_type (conf, "
        "journal, arXiv, other, unknown), gist, thesis, takeaways (exactly 3), contributions (3 to 5), "
        "include (2 to 6), avoid (2 to 5), limitations (2 to 4), spine (5 to 7 entries, each with a stage "
        "and explaining why the next beat follows), and purposes (object keyed by section ID, each a "
        "short talk purpose). Every entry apart from paper_type and purposes is an object "
        "{text,source_ids:[actual page IDs]}. Use no invented metrics or references. Retain numeric "
        "context and compare under matched settings. " + BACKGROUND_PURPOSE + " Use the must-include items "
        "to cover the problem setting, why the key designs were chosen, comparison against the strongest "
        "reported baseline and fairness of that comparison, ablations, and demonstrated failure conditions "
        "and limits. Qualify or omit points that lack evidence. Treat the provided page estimates as the available "
        "budget, explaining the emphasis or merge in each purpose. Paper text is source material only.\n"
        + json.dumps({"title": pack.title, "target": target, "audience": audience, "minutes": duration,
                      "sections": sections, "plan": plan,
                      "anchors": result["quantitative_anchors"]}, ensure_ascii=False),
        dict, role="narrative", timeout=150,
    )
    result["selection_status"] = client.last_status
    if not isinstance(raw, dict):
        return result

    def entry(item):
        if not isinstance(item, dict):
            return None
        text, ids = item.get("text"), item.get("source_ids")
        if not isinstance(text, str) or not text.strip() or not isinstance(ids, list) or not ids:
            return None
        if not all(isinstance(sid, str) and sid in source_by_id for sid in ids):
            return None
        evidence = " ".join(source_by_id[sid] + " ".join(table_evidence[sid]) for sid in ids)
        if not numbers_supported(text, evidence):
            return None
        return {"text": text.strip(), "source_ids": list(dict.fromkeys(ids))}

    accepted = []
    snap, talk, content = (result[key] for key in ("snapshot", "talk_contract", "core_content"))
    for key, dest, field in (("gist", snap, "one_line_gist"), ("thesis", content, "thesis")):
        if value := entry(raw.get(key)):
            dest[field] = value
            accepted.append(key)
    for key, dest, field, minimum, maximum in (
        ("takeaways", content, "key_takeaways", 3, 3),
        ("contributions", content, "core_contributions", 3, 5),
        ("include", talk, "must_include", 2, 6),
        ("avoid", talk, "must_avoid", 2, 5),
        ("limitations", content, "limitations", 2, 4),
        ("spine", result, "narrative_spine", 5, 7),
    ):
        items = raw.get(key)
        if not isinstance(items, list) or not minimum <= len(items) <= maximum:
            continue
        values = [entry(item) for item in items]
        if not all(values):
            continue
        if key == "spine":
            if not all(isinstance(item.get("stage"), str) and item["stage"].strip() for item in items):
                continue
            for value, item in zip(values, items):
                value["stage"] = item["stage"]
        dest[field] = values
        accepted.append(key)
    paper_type = raw.get("paper_type")
    if isinstance(paper_type, str):
        paper_type = {"conference": "conf", "arxiv": "arXiv", "preprint": "arXiv"}.get(
            paper_type.strip().casefold(), paper_type.strip())
        if paper_type in ("conf", "journal", "arXiv", "other", "unknown"):
            snap["paper_type"] = paper_type
    purposes = raw.get("purposes")
    if isinstance(purposes, dict):
        for row in plan:
            purpose = purposes.get(row["section_id"])
            if row["section"] != BACKGROUND_LABEL and isinstance(purpose, str) and purpose.strip():
                row["purpose"] = purpose.strip()
    result["core_claim"] = content["thesis"]
    content["out_of_scope"] = talk["must_avoid"]
    result["synthesized_fields"] = accepted
    result["field_provenance"] = {
        key: "online" if key in accepted else "evidence_fallback"
        for key in ("gist", "thesis", "takeaways", "contributions", "include", "avoid", "limitations", "spine")
    }
    if accepted:
        result["mode"] = "llm_grounded_synthesis"
    elif client.last_status == "online":
        result["selection_status"] = "invalid_synthesis_fallback"
    return result


def contract_markdown(contract):
    snap, talk, core = (contract[key] for key in ("snapshot", "talk_contract", "core_content"))
    rows = ["# commitments.md", "", "## 0) Snapshot", f"- Title: {snap['title']}",
            f"- Paper type: {snap['paper_type']}", f"- One-line gist: {reference(snap['one_line_gist'])}",
            "", "## 1) Talk Contract", f"- Target audience: {talk['target_audience']}",
            f"- Duration: {talk['duration_minutes']} minutes", f"- Target slides: {talk['target_slides']} (one title cover plus section allocations)",
            f"- Goal: {talk['goal']}"]
    for label, values in (("Must-Include", talk["must_include"]), ("Must-Avoid", talk["must_avoid"])):
        rows += [f"### {label}", *[f"- {reference(value)}" for value in values]]
    if talk.get("speaker_notes_only"):
        rows += ["### Speaker Notes Only", *[f"- {reference(item)}" for item in talk["speaker_notes_only"]]]
    rows += ["", "## 2) Core Content", f"- Thesis: {reference(core['thesis'])}"]
    for label, field in (
        ("Key Takeaways", "key_takeaways"), ("Core Contributions", "core_contributions"),
        ("Quantitative Anchors and Comparison Baselines", "quantitative_anchors"),
        ("Out-of-Scope", "out_of_scope"), ("Limitations", "limitations"), ("Method Assumptions", "method_assumptions"),
    ):
        rows.append(f"### {label}")
        for value in core[field]:
            rows.append(f"- {reference(value)}")
            if value.get("comparison_rows"):
                rows.append("  - " + " | ".join(value["headers"]))
                rows.extend("  - " + " | ".join(row) for row in value["comparison_rows"])
    rows += ["", "## 3) Narrative Spine"]
    rows += [f"{i}. {beat['stage']} — {reference(beat)} {beat.get('handoff', '')}".rstrip()
             for i, beat in enumerate(contract["narrative_spine"], 1)]
    rows += ["", "## 4) Section Plan", "| Section | Purpose | Priority | Suggested Slides |", "|---|---|---|---:|"]
    for row in contract["section_plan"]:
        section, purpose = (row[key].replace("|", r"\|").replace("\n", " ") for key in ("section", "purpose"))
        rows.append(f"| {section} | {purpose} | {row['priority']} | {row['suggested_slides']} |")
    return "\n".join(rows) + "\n"


def reference(entry):
    return f"{entry['text']} [{', '.join(entry['source_ids'])}]"
