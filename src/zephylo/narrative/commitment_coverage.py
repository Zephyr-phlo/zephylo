"""Bind talk requirements to extracted evidence and plan its visible placement."""

from zephylo.narrative.slide_quality import bullet_parts, visible_copy, visible_issues, words
from zephylo.narrative.talk_contract import numbers_supported


def bind_requirements(contract, trees, tables, figures):
    from zephylo.evaluation.rendered_deck import tfidf_relevance

    evidence = []
    for tree in trees:
        for pid, text in tree["paragraphs"].items():
            evidence.append({"kind": "edu", "id": pid, "text": text, "section_id": tree["section_id"],
                             "source_ids": tree.get("paragraph_sources", {}).get(pid, tree["source_ids"])})
    for table in tables:
        for index, row in enumerate(table["rows"]):
            text = " · ".join(f"{column}: {cell}" for column, cell in zip(table["headers"], row) if cell)
            evidence.append({"kind": "table_row", "id": table["id"], "row": index, "text": table["caption"] + " " + text,
                             "source_ids": [table["source_id"]]})
    for figure in figures:
        evidence.append({"kind": "figure", "id": figure["id"], "text": figure["caption"], "source_ids": [figure["source_id"]]})
    talk = contract["talk_contract"]
    linked, notes = [], []
    for item in talk["must_include"]:
        candidates = ((tfidf_relevance(row["text"], item["text"]), row) for row in evidence
                      if set(row["source_ids"]) & set(item["source_ids"]) and numbers_supported(item["text"], row["text"]))
        score, best = max(candidates, default=(0, None), key=lambda match: match[0])
        if score >= .25 and best:
            linked.append({**item, "requirement_id": f"requirement-{len(linked) + 1}", "evidence": best})
        else:
            notes.append({**item, "reason": "No matching extracted EDU or exhibit was verified."})
    talk.update(must_include=linked, speaker_notes_only=notes)


def place_requirements(slides, talk, tables, figures):
    """Keep evidence visible without replacing substantive copy or expanding the budget."""
    from zephylo.evaluation.rendered_deck import tfidf_relevance
    from zephylo.library.visual_primitives import table_excerpt
    from zephylo.narrative.commitment_builder import source_sentences

    reports = []
    for item in talk["must_include"]:
        evidence = item.get("evidence")
        if not evidence:
            continue
        eid = evidence["id"]
        result = {"requirement_id": item["requirement_id"], "evidence_id": eid}
        reports.append(result)
        candidates = slides[1:]
        if evidence["kind"] == "edu":
            local = [slide for slide in candidates if eid in slide["paragraph_ids"] or
                     eid in slide.get("support_paragraph_ids", [])]
        else:
            key = "matched_tables" if evidence["kind"] == "table_row" else "matched_figures"
            local = [slide for slide in candidates if any(ref["id"] == eid for ref in slide[key])]
            if evidence["kind"] == "table_row":
                table = tables[eid]
                local = [slide for slide in local if table["rows"][evidence["row"]] in table_excerpt(
                    {**table, "display_focus": " ".join([slide["title"], slide["takeaway"], *slide["bullets"]])})[1]]
            if local:
                result.update(status="visible", slide_id=local[0]["slide_id"])
                continue
        ordered = sorted(candidates, key=lambda slide: (slide in local, tfidf_relevance(evidence["text"], slide["takeaway"])),
                         reverse=True)
        if not ordered:
            result.update(status="unresolvable", reason="No body slide is available.")
            continue
        target = ordered[0]
        result["slide_id"] = target["slide_id"]
        source = visible_copy(evidence["text"])
        visible = " ".join([target["title"], target["takeaway"], *(bullet_parts(b)[1] for b in target["bullets"])])
        if (tfidf_relevance(visible, item["text"]) >= .45
                and numbers_supported(item["text"], visible) and tfidf_relevance(source, visible) >= .30):
            result["status"] = "visible"
        elif evidence["kind"] == "edu":
            supporting = sorted(source_sentences(source), key=lambda text: tfidf_relevance(text, item["text"]), reverse=True)
            if (len(target["bullets"]) < 3 and supporting and len(words(supporting[0])) <= 18
                    and tfidf_relevance(supporting[0], item["text"]) >= .25
                    and not visible_issues("", "", [supporting[0]])):
                quote = supporting[0]
                target["bullets"].append("**Evidence:** " + quote)
                target["source_ids"] = list(dict.fromkeys(target["source_ids"] + evidence["source_ids"]))
                if eid not in target["paragraph_ids"]:
                    target["support_paragraph_ids"] = list(dict.fromkeys(target.get("support_paragraph_ids", []) + [eid]))
                result.update(status="placed", visible_text=quote)
            else:
                result.update(status="unresolvable", reason="No complete, relevant excerpt can be added without replacing current content.")
        elif evidence["kind"] == "figure" and not target["matched_tables"] and not target["matched_figures"] and eid in figures:
            target["matched_figures"] = [figures[eid]]
            target["source_ids"] = list(dict.fromkeys(target["source_ids"] + evidence["source_ids"]))
            result["status"] = "placed"
        elif evidence["kind"] == "table_row" and not target["matched_tables"] and not target["matched_figures"]:
            table = tables[eid]
            shown = table_excerpt({**table, "display_focus": visible})[1]
            if table["rows"][evidence["row"]] in shown:
                target["matched_tables"] = [table]
                target["source_ids"] = list(dict.fromkeys(target["source_ids"] + evidence["source_ids"]))
                result["status"] = "placed"
            else:
                result.update(status="unresolvable", reason="The required row is outside the visible table excerpt.")
        else:
            result.update(status="unresolvable", reason="The relevant slide already has a different exhibit.")
    return reports
