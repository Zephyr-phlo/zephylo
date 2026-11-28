"""Independent A6–A8 agents and a transactional outline editor."""

from collections import Counter
from copy import deepcopy
import json

from zephylo.narrative.commitment_cards import commitment_card_selector
from zephylo.narrative.commitment_coverage import place_requirements
from zephylo.narrative.contract_planner import copy_valid, plan_contract_deck
from zephylo.narrative.editorial import editorial_pass
from zephylo.narrative.rst_hierarchy import leaves
from zephylo.narrative.talk_preferences import notes_instruction, notes_range, talk_delivery
from zephylo.narrative.slide_quality import bullet_parts, similarity, visible_copy, visible_issues, words
from zephylo.narrative.talk_contract import BACKGROUND_LABEL, BACKGROUND_PURPOSE, numbers_supported
from zephylo.library.result_exhibits import OWN_ROW, QUANTITY, comparison_chart, quantitative_title
from zephylo.library.visual_primitives import table_excerpt

DIMENSIONS = ("commitment_alignment", "global_flow", "section_balance", "slide_coherence",
              "redundancy_gaps", "coverage_sanity")
OPERATIONS = {"merge", "split", "reorder", "tighten", "align_commitment"}
COPY_FIELDS = ("title", "takeaway", "bullets", "speaker_notes", "rationale")


BACKGROUND_REVIEW = (
    "Independently inspect the single slide with role intro. "
    "Return background_coverage:{background_gap,significance} in addition to the other required fields. "
    "For each field provide a distinct, verbatim substantive excerpt from the visible title, takeaway, or bullets "
    "of that slide, or null if the requirement is missing, vague, or unsupported by the cited evidence. "
    "For background_gap look for specific field context and a gap in existing methods. For significance look for "
    "the scientific and application value of solving that gap, with appropriate qualifications. "
    "Copy neither bullet labels nor speaker notes. Flag each missing part as requiring repair. "
)


def background_findings(slides, coverage):
    """Require both reviewer evidence excerpts to appear on the intro slide itself."""
    slide = next((slide for slide in slides if slide.get("role") == "intro"), None)
    if slide is None:
        return []
    coverage = coverage if isinstance(coverage, dict) else {}
    visible_text = [slide["title"], slide["takeaway"], *(bullet_parts(text)[1] for text in slide["bullets"])]
    visible = [words(visible_copy(text)) for text in visible_text]
    findings = []
    seen = set()
    for key, label in (("background_gap", "field context and a concrete gap in existing methods"),
                       ("significance", "the scientific and practical value of addressing the gap")):
        quote = coverage.get(key)
        tokens = tuple(words(visible_copy(quote))) if isinstance(quote, str) else ()
        if len(tokens) >= 4 and tokens not in seen and any(
            tuple(line[i:i + len(tokens)]) == tokens for line in visible for i in range(len(line) - len(tokens) + 1)
        ):
            seen.add(tokens)
            continue
        findings.append({"severity": "high", "issue": f"{BACKGROUND_LABEL} requires visible evidence of {label}.",
                         "targets": [slide["slide_id"]], "check": key})
    return findings



def apply_result_story(slides, contract, tables):
    """Surface grounded quantities before independent review."""
    for slide in slides[1:]:
        if slide["role"] not in ("experiments", "ablation"):
            continue
        table = next((tables[ref["id"]] for ref in slide["matched_tables"] if ref["id"] in tables), None)
        title = quantitative_title(slide["title"], slide["takeaway"], table)
        slide["title"] = title
    closing = slides[-1]
    if closing.get("role") not in ("conclusion", "limitations"):
        return
    anchors = contract.get("quantitative_anchors", [])
    existing = [bullet for bullet in closing["bullets"] if QUANTITY.search(bullet)]
    if len(existing) >= 3:
        return
    support = closing.setdefault("evidence_takeaways", {})
    for anchor in anchors:
        rows = anchor.get("comparison_rows", [])
        author_rows = [row for row in rows if row and OWN_ROW.search(row[0])]
        baseline_rows = [row for row in rows if row and not OWN_ROW.search(row[0])]
        chart = comparison_chart({"headers": anchor.get("headers", []),
                                  "rows": author_rows[:1] + baseline_rows[:1]})
        if chart:
            first, other = chart["own"].index(True), chart["own"].index(False)
            claim = (f'**{chart["metric"]}:** {chart["labels"][first]} {chart["raw"][first]} vs '
                     f'{chart["labels"][other]} {chart["raw"][other]}.')
        else:
            text = visible_copy(anchor["text"])
            if anchor.get("source_kind") != "prose" or not QUANTITY.search(text) or not text.endswith("."):
                continue
            if len(words(text)) > 19:
                lead, split, _ = text.partition("; ")
                if not (split and QUANTITY.search(lead) and len(words(lead)) <= 19):
                    continue
                text = lead.rstrip(".") + "."
            claim = "**Reported result:** " + text
        if visible_issues("", "", [claim]) or not any(character.isdigit() for character in claim):
            continue
        if any(words(claim) == words(item) for item in [*closing["bullets"], *support]):
            continue
        support[claim] = anchor["source_ids"]
        if len(set(support) | set(existing)) >= 3:
            break
    if support:
        original = [bullet for bullet in closing["bullets"] if bullet not in existing and bullet not in support]
        numeric = list(dict.fromkeys([*existing, *support]))[:3]
        remaining = original[:max(0, 4 - len(numeric))]
        if len(remaining) < len(original):
            notes = " ".join(bullet_parts(bullet)[1] for bullet in original[len(remaining):])
            closing["speaker_notes"] += " " + notes
        closing["bullets"] = [*numeric, *remaining]
        closing["source_ids"] = list(dict.fromkeys(closing["source_ids"] + [
            sid for claim in numeric for sid in support.get(claim, [])
        ]))


