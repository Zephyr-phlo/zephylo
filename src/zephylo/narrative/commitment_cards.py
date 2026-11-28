"""Select supplemental cards from source-linked commitments."""

import re

from zephylo.narrative.slide_quality import bullet_parts, similarity, visible_issues, words


def commitment_card_selector(contract, source):
    from zephylo.evaluation.rendered_deck import SourceSentences, tfidf_relevance

    original = SourceSentences(source)
    core = contract["core_content"]
    candidates = []
    for anchor in core["quantitative_anchors"]:
        headers = anchor.get("headers", [])
        for row in anchor.get("comparison_rows", []):
            if not row or not row[0]:
                continue
            for field, value in zip(headers[1:], row[1:]):
                if field and re.fullmatch(r"[≈~]?\s*[+-]?\d+(?:\.\d+)?(?:%|s|ms|×)?", value):
                    candidates.append({"label": "Reported result", "sublabel": f"{row[0]} · {field} {value}",
                                       "source_ids": anchor["source_ids"]})
        if not headers:
            candidates.append({"label": "Quantitative finding", "sublabel": anchor["text"],
                               "source_ids": anchor["source_ids"]})
    for item in core["key_takeaways"]:
        candidates.append({"label": "Key finding", "sublabel": item["text"], "source_ids": item["source_ids"]})

    admissible = [item for item in candidates
                  if len(words(item["sublabel"])) >= 4 and item["source_ids"]
                  and any(token.isalpha() for token in words(item["sublabel"]))
                  and original.overlap(item["sublabel"]) <= .7]

    def select(slide):
        title, takeaway = slide["title"], slide["takeaway"]
        visible = [title, takeaway, *(bullet_parts(b)[1] for b in slide.get("bullets", []))]
        cards = []
        for item in admissible:
            text = item["sublabel"]
            match = tfidf_relevance(f'{item["label"]} {text}', takeaway)
            if (match >= .35 and not any(similarity(text, line) > .65 for line in visible)
                    and not visible_issues(title, takeaway, [], [item])):
                cards.append((match, item))
        selected = []
        for _, item in sorted(cards, key=lambda pair: pair[0], reverse=True):
            if not any(similarity(item["sublabel"], other["sublabel"]) > .65 for other in selected):
                selected.append(item)
                if len(selected) == 2:
                    break
        return selected

    return select
