"""Bind talk requirements to extracted evidence and plan its visible placement."""

from zephylo.narrative.slide_quality import bullet_parts, visible_copy, visible_issues, words
from zephylo.narrative.talk_contract import numbers_supported



def seed_offline_requirements(trees):
    """Use a concrete, role-specific clause when a model has not authored the requirements."""
    import re
    from zephylo.narrative.commitment_builder import METRIC, source_sentences

    signals = {
        "intro": r"\b(?:lack|limit|challenge|expensive|however|requires?)\b",
        "method": r"\b(?:algorithm|layer|compute|mechanism|encoder|attention|we use)\b",
        "experiments": r"\b(?:train|accuracy|outperform|comparison|benchmark|dataset)\b",
        "ablation": r"\b(?:without|ablat|remove|variant)\w*\b",
        "limitations": r"\b(?:cannot|limit|assum|restricted|only|fail)\w*\b",
    }
    seeded = {}
    for tree in trees:
        role = tree["section_kind"]
        if role not in signals:
            continue
        for pid, text in tree["paragraphs"].items():
            for sentence in source_sentences(visible_copy(text)):
                if len(words(sentence)) > 20 or not sentence.endswith(".") or visible_issues("", "", [sentence]):
                    continue
                score = len(re.findall(signals[role], sentence, re.I)) + int(role == "experiments" and bool(METRIC.search(sentence)))
                if score and (role not in seeded or score > seeded[role][0]):
                    seeded[role] = (score, {"text": sentence, "source_ids": tree.get("paragraph_sources", {}).get(pid, tree["source_ids"])})
    return [item for _, item in seeded.values()]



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
    items = talk["must_include"]
    if contract.get("field_provenance", {}).get("include") == "evidence_fallback" or contract.get("mode") == "deterministic":
        items = seed_offline_requirements(trees) or items
    for item in items:
        candidates = ((tfidf_relevance(row["text"], item["text"]), row) for row in evidence
                      if set(row["source_ids"]) & set(item["source_ids"]) and numbers_supported(item["text"], row["text"]))
        score, best = max(candidates, default=(0, None), key=lambda match: match[0])
        if score >= .25 and best:
            linked.append({**item, "requirement_id": f"requirement-{len(linked) + 1}", "evidence": best})
        else:
            notes.append({**item, "reason": "No matching extracted EDU or exhibit was verified."})
    talk.update(must_include=linked, speaker_notes_only=notes)


def place_requirements(slides, talk, tables, figures, *, locked_exhibits=False):
    """Keep evidence visible without replacing substantive copy or expanding the budget."""
    from zephylo.evaluation.rendered_deck import tfidf_relevance
    from zephylo.library.visual_primitives import table_excerpt
    from zephylo.narrative.commitment_builder import source_sentences

    exhibits = {}
    if locked_exhibits:
        from zephylo.library.layout_composer import bound_exhibit_payload

        exhibits = {slide["slide_id"]: bound_exhibit_payload(slide) for slide in slides[1:]}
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
                source_row = table["rows"][evidence["row"]]

                def shows_row(slide):
                    if locked_exhibits:
                        rendered = exhibits[slide["slide_id"]]
                        return any(x["id"] == eid and source_row in x["rows"] for x in rendered["visible_tables"]) or any(
                            chart["id"] == eid and any(
                                label == source_row[0] and raw == source_row[column] and numbers_supported(item["text"], raw)
                                for label, raw in zip(chart["labels"], chart["raw"])
                                for column, header in enumerate(table["headers"])
                                if header == chart["metric"] and column < len(source_row)
                            ) for chart in rendered["visible_charts"])
                    focus = " ".join([slide["title"], slide["takeaway"], *slide["bullets"]])
                    return source_row in table_excerpt({**table, "display_focus": focus})[1]

                local = [slide for slide in local if shows_row(slide)]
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
        elif locked_exhibits:
            result.update(status="missing", reason="The final slide does not display the required evidence.")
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