def overview(slides):
    keys = ("slide_number", "slide_id", "role", "paragraph_ids", "support_paragraph_ids", "source_ids", "visual_items", *COPY_FIELDS)
    return [{key: slide[key] for key in keys if key in slide} for slide in slides]


def structured_fixes(items, slides, *, require_issue=True):
    known = {slide["slide_id"] for slide in slides[1:]}
    if not isinstance(items, list):
        return []
    return [row for row in items if isinstance(row, dict)
            and isinstance(row.get("operation"), str) and row["operation"] in OPERATIONS
            and isinstance(row.get("targets"), list) and row["targets"]
            and all(isinstance(key, str) and key in known for key in row["targets"])
            and (not require_issue or isinstance(row.get("issue"), str) and row["issue"].strip())]


def apply_operations(slides, operations, paragraphs, evidence, section_sources, paragraph_sources=None,
                     section_assets=None):
    """Apply one transaction, preserving the cover and the selected EDU inventory."""
    proposed = deepcopy(slides)
    paragraph_sources = paragraph_sources or {}
    section_assets = section_assets or {}
    applied = []
    rejected = []
    for operation in operations:
        targets = operation["targets"]
        by_id = {slide["slide_id"]: i for i, slide in enumerate(proposed)}
        op = operation["operation"]
        outputs = operation.get("outputs")
        if any(key not in by_id for key in targets) or len(set(targets)) != len(targets):
            rejected.append({"operation": op, "targets": targets, "reason": "stale or duplicate targets"})
            continue
        indices = [by_id[key] for key in targets]
        before = [proposed[i] for i in indices]
        after = []
        if op == "reorder":
            before_id = operation.get("before_id")
            if len(indices) != 1 or not isinstance(before_id, str) or before_id not in by_id:
                rejected.append({"operation": op, "targets": targets, "reason": "invalid destination"})
                continue
            destination = by_id[before_id]
            moved_index = indices[0]
            if destination > 0 and destination != indices[0]:
                moved = proposed.pop(indices[0])
                proposed.insert(destination - (indices[0] < destination), moved)
                moved_index = proposed.index(moved)
            if moved_index != indices[0]:
                applied.append({"slide": indices[0]+1, "field": "order", "operation": op,
                                "before": indices[0]+1, "after": moved_index+1})
            else:
                rejected.append({"operation": op, "targets": targets, "reason": "position unchanged"})
            continue
        derived = ((op in ("tighten", "split") and len(before) == 1)
                   or op == "align_commitment"
                   or (op == "merge" and len(before) >= 2 and len({s["role"] for s in before}) == 1))
        expected = 2 if op == "split" else len(before) if op == "align_commitment" else 1
        if derived and isinstance(outputs, list) and len(outputs) == expected:
            inventory = Counter(pid for slide in before for pid in slide["paragraph_ids"])
            for index, row in enumerate(outputs):
                if not isinstance(row, dict):
                    break
                predecessor = before[index] if op == "align_commitment" else before[0]
                ids = row.get("paragraph_ids", predecessor["paragraph_ids"] if op in ("tighten", "align_commitment") else [])
                if not isinstance(ids, list) or not ids or any(not isinstance(pid, str) or pid not in paragraphs for pid in ids):
                    break
                support = row.get("support_paragraph_ids", predecessor.get("support_paragraph_ids", []))
                if not isinstance(support, list) or any(not isinstance(pid, str) or pid not in paragraphs for pid in support):
                    break
                cited = list(dict.fromkeys([*ids, *support]))
                candidate = {**predecessor, **{key: row[key] for key in COPY_FIELDS if key in row}}
                if not copy_valid(candidate, evidence(cited)):
                    break
                candidate["paragraph_ids"] = ids
                if support:
                    candidate["support_paragraph_ids"] = list(dict.fromkeys(pid for pid in support if pid not in ids))
                candidate["editorial_validated"] = True
                cards = row.get("cards")
                if isinstance(cards, list) and len(cards) <= 3 and all(
                    isinstance(card, dict) and all(isinstance(card.get(key), str) and 0 < len(card[key]) <= 100
                                                  for key in ("label", "sublabel"))
                    and numbers_supported(card["label"] + " " + card["sublabel"], evidence(cited))
                    for card in cards
                ):
                    candidate["visual_items"] = cards
                unique_cards = {tuple(words(str(item.get("sublabel", "")))): item
                                for item in candidate.get("visual_items", [])}
                candidate["visual_items"] = [item for item in unique_cards.values()
                                             if not visible_issues(candidate["title"], candidate["takeaway"], [], [item])]
                if op == "split" and index:
                    candidate.update(slide_id=f"{targets[0]}.split", matched_figures=[], matched_tables=[],
                                     visual_items=[], visual_element="callout_cards")
                    if candidate["slide_id"] in by_id:
                        break
                ids_by_section = list(dict.fromkeys(pid.rsplit("_", 1)[0] for pid in ids))
                for field, key in (("table_id", "matched_tables"), ("figure_ids", "matched_figures")):
                    if row.get(field) is None:
                        continue
                    refs = {ref["id"]: ref for sid in ids_by_section for ref in section_assets.get(sid, {}).get(key, [])}
                    requested = row[field]
                    if field == "table_id":
                        requested = [requested] if isinstance(requested, str) else []
                    if isinstance(requested, list) and all(isinstance(v, str) and v in refs for v in requested):
                        candidate[key] = [refs[ref] for ref in dict.fromkeys(requested)]
                        if requested:
                            other = "matched_figures" if field == "table_id" else "matched_tables"
                            candidate[other] = []
                if (op in ("merge", "split") or ids != predecessor["paragraph_ids"] or support
                        or any(key in row for key in ("table_id", "figure_ids"))):
                    candidate["section_ids"] = ids_by_section
                    candidate["section_id"] = ids_by_section[0]
                    candidate["source_ids"] = list(dict.fromkeys(
                        [ref["source_id"] for key in ("matched_figures", "matched_tables")
                         for ref in candidate[key] if ref.get("source_id")]
                        + [sid for pid in cited for sid in paragraph_sources.get(pid, section_sources[pid.rsplit("_", 1)[0]])]
                    ))
                after.append(candidate)
            if len(after) != expected or Counter(pid for slide in after for pid in slide["paragraph_ids"]) != inventory:
                after = []
        if not after or before == after:
            rejected.append({"operation": op, "targets": targets, "reason": "no grounded, inventory-preserving change"})
            continue
        if op == "align_commitment":
            for index, replacement in zip(indices, after):
                proposed[index] = replacement
        else:
            for index in sorted(indices, reverse=True):
                proposed.pop(index)
            proposed[min(indices):min(indices)] = after
        structural = op in ("merge", "split") or any(
            previous["paragraph_ids"] != current["paragraph_ids"] for previous, current in zip(before, after)
        )
        applied.append({"slide": min(indices)+1, "field": "structure" if structural else "copy",
                        "operation": op, "before": [{**row, "exhibits": [ref["id"] for ref in slide["matched_tables"] + slide["matched_figures"]]}
                                   for row, slide in zip(overview(before), before)],
                        "after": [{**row, "exhibits": [ref["id"] for ref in slide["matched_tables"] + slide["matched_figures"]]}
                                  for row, slide in zip(overview(after), after)]})
    for i, slide in enumerate(proposed, 1):
        slide["slide_number"] = i
    return proposed, applied, rejected


