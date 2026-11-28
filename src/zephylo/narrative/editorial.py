"""Whole-deck assertion–evidence authoring against page-level paper evidence."""

import json
import re
from copy import deepcopy

from zephylo.narrative.talk_preferences import notes_instruction
from zephylo.narrative.slide_quality import visible_copy, visible_issues, words


def editorial_pass(slides, evidence, client, *, targets=None, full_section=False, talk=None):
    """Rewrite every body slide and retain auditable field-level decisions."""
    body = [s for s in slides if s["archetype"] != "title" and (targets is None or s["slide_number"] in targets)]
    proposed = deepcopy(slides)
    if not body or client is None or client.offline:
        return proposed, [], "offline_draft"
    rows = []
    for slide in body:
        idx = slide["slide_number"]
        facts = evidence[idx]
        rows.append({
            "slide": idx, "topic": slide["title"], "role": slide["archetype"],
            "draft": [slide["takeaway"], *slide["bullets"]],
            "section": facts["section"] if full_section else facts["section"][:1800],
            "tables": facts["tables"], "figures": facts["figures"],
            "method": facts.get("method_context", [])[:4],
            "contract": facts.get("contract", {}),
        })
    response = client.complete_json(
        "Reviser editorial pass. Rewrite EVERY supplied body slide from the quoted paper evidence. "
        "Return JSON {slides:[{slide:2,title:'assertion with an active verb, 6 to 12 words',"
        "takeaway:'one complete interpretive sentence, <= 19 words',"
        "bullets:['**Keyword:** concise spoken point', '**Keyword:** another distinct point'],"
        "speaker_notes:'natural research talk',"
        "cards:[{label:'short evidence label',sublabel:'short evidence or distinct process step'}]}]}. "
        + (notes_instruction(talk) if talk else "Write 30 to 55 words of speaker notes per slide. ") +
        "Each slide needs two bullets, maximum 20 words including anchor. No paper references, copied sentences, "
        "numbered section titles, ellipses or standalone caveat clauses. Do not repeat the title or takeaway in cards. "
        "For overview use 2 or 3 genuine KPI cards, label units and exact setting. For sections without figures "
        "use two distinct contrast or process cards with technical details from evidence. Keep measurements, "
        "devices, dataset, benchmark and comparator accurate. Never imply one metric applies to another dataset. "
        "Use complete labels for cards, no ellipses. Output all slides together with no surrounding prose.\n"
        + json.dumps(rows, ensure_ascii=False),
        dict, role="narrative", timeout=150,
    )
    status = client.last_status
    patches = response.get("slides", []) if isinstance(response, dict) else []
    changes = []
    for patch in patches if isinstance(patches, list) else []:
        if not isinstance(patch, dict) or type(patch.get("slide")) is not int:
            continue
        idx = patch["slide"]
        if idx not in {slide["slide_number"] for slide in body}:
            continue
        title, takeaway, notes = (patch.get(field) for field in ("title", "takeaway", "speaker_notes"))
        bullets = patch.get("bullets")
        if not all(isinstance(t, str) and t.strip() for t in (title, takeaway, notes)):
            continue
        if not isinstance(bullets, list) or not 1 <= len(bullets) <= 3 or not all(isinstance(x, str) for x in bullets):
            continue
        title, takeaway = visible_copy(title), visible_copy(takeaway)
        bullets = [visible_copy(b) for b in bullets]
        cards = patch.get("cards", [])
        cards = [
            {key: visible_copy(item[key]) for key in ("label", "sublabel")}
            for item in cards[:3] if isinstance(item, dict)
            and all(isinstance(item.get(key), str) and 0 < len(item[key]) <= 100 for key in ("label", "sublabel"))
        ] if isinstance(cards, list) else []
        if visible_issues(title, takeaway, bullets, cards, require_anchors=True):
            continue
        if not 4 <= len(words(title)) <= 15 or len(words(takeaway)) > 24 or len(takeaway) > 185:
            continue
        before = proposed[idx - 1]
        revisions = dict(title=title, takeaway=takeaway, bullets=bullets, speaker_notes=notes, visual_items=cards)
        for field, after in revisions.items():
            if before.get(field) != after:
                changes.append({"slide": idx, "field": field, "before": before.get(field), "after": after})
                before[field] = after
        before["editorial_validated"] = True
        if cards and not (before["matched_figures"] or before["matched_tables"]):
            before["visual_element"] = "stats_callout" if before["archetype"] == "overview" else "callout_cards"
    return proposed, changes, status


def repair_visible_draft(slide):
    """Apply mechanical copy repairs without introducing new empirical claims."""
    from zephylo.narrative.slide_quality import SECTION, bullet_parts

    if slide["archetype"] == "title":
        return
    takeaway = visible_copy(slide["takeaway"])
    bullets = [visible_copy(b) for b in slide["bullets"]]
    clean = [b for b in bullets if not visible_issues("", "", [b])]
    if not visible_issues("", takeaway, []):
        slide["takeaway"] = takeaway
    elif clean:
        slide["takeaway"] = bullet_parts(clean[0])[1]
    if SECTION.search(slide["title"]):
        candidates = [b for b in [slide["takeaway"], *clean] if 4 <= len(words(b)) <= 15]
        slide["title"] = (candidates[0].rstrip(".") if candidates
                          else SECTION.sub("", slide["title"]))
    slide["bullets"] = clean[:3]


def editorial_repair_trace(outline):
    """Translate durable Reviser field changes into the shared repair trace."""
    from zephylo.contracts.issues import make_issue_id

    groups = [
        ("whole_deck_editorial", None, outline.get("editorial", {}).get("revisions_applied", [])),
        *[("critique_revision", entry["round"], entry["revisions_applied"])
          for entry in outline.get("refinement_rounds", [])],
    ]
    def field_changes(changes):
        for change in changes:
            if change["field"] != "copy":
                yield change
                continue
            for before, after in zip(change["before"], change["after"]):
                for key in ("title", "takeaway", "bullets", "visual_items"):
                    if before.get(key) != after.get(key):
                        yield {"slide": change["slide"], "field": key,
                               "before": before.get(key), "after": after.get(key)}

    seen = set()
    for phase, round_number, changes in groups:
        for change in field_changes(changes):
            field = change["field"]
            if field not in ("title", "takeaway", "bullets", "visual_items"):
                continue
            key = json.dumps(change, sort_keys=True, ensure_ascii=False)
            if key in seen:
                continue
            seen.add(key)
            artifact = f"slide_{change['slide']:02d}.html"
            before, after = change.get("before"), change.get("after")

            def field_issues(value):
                return visible_issues(
                    value if field == "title" else "",
                    value if field == "takeaway" else "",
                    value if field == "bullets" and value else [],
                    require_anchors=field == "bullets" and phase == "whole_deck_editorial",
                )

            prior, retained = set(field_issues(before)), set(field_issues(after))
            yield {
                "event": "editorial_repair", "artifact": artifact, "path": f"slides/{artifact}",
                "phase": phase, "round": round_number, **change,
                "resolved_issue_ids": [
                    make_issue_id(artifact, "content", code, selector)
                    for code, selector in sorted(prior - retained)
                ],
                "remaining_issue_ids": [
                    make_issue_id(artifact, "content", code, selector)
                    for code, selector in sorted(retained)
                ],
            }