def apply_budgeted_operations(slides, operations, paragraphs, evidence, section_sources,
                              paragraph_sources, section_assets, quotas, inseparable):
    """Reject an invalid structural batch without dropping independent edits."""
    inputs = (paragraphs, evidence, section_sources, paragraph_sources, section_assets)
    candidate, changes, rejected = apply_operations(slides, operations, *inputs)
    def valid(deck):
        partitions = [set(slide["paragraph_ids"]) for slide in deck[1:]]
        return (Counter(slide["role"] for slide in deck[1:]) == Counter(quotas)
                and all(sum(bool(group & part) for part in partitions) <= 1 for group in inseparable))

    if valid(candidate):
        return candidate, changes, rejected

    independent = [row for row in operations if row["operation"] in ("tighten", "align_commitment", "reorder")]
    structural = [{"operation": row["operation"], "targets": row["targets"],
                   "reason": "section budget or same-unit constraint"} for row in operations if row not in independent]
    retained, changes = slides, []
    for row in independent:
        candidate, edits, edits_rejected = apply_operations(retained, [row], *inputs)
        if valid(candidate):
            retained = candidate
            changes.extend(edits)
            structural.extend(edits_rejected)
        else:
            structural.append({"operation": row["operation"], "targets": row["targets"],
                               "reason": "same-unit constraint"})
    return retained, changes, structural


def focused_repair(slides, fixes, paragraphs, evidence, client):
    """Ask A7 for one constrained patch backed by explicitly named corroborating EDUs."""
    if not fixes:
        return None
    target_ids = fixes[0].get("targets", [])
    target = next((slide for key in target_ids for slide in slides[1:] if slide["slide_id"] == key), None)
    if target is None:
        return None
    relevant_fixes = [fix for fix in fixes if target["slide_id"] in fix.get("targets", [])]
    query = set(words(" ".join(str(fix.get(field, "")) for fix in relevant_fixes
                               for field in ("issue", "details", "action"))))
    terms = {token[:6] for token in query if len(token) >= 5}
    tokens_by_paragraph = {pid: {token[:6] for token in words(text) if len(token) >= 5}
                           for pid, text in paragraphs.items()}
    frequencies = Counter(token for tokens in tokens_by_paragraph.values() for token in tokens)
    ranked = sorted(paragraphs, key=lambda pid: sum(
        1 / frequencies[token] for token in sorted(terms & tokens_by_paragraph[pid])), reverse=True)
    focus = {key: paragraphs[key] for key in ranked[:14]}
    raw = client.complete_json(
        "A7 focused evidence repair. Write one concrete audience-facing revision of this single slide "
        "to resolve its Judge findings. Return JSON with title, takeaway, bullets, speaker_notes, rationale, "
        "support_paragraph_ids and optional cards. Keep primary paragraph_ids and table unchanged. "
        "Use at most three bullets, each at most 20 words, with **Keyword:** anchors. "
        "Give the actual experimental comparison in a visible bullet, with its benchmark, measure and "
        "configuration. Use the notes for the protocol and transition. Do not leave editing instructions. "
        "Cite corroborating paragraphs by their exact IDs in support_paragraph_ids. "
        "Preserve other central claims that remain relevant.\n" + json.dumps({
            "slide": overview([target])[0], "judge_findings": relevant_fixes,
            "local_evidence": evidence(target["paragraph_ids"] + target.get("support_paragraph_ids", [])),
            "corroborating_paragraphs": focus,
        }, ensure_ascii=False),
        dict, role="narrative", timeout=125,
    )
    if not isinstance(raw, dict) or not raw:
        return None
    raw.pop("paragraph_ids", None)
    return {"operation": "align_commitment", "targets": [target["slide_id"]], "outputs": [raw]}


def valid_judgment(raw):
    if not isinstance(raw, dict) or raw.get("decision") not in ("pass", "revise"):
        return False
    values = raw.get("dimension_scores")
    fixes, flags = raw.get("must_fix"), raw.get("green_flags")
    def score(value):
        return type(value) in (int, float) and 0 <= value <= 10
    return (
        score(raw.get("score")) and isinstance(values, dict) and set(values) == set(DIMENSIONS)
        and all(score(value) for value in values.values())
        and isinstance(fixes, list) and all(isinstance(f, dict) and f.get("severity") in ("high", "medium", "low")
                                           and isinstance(f.get("issue"), str) for f in fixes)
        and isinstance(flags, list) and all(isinstance(flag, str) for flag in flags)
    )


def release_passes(judge):
    """A high-risk finding always vetoes release, regardless of the overall score."""
    return judge["decision"] == "pass" and judge["score"] >= 7.5 and not any(
        fix["severity"] == "high" for fix in judge["must_fix"])



def ask_narrative_judge(client, markdown, packet):
    return client.complete_json(
        "A8 Independent Narrative Judge. Evaluate the revised deck independently against the full "
        "Markdown talk commitment and cited EDU evidence. Return JSON {score:0–10,decision:'pass' "
        "or 'revise',dimension_scores:{all six keys},must_fix:[{severity:'high'/'medium'/'low',issue, "
        "details,action,targets:[stable slide_id],requirement_id (when linked to a contract requirement)}],"
        "green_flags:[specific positive findings],summary}. "
        f"Six dimension keys: {DIMENSIONS}. Reject unsupported results, major commitment omissions or "
        "broken progression. Pass only when score is at least 7.5 and there is no high severity must_fix. "
        "Treat critique as context and independently verify whether the revised artifact resolved it. "
        "When exhibit_binding is layout_composer, figures, visible_tables and visible_charts are the complete "
        "paper exhibit inventory on each slide. Check actual chart series or displayed table rows. "
        "A prior finding or an EDU reference does not imply an exhibit is still displayed. "
        + BACKGROUND_REVIEW + "\n"
        + markdown + "\n" + json.dumps(packet, ensure_ascii=False),
        dict, role="narrative_judge", timeout=150,
    )


def check_independent_judgment(raw, slides):
    """Apply shared A8 evidence checks before any generation-specific gates."""
    findings = (background_findings(slides, raw.get("background_coverage"))
                if any(slide.get("role") == "intro" for slide in slides)
                else [{"severity": "high", "issue": f"The deck lacks a {BACKGROUND_LABEL} page."}])
    result = {**raw, "must_fix": [*raw["must_fix"], *findings]}
    result["independent_passed"] = release_passes(result)
    return result


def supplement_speaker_notes(draft, evidence, low, high):
    """Complete short notes using distinct, intact sentences from linked evidence."""
    from zephylo.narrative.commitment_builder import source_sentences
    import re

    lines = [line for line in re.split(r"(?<=[.!?])\s+(?=[A-Z])", draft) if line.strip()]
    if len(words(draft)) > high:
        kept = []
        for line in lines:
            if len(words(" ".join([*kept, line]))) > high:
                break
            kept.append(line)
        if len(words(" ".join(kept))) >= low:
            return " ".join(kept) + ("" if kept[-1][-1] in ".!?" else ".")
        return draft
    # The evidence pack ends with structured exhibit JSON. It is kept for numeric
    # validation but excluded from the spoken fallback.
    text = evidence.split(" [{", 1)[0].split(" []", 1)[0]
    for candidate in source_sentences(visible_copy(text)):
        if not candidate.endswith((".", "!", "?")) or not 8 <= len(words(candidate)) <= 48:
            continue
        if any(mark in candidate for mark in ("{", "}", "[", "]", " ∈ ", " = ")) or any(
            similarity(candidate, line) > .55 for line in lines
        ):
            continue
        insert_at = len(lines)
        if lines and re.match(r"^(?:Next|Now|With that|This leads)", lines[-1], re.I):
            insert_at -= 1
        extended = [*lines[:insert_at], candidate, *lines[insert_at:]]
        length = len(words(" ".join(extended)))
        if length > high:
            continue
        lines = extended
        if length >= min(high, low + 12):
            break
    return " ".join(lines) or draft


def prepare_speaker_notes(slides, contract, client, evidence):
    """Regenerate incomplete notes using the linked paper evidence before A6 review."""
    low, high = notes_range(contract)
    targets = {slide["slide_id"]: slide for slide in slides if not low <= len(words(slide["speaker_notes"])) <= high}
    if not targets and sum(len(words(s["speaker_notes"])) for s in slides) / 140 < contract["duration_minutes"] * .85:
        targets = {s["slide_id"]: s for s in slides if len(words(s["speaker_notes"])) < min(high, low + 12)}
    if not targets:
        return []
    context = {sid: {"title": slide["title"], "takeaway": slide["takeaway"],
                     "draft_notes": slide["speaker_notes"], "evidence": evidence(slide)} for sid, slide in targets.items()}
    raw = client.complete_json(
        "A7 Speaker Notes. Complete the speaking script for the selected slides. "
        + notes_instruction(contract)
        + "Treat supplied evidence as source material. Preserve caveats and comparisons. Avoid repeating the title "
        "and avoid editorial directions. Return {notes:{slide_id:string}} for the exact supplied IDs.\n"
        + json.dumps(context, ensure_ascii=False),
        dict, role="narrative", timeout=180,
    )
    notes = raw.get("notes") if isinstance(raw, dict) else None
    if not isinstance(notes, dict):
        notes = {}
    changes = []
    for sid, slide in targets.items():
        candidate = notes.get(sid)
        grounding = context[sid]["evidence"]
        before = slide["speaker_notes"]
        if not isinstance(candidate, str) or not numbers_supported(candidate, grounding):
            candidate = before
        candidate = supplement_speaker_notes(candidate, grounding, low, high)
        if not low <= len(words(candidate)) <= high:
            supplemented = supplement_speaker_notes(before, grounding, low, high)
            if low <= len(words(supplemented)) <= high:
                candidate = supplemented
        if low <= len(words(candidate)) <= high and candidate.strip() != before:
            changes.append({"slide": slide["slide_number"], "field": "speaker_notes", "operation": "tighten",
                            "before": before, "after": candidate.strip()})
            slide["speaker_notes"] = candidate.strip()
    return changes


def review_contract_deck(title, trees, assets, contract, markdown, tables, client, max_rounds, resume,
                         on_checkpoint=None, seed_outline=None, bind_exhibits=None):
    slides, planning, paragraphs, evidence = plan_contract_deck(
        title, trees, assets, contract, markdown, tables, None if seed_outline else client,
    )
    history = []
    online = client is not None and not client.offline
    section_sources = {tree["section_id"]: tree["source_ids"] for tree in trees}
    paragraph_sources = {pid: sources for tree in trees for pid, sources in tree.get("paragraph_sources", {}).items()}
    inseparable = [set(leaves(tree, node)) for tree in trees for node, group in tree["groups"].items()
                   if group["relation"] == "same-unit"]
    target = contract["talk_contract"]["target_slides"]
    original = Counter(pid for slide in slides[1:] for pid in slide["paragraph_ids"])
    section_assets = {item["section_id"]: item for item in assets}
    if seed_outline:
        seed_slides = seed_outline["slides"]
        seed_ids = [pid for slide in seed_slides[1:] for pid in slide["paragraph_ids"]]
        if (seed_outline.get("title") != title or not set(seed_ids) <= paragraphs.keys()
                or len(seed_ids) != len(set(seed_ids))
                or set(seed_ids) | set(seed_outline["planning"]["omitted_paragraph_ids"]) != set(paragraphs)
                or Counter(slide["role"] for slide in seed_slides[1:]) != Counter(planning["quotas"])):
            raise ValueError("Planning checkpoint does not match this RST inventory")
        cover = slides[0]
        slides = deepcopy(seed_slides)
        for field in ("title", "takeaway", "speaker_notes", "source_ids"):
            slides[0][field] = cover[field]
        original = Counter(seed_ids)
        planning = deepcopy(seed_outline["planning"])
    if resume:
        if not resume.get("refinement_rounds") or resume.get("title") != title or resume.get("passed") or Counter(
            pid for slide in resume.get("slides", [])[1:] for pid in slide.get("paragraph_ids", [])
        ) != original:
            raise ValueError("Resume requires the same paper and selected paragraph inventory")
        slides = deepcopy(resume["slides"])
        history = deepcopy(resume["refinement_rounds"])
    select_cards = commitment_card_selector(contract, "\n".join(paragraphs.values())) if "core_content" in contract else None

    def apply_commitment_cards():
        if select_cards is None:
            return
        seen = set()
        for slide in slides[1:]:
            selected = [] if slide.get("matched_figures") or slide.get("matched_tables") else select_cards(slide)
            cards = [item for item in selected if item["sublabel"].casefold() not in seen]
            seen.update(item["sublabel"].casefold() for item in cards)
            slide["visual_items"] = cards
            slide["visual_element"] = "callout_cards" if cards else None

    talk = contract["talk_contract"]
    figures = {ref["id"]: ref for section in assets for ref in section.get("matched_figures", [])}
    coverage = place_requirements(slides, talk, tables, figures) if talk.get("must_include") else []
    preflight = coverage
    if bind_exhibits:
        bind_exhibits(slides)
    apply_result_story(slides, contract, tables)
    if bind_exhibits and talk.get("must_include"):
        coverage = place_requirements(slides, talk, tables, figures, locked_exhibits=True)
    apply_commitment_cards()

    def with_exhibits(deck, *, final=False):
        result = overview(deck)
        for row, slide in zip(result, deck):
            if bind_exhibits:
                from zephylo.library.layout_composer import bound_exhibit_payload

                row.pop("visual_items", None)  # Draft cards are superseded by the composer.
                row.update(bound_exhibit_payload(slide))
                if final:
                    continue
            else:
                row["figures"] = [ref.get("caption", "") for ref in slide.get("matched_figures", [])]
                row["visible_tables"] = []
                for ref in slide.get("matched_tables", []):
                    table = tables.get(ref["id"])
                    if not table:
                        continue
                    focus = " ".join([slide["title"], slide["takeaway"], *slide["bullets"]])
                    headers, rows = table_excerpt({**table, "display_focus": focus})
                    row["visible_tables"].append({"id": ref["id"], "caption": table["caption"],
                                                  "headers": headers, "rows": rows})
            row["available_exhibits"] = [
                {"id": ref["id"], "caption": ref.get("caption", "")}
                for sid in slide.get("section_ids", []) for key in ("matched_tables", "matched_figures")
                for ref in section_assets.get(sid, {}).get(key, [])
            ]
        return result

    def slide_evidence(slide):
        context = evidence([*slide["paragraph_ids"], *slide.get("support_paragraph_ids", [])])
        return context + " " + " ".join(slide.get("evidence_takeaways", {}))

    editorial_changes = []
    talk = contract["talk_contract"]
    if online and not resume:
        editorial_changes.extend(prepare_speaker_notes(slides, talk, client, slide_evidence))

    def snapshot():
        return {
            "title": title, "slide_count": len(slides), "slides": slides, "planning": planning, "commitment_preflight": preflight, "commitment_coverage": coverage,
            "talk_delivery": talk_delivery(slides, talk["duration_minutes"]),
            "refinement_rounds": history, "passed": bool(history and history[-1]["passed"]), "preserve_sections": True,
            "editorial": {"status": ("online" if all(s.get("editorial_validated") for s in slides[1:])
                                       else "partial_online") if online else "offline_draft",
                          "revisions_applied": editorial_changes,
                          "validated_pages": [s["slide_number"] for s in slides[1:] if s.get("editorial_validated")]},
        }

    if on_checkpoint:
        on_checkpoint(snapshot())
    seeded_history = seed_outline.get("refinement_rounds", []) if seed_outline else []
    for _ in range(max(0, min(3, max(1, max_rounds)) - len(history))):
        current = with_exhibits(slides)
        feedback = history or seeded_history
        previous = feedback[-1]["judge"] if feedback else None
        packet = {
            "slides": current, "quotas": planning["quotas"], "commitment_coverage": coverage,
            "evidence": {slide["slide_id"]: slide_evidence(slide) for slide in slides[1:]},
        }
        fixes = []
        assessment = "Check grounding, evidence coverage, and transitions against the contract."
        critic_status = "independent_rule_review"
        critic_scores = {}
        critic_coverage = None
        if online:
            raw = client.complete_json(
                "A6 Narrative Critic. Review all slides against the Markdown commitment. "
                f"Use the exact dimension keys {DIMENSIONS[:-1]} and scores from 0 to 10. "
                "Find concrete omissions, misleading comparisons and weak transitions. Return JSON "
                "{assessment,dimension_scores,priority_fixes:[{operation,targets:[stable slide_id],issue,details, "
                "commitment_refs:[contract item]}]}. Operations: merge, split, reorder, tighten, align_commitment. "
                "Prioritize up to four actionable repairs. Pair a merge with a split if the budget is full. "
                + BACKGROUND_REVIEW + "\n"
                + markdown + "\n" + json.dumps(packet | {"previous_judge": previous}, ensure_ascii=False),
                dict, role="narrative_critic", timeout=150,
            )
            critic_status = client.last_status
            if isinstance(raw, dict):
                fixes = structured_fixes(raw.get("priority_fixes"), slides)
                critic_coverage = raw.get("background_coverage")
                if critic_status == "online":
                    fixes.extend({"operation": "align_commitment", **finding}
                                 for finding in background_findings(slides, critic_coverage))
                assessment = raw.get("assessment", assessment)
                scores = raw.get("dimension_scores", {})
                if isinstance(scores, dict):
                    critic_scores = {key: value for key, value in scores.items()
                                     if key in DIMENSIONS[:-1] and type(value) in (int, float) and 0 <= value <= 10}
        if previous:
            pending = [{"operation": "align_commitment", **item} for item in previous["must_fix"]
                       if item["severity"] == "high"]
            fixes = structured_fixes(pending, slides) + fixes
        def needs_editorial(slide):
            return not slide.get("editorial_validated") or not copy_valid(slide, slide_evidence(slide))

        needs_copy = {s["slide_number"] for s in slides[1:] if needs_editorial(s)}
        if not online and not fixes:
            first = slides[1] if len(slides) > 1 else None
            if first and "Next," not in first["speaker_notes"]:
                fixes.append({"operation": "tighten", "targets": [first["slide_id"]],
                              "issue": "Make the handoff from the thesis to the next beat explicit."})
        changes, rejected = [], []
        reviser_status = "deterministic"
        if online and (fixes or previous and previous["must_fix"]):
            raw = client.complete_json(
                "A7 Slide Reviser. Execute the A6 priority fixes and previous A8 must_fix items. "
                "Return JSON {operations:[{operation,targets:[stable slide_id],before_id,outputs:["
                "{paragraph_ids,support_paragraph_ids,title,takeaway,bullets,speaker_notes,rationale,table_id,figure_ids,cards}]}]}. "
                "Use commitment_coverage and the cited contract evidence to repair each missing exhibit or claim. "
                "Read the named source map. For evidence recap, cite an existing paragraph by adding its ID "
                "to support_paragraph_ids, keeping its primary paragraph assignment untouched. "
                "Use cards:[{label,sublabel}] for visible, grounded metrics only when there is no paper exhibit. "
                "Use one target for a direct text repair. For cross-slide evidence transfers, align_commitment "
                "may target multiple slides, with one output per target in the same order. Transfer the appropriate "
                "paragraph IDs while preserving their union. Optional table_id and figure_ids "
                "select existing exhibits from available_exhibits. Keep comparison settings in slide copy. "
                "A distinct title cover is reserved in the budget and cannot be edited by these operations. "
                + notes_instruction(contract["talk_contract"]) +
                "Reorder moves one slide before before_id and has no outputs. Merge returns one output, "
                "split two outputs, tighten one output, and align_commitment one output per target. Preserve every selected "
                "paragraph exactly once and preserve the total budget. Copy must make the actual repair visible. "
                "2 keyword-anchored bullets as **Anchor:** text, ≤20 words each, no ellipses or citations. "
                "Maintain scientific scope and use only supplied evidence. On the intro slide use separate "
                "visible bullets for the background gap and research significance. " + BACKGROUND_PURPOSE + "\n"
                + markdown + "\n" + json.dumps(packet | {"priority_fixes": fixes, "previous_judge": previous, "paragraph_map": paragraphs},
                                                  ensure_ascii=False),
                dict, role="narrative", timeout=150,
            )
            reviser_status = client.last_status
            operations = structured_fixes(raw.get("operations"), slides, require_issue=False) if isinstance(raw, dict) else []
            slides, changes, rejected = apply_budgeted_operations(
                slides, operations, paragraphs, evidence, section_sources, paragraph_sources,
                section_assets, planning["quotas"], inseparable,
            )
        if online and needs_copy:
            localized = {
                slide["slide_number"]: {
                    "section": slide_evidence(slide), "tables": [], "figures": [],
                    "contract": contract["core_content"] if slide["role"] == "abstract" else {},
                } for slide in slides[1:]
            }
            draft, edits, status = editorial_pass(
                slides, localized, client, talk=contract["talk_contract"], targets={s["slide_number"] for s in slides[1:] if needs_editorial(s)},
                full_section=True,
            )
            retained = set()
            for prior, candidate in zip(slides[1:], draft[1:]):
                if candidate.get("editorial_validated") and copy_valid(candidate, slide_evidence(candidate)):
                    prior.update(candidate)
                    retained.add(prior["slide_number"])
            edits = [edit for edit in edits if edit["slide"] in retained]
            editorial_changes.extend(edits)
            changes.extend(edits)
            if reviser_status == "deterministic":
                reviser_status = status
        if not online and fixes:
            slide = next(s for s in slides if s["slide_id"] == fixes[0]["targets"][0])
            before = slide["speaker_notes"]
            slide["speaker_notes"] += " Next, connect this claim to the research question and the evidence supporting it."
            changes.append({"slide": slide["slide_number"], "field": "speaker_notes", "operation": "tighten",
                            "before": before, "after": slide["speaker_notes"]})

        if online and previous:
            high_fixes = [fix for fix in previous["must_fix"] if fix["severity"] == "high" and fix.get("targets")]
            primary_targets = high_fixes[0]["targets"] if high_fixes else []
            materially_changed = {
                row["slide_id"] for change in changes if change["field"] in ("copy", "structure")
                for row in change["after"]
            }
            if primary_targets and not set(primary_targets) & materially_changed:
                focus = focused_repair(slides, high_fixes + [f for f in previous["must_fix"] if f not in high_fixes],
                                       paragraphs, evidence, client)
                if focus:
                    slides, edits, discarded = apply_budgeted_operations(
                        slides, [focus], paragraphs, evidence, section_sources, paragraph_sources,
                        section_assets, planning["quotas"], inseparable,
                    )
                    changes.extend(edits)
                    rejected.extend(discarded)

        if talk.get("must_include"):
            coverage = place_requirements(slides, talk, tables, figures)
        if bind_exhibits:
            bind_exhibits(slides)
            reviewed_ids = {
                row["slide_id"]: [ref["id"] for key in ("figures", "visible_tables", "visible_charts") for ref in row[key]]
                for row in current
            }
            for slide in slides:
                before = reviewed_ids.get(slide["slide_id"], [])
                after = [ref["id"] for key in ("matched_figures", "matched_tables") for ref in slide[key]]
                if before != after:
                    changes.append({"slide": slide["slide_number"], "field": "exhibits", "operation": "bind_exhibits",
                                    "before": before, "after": after})
        apply_result_story(slides, contract, tables)
        if bind_exhibits and talk.get("must_include"):
            coverage = place_requirements(slides, talk, tables, figures, locked_exhibits=True)
        if online and changes:
            changes.extend(prepare_speaker_notes(slides, talk, client, slide_evidence))
        apply_commitment_cards()
        structural_issues = []
        inventory = Counter(pid for slide in slides[1:] for pid in slide["paragraph_ids"])
        if inventory != original:
            structural_issues.append({"severity": "high", "issue": "Selected EDU inventory changed."})
        if online and len(slides) != target:
            structural_issues.append({"severity": "high", "issue": "The selected evidence cannot fill the requested slide budget."})
        if online and fixes and not changes:
            structural_issues.append({"severity": "high", "issue": "The reviser did not apply a grounded priority fix."})
        if online:
            for slide in slides[1:]:
                if not copy_valid(slide, slide_evidence(slide)):
                    structural_issues.append({"severity": "high", "issue": f"Slide {slide['slide_number']} needs grounded, concise copy.",
                                              "targets": [slide["slide_id"]]})
        judge_status = "independent_rule_review"
        raw = None
        review_slides = with_exhibits(slides, final=True)
        if online:
            raw = ask_narrative_judge(client, markdown, {
                "slides": review_slides, "priority_fixes": fixes, "quotas": planning["quotas"],
                "exhibit_binding": "layout_composer" if bind_exhibits else "section_draft",
                "commitment_coverage": coverage,
                "cover_policy": "One separate title cover is reserved. The section quota covers body slides only.",
                "evidence": {slide["slide_id"]: slide_evidence(slide) for slide in slides[1:]},
            })
            judge_status = client.last_status
        if valid_judgment(raw):
            judge = check_independent_judgment(raw, slides)
        elif online:
            judge = {"score": 0, "decision": "revise", "dimension_scores": dict.fromkeys(DIMENSIONS, 0),
                     "must_fix": [{"severity": "high", "issue": "Independent judgment unavailable or invalid."}],
                     "green_flags": []}
            if judge_status == "online":
                judge_status = "invalid_judgment"
        else:
            dimensions = {
                "commitment_alignment": 8 if all(s["source_ids"] for s in slides) else 5,
                "global_flow": 8 if [s["role"] for s in slides[1:]] == list(planning["quotas"]) or
                list(dict.fromkeys(s["role"] for s in slides[1:])) == list(planning["quotas"]) else 5,
                "section_balance": 9 if len(slides) == contract["talk_contract"]["target_slides"] else 6,
                "slide_coherence": 8 if all(s["rationale"] and s["paragraph_ids"] for s in slides) else 5,
                "redundancy_gaps": 8 if len({s["title"] for s in slides}) >= len(slides)-1 else 6,
                "coverage_sanity": 10 if inventory == original else 0,
            }
            judge = {"score": round(sum(dimensions.values()) / len(dimensions), 2), "decision": "pass",
                     "dimension_scores": dimensions, "must_fix": [], "green_flags": [],
                     "summary": "Offline structural assessment."}
        unavailable = {row["requirement_id"]: row for row in coverage if row["status"] == "unresolvable"}
        for finding in judge["must_fix"]:
            key = finding.get("requirement_id")
            if isinstance(key, str) and key in unavailable:
                finding.update(repair_status="unresolvable", repair_reason=unavailable[key]["reason"])
        judge["must_fix"] = [*judge["must_fix"], *structural_issues]
        passed = release_passes(judge)
        judge.update(decision="pass" if passed else "revise", passed=passed,
                     scores=judge["dimension_scores"], model_review={"passed": passed} if online else {})
        history.append({"round": len(history) + 1,
                        "critic": {"assessment": assessment, "priority_fixes": fixes,
                                   "dimension_scores": critic_scores, "background_coverage": critic_coverage},
                        "priority_fixes": fixes,
                        "critique": [{"slide": next((s["slide_number"] for s in current if s["slide_id"] == fix["targets"][0]), 2),
                                      "kind": fix["operation"], "message": fix["issue"]} for fix in fixes],
                        "revisions_applied": changes, "revisions_rejected": rejected, "judge": judge,
                        "critic_status": critic_status, "reviser_status": reviser_status,
                        "judge_status": judge_status, "passed": passed,
                        **({"reviewed_exhibits": [
                            {key: row[key] for key in ("slide_id", "slide_number", "figures", "visible_tables", "visible_charts")}
                            for row in review_slides
                        ]} if bind_exhibits else {})})
        if on_checkpoint:
            on_checkpoint(snapshot())
        if passed or (judge["must_fix"] and all(item.get("repair_status") == "unresolvable" for item in judge["must_fix"])):
            break
    return snapshot()
