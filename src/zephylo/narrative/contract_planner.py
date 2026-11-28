"""Allocate and author slide beats from the talk budget and complete RST forests."""

from collections import Counter
import json
import re

from zephylo.narrative.commitment_builder import METRIC, source_sentences
from zephylo.narrative.rst_hierarchy import leaves
from zephylo.narrative.slide_quality import visible_copy, visible_issues, words
from zephylo.narrative.talk_contract import BACKGROUND_PURPOSE, numbers_supported
from zephylo.narrative.talk_preferences import notes_instruction

ARCHETYPES = {
    "abstract": "overview", "intro": "problem", "method": "method", "experiments": "results",
    "ablation": "ablation", "limitations": "limitations", "conclusion": "conclusion",
}
ROLE_ORDER = tuple(ARCHETYPES)


def group_sections(trees, contract):
    """Split strong sections at RST boundaries and absorb lower-priority sections."""
    by_id = {tree["section_id"]: tree for tree in trees}
    plan = contract["section_plan"]
    groups = []
    for role in ROLE_ORDER:
        rows = [row for row in plan if row["role"] == role]
        quota = sum(row["suggested_slides"] for row in rows)
        sections = [by_id[row["section_id"]] for row in rows if row["section_id"] in by_id]
        chunks = [(tree, tree["root"]) for tree in sections if tree["root"]]
        while len(chunks) < quota:
            choices = [
                (len(leaves(tree, node)), i) for i, (tree, node) in enumerate(chunks)
                if node in tree["groups"] and tree["groups"][node]["relation"] != "same-unit"
            ]
            if not choices:
                break
            _, index = max(choices)
            tree, node = chunks[index]
            item = tree["groups"][node]
            keys = ("nucleus", "satellite") if item["type"] == "rst" else ("left", "right")
            children = sorted((item[key] for key in keys), key=lambda child: min(
                list(tree["paragraphs"]).index(leaf) for leaf in leaves(tree, child)))
            chunks[index:index + 1] = [(tree, child) for child in children]
        # Use contiguous sections, balancing by EDU workload and leaving one unit for each remaining slot.
        quota = min(quota, len(chunks))
        for index in range(quota):
            pending_slots = quota - index
            desired = sum(len(leaves(tree, node)) for tree, node in chunks) / pending_slots
            selected = [chunks.pop(0)]
            total = len(leaves(*selected[0]))
            while len(chunks) >= pending_slots:
                count = len(leaves(*chunks[0]))
                if pending_slots > 1 and abs(total - desired) <= abs(total + count - desired):
                    break
                selected.append(chunks.pop(0))
                total += count
            ids = [pid for tree, node in selected for pid in sorted(
                leaves(tree, node), key=list(tree["paragraphs"]).index)]
            groups.append((role, ids))
    return groups


def short_points(text, label):
    for sentence in source_sentences(visible_copy(text)):
        if sentence.endswith((".", "!", "?")) and len(words(sentence)) <= 18 and not visible_issues("", "", [sentence]):
            return f"**{label}:** {sentence}"
    return ""


def copy_valid(row, evidence):
    title, takeaway, notes, rationale = (row.get(key) for key in ("title", "takeaway", "speaker_notes", "rationale"))
    bullets = row.get("bullets")
    return (
        all(isinstance(value, str) and value.strip() for value in (title, takeaway, notes, rationale))
        and 4 <= len(words(title)) <= 16
        and len(words(takeaway)) <= 24
        and isinstance(bullets, list) and 1 <= len(bullets) <= 3
        and all(isinstance(b, str) and 1 <= len(words(b)) <= 20 for b in bullets)
        and not visible_issues(title, takeaway, bullets, require_anchors=True)
        and numbers_supported(" ".join([title, takeaway, *bullets, notes]), evidence)
    )


def plan_contract_deck(title, trees, matched_assets, contract, markdown, tables, client):
    baseline = group_sections(trees, contract)
    title_edus = {pid for tree in trees if tree["section_title"] == "Abstract & Overview"
                  for pid, text in tree["paragraphs"].items() if words(text) == words(title)}
    baseline = [(role, [pid for pid in ids if pid not in title_edus]) for role, ids in baseline]
    baseline = [(role, ids) for role, ids in baseline if ids]
    paragraphs = {pid: value for tree in trees for pid, value in tree["paragraphs"].items()}
    owners = {pid: tree for tree in trees for pid in tree["paragraphs"]}
    assets = {row["section_id"]: row for row in matched_assets}
    required = {pid for _, ids in baseline for pid in ids}
    modes = dict(Counter(role for role, _ in baseline))
    role_by_section = {row["section_id"]: row["role"] for row in contract["section_plan"]}
    assignments = {}
    for role, ids in baseline:
        assignments.update(dict.fromkeys(ids, role))
    evidence_by_section = {
        sid: [tables[ref["id"]] for ref in asset.get("matched_tables", []) if ref["id"] in tables]
        for sid, asset in assets.items()
    }

    def evidence(ids):
        section_ids = list(dict.fromkeys(owners[pid]["section_id"] for pid in ids))
        exhibits = [table for sid in section_ids for table in evidence_by_section.get(sid, [])]
        if ids and role_by_section[owners[ids[0]]["section_id"]] == "abstract":
            exhibits.extend(contract["quantitative_anchors"])
        return " ".join(paragraphs[pid] for pid in ids) + " " + json.dumps(exhibits, ensure_ascii=False)

    section_trees = {tree["section_id"]: tree for tree in trees}
    baseline_units = {f"slot-{i}": ids for i, (_, ids) in enumerate(baseline, 1)}

    def expand_units(row):
        if not isinstance(row, dict) or "paragraph_ids" in row:
            return row
        units = row.get("units")
        if not isinstance(units, list):
            return row
        expanded = []
        for unit in units:
            if isinstance(unit, str) and unit in baseline_units:
                expanded.extend(baseline_units[unit])
            elif isinstance(unit, dict):
                sid, node = unit.get("section_id"), unit.get("node")
                if not isinstance(sid, str) or not isinstance(node, str) or sid not in section_trees:
                    return row
                tree = section_trees[sid]
                if node not in tree["groups"] and node not in tree["paragraphs"]:
                    return row
                expanded.extend(leaves(tree, node))
            else:
                return row
        return {**row, "paragraph_ids": expanded}

    def valid_grouping(candidate):
        if not isinstance(candidate, list) or len(candidate) != len(baseline):
            return False
        all_ids = []
        roles = []
        for row in candidate:
            if not isinstance(row, dict) or not isinstance(row.get("paragraph_ids"), list):
                return False
            ids = row["paragraph_ids"]
            if not ids or any(not isinstance(pid, str) or pid not in required for pid in ids):
                return False
            role = row.get("role")
            if not isinstance(role, str) or any(assignments[pid] != role for pid in ids):
                return False
            all_ids.extend(ids)
            roles.append(role)
        return (len(all_ids) == len(required) and set(all_ids) == required
                and roles == [role for role, _ in baseline]
                and all(len({next(i for i, row in enumerate(candidate) if p in row["paragraph_ids"])
                             for p in leaves(tree, node) if p in required}) <= 1
                        for tree in trees for node, group in tree["groups"].items()
                        if group["relation"] == "same-unit"))

    proposed = []
    cover_notes = ""
    status = "offline_deterministic"
    if client is not None and not client.offline:
        response = client.complete_json(
            "A5 ArcDeck Slide Planner. Read the full Markdown talk contract, its slide quotas and causal "
            "spine, and the complete paragraph texts and binary RST trees. Use the baseline as an initial "
            "partition. Keep the exact per-role quota and order. You may regroup paragraphs within each "
            "role. Use each baseline EDU exactly once. Keep same-unit relationships together and group "
            "elaboration/evidence with their nuclei unless a distinct beat needs its own slide. "
            "For compact output give units as baseline slot IDs when unchanged, or RST subtree references "
            "{section_id,node} to combine related branches. You may give explicit paragraph_ids instead. "
            "For every body slide return {role,units,title,takeaway,bullets,speaker_notes,rationale, "
            "cards:[{label,sublabel}]}. Title is a 4–16 word assertion. Two keyword-anchored bullets "
            "as **Anchor:** spoken point, each at most 20 words, no citations or ellipses. "
            "For the single intro slide, write separate visible Background and Significance bullets. "
            + BACKGROUND_PURPOSE + " Rationale explains grouping, previous beat and what the next beat resolves. "
            + notes_instruction(contract["talk_contract"]) +
            "The body allocation excludes a separate one-page title cover. "
            "Use accurate comparison context. Overview needs 2–3 measured statistic cards. "
            "Use the strongest evidence exhibit in each results beat. "
            "Write separate cover_notes that set up the question, stakes and throughline using supplied evidence. "
            "Return JSON {slides:[...],cover_notes:string}.\n"
            + markdown + "\n" + json.dumps({
                "sections": [{k: t[k] for k in ("section_id", "section_title", "paragraphs", "root", "groups")}
                             for t in trees],
                "baseline": [{"slot": slot, "role": role, "paragraph_ids": ids}
                             for slot, (role, ids) in zip(baseline_units, baseline)],
                "tables": evidence_by_section,
            }, ensure_ascii=False),
            dict, role="narrative", timeout=220,
        )
        if isinstance(response, dict) and isinstance(response.get("cover_notes"), str):
            candidate_notes = response["cover_notes"].strip()
            if numbers_supported(candidate_notes, " ".join(paragraphs.values())):
                cover_notes = candidate_notes
        candidate = response.get("slides") if isinstance(response, dict) else None
        candidate = [expand_units(row) for row in candidate] if isinstance(candidate, list) else candidate
        if valid_grouping(candidate):
            proposed = candidate
            status = "online"
        else:
            status = "invalid_grouping_fallback" if client.last_status == "online" else client.last_status

    thesis = contract["snapshot"]["one_line_gist"]
    first_ids = sorted(title_edus)[:1] or list(next((tree["paragraphs"] for tree in trees if tree["section_title"] == "Abstract"), {}))[:1]
    if not first_ids:
        first_ids = next(([pid] for pid in paragraphs), [])
    deck = [{
        "slide_number": 1, "slide_id": "cover", "archetype": "title", "section_id": "title",
        "section_ids": [], "paragraph_ids": first_ids, "source_ids": thesis["source_ids"],
        "title": title, "takeaway": thesis["text"], "bullets": [], "matched_figures": [], "matched_tables": [],
        "visual_element": None, "speaker_notes": cover_notes or f"Today I will present {title}. {thesis['text']}",
        "rationale": "Introduce the source paper and establish the thesis before its supporting beats.",
    }]
    used_assets = set()
    source_groups = proposed or [{"role": role, "paragraph_ids": ids} for role, ids in baseline]
    for index, row in enumerate(source_groups):
        ids, role = row["paragraph_ids"], row["role"]
        sections = list(dict.fromkeys(owners[pid]["section_id"] for pid in ids))
        eligible = [owners[pid] for pid in ids if owners[pid]["section_title"] != "Abstract & Overview"]
        tree = next((t for t in eligible if len(t["nucleus"].split()) >= 7), owners[ids[0]])
        options = []
        for key in ("matched_figures", "matched_tables"):
            options.append(list({
                ref["id"]: ref for sid in sections for ref in assets.get(sid, {}).get(key, [])
                if ref["id"] not in used_assets
            }.values()))
        figures, table_refs = options
        if role in ("abstract", "conclusion"):
            figures, table_refs = [], []
        elif role in ("intro", "method"):
            figures, table_refs = figures[:1], []
        elif role == "experiments" and table_refs and figures:
            if len(figures) == 1:
                figures = []
            else:
                table_refs = []
        figures, table_refs = figures[:2], table_refs[:1]
        used_assets.update(ref["id"] for ref in figures + table_refs)
        evidence_sources = [
            sid for pid in ids
            for sid in owners[pid].get("paragraph_sources", {}).get(pid, owners[pid]["source_ids"])
        ]
        if role == "abstract":
            evidence_sources.extend(sid for row in contract["quantitative_anchors"] for sid in row["source_ids"])
        available = evidence(ids)
        use_model = bool(proposed and copy_valid(row, available))
        texts = [tree["nucleus"], *[paragraphs[pid] for pid in ids
                  if owners[pid]["section_title"] != "Abstract & Overview"]]
        if role == "conclusion":
            texts += [entry["text"].removeprefix("Do not extend the finding beyond this reported boundary. ")
                      for entry in contract["must_avoid"]]
        points = list(dict.fromkeys(point for text in texts if (point := short_points(text, "Evidence"))))
        fallback_titles = {
            "abstract": "The paper connects its main claim to empirical evidence",
            "intro": "The research problem motivates a different approach",
            "method": "The proposed method addresses the research problem",
            "experiments": "The experiments test the proposed approach",
            "ablation": "Ablation tests isolate the contribution of design choices",
            "limitations": "The reported limitations constrain where the findings apply",
            "conclusion": "The evidence supports the paper’s main contribution",
        }
        takeaway = next((visible_copy(sentence) for text in texts for sentence in source_sentences(text)
                         if sentence.endswith((".", "!", "?")) and 8 <= len(words(sentence)) <= 24 and not visible_issues("", sentence, [])
                         and not re.search(r"[∈∑∂]|^\d|^\w\s*[=:]", sentence)), fallback_titles[role] + ".")
        title_candidate = takeaway.rstrip(".")
        supported_title = (title_candidate if len(words(title_candidate)) <= 14
                           and not visible_issues(title_candidate, "", [])
                           and not re.match(r"^(?:We|Our|While|However|Although)\b", title_candidate) else None)
        previous = source_groups[index - 1]["role"] if index else "the cover"
        following = source_groups[index + 1]["role"] if index + 1 < len(source_groups) else "the closing discussion"
        copy = {
            "title": supported_title or fallback_titles[role],
            "takeaway": takeaway,
            "bullets": points[:2] or [f"**Scope:** {takeaway}"] if len(words(takeaway)) <= 19 else points[:2],
            "speaker_notes": " ".join(dict.fromkeys([takeaway, *[visible_copy(s) for s in points[:2]]])),
            "rationale": f"Group the discourse units from {', '.join(sections)} for the {role} beat. "
                         f"This builds on {previous} and prepares {following}.",
        }
        if use_model:
            copy.update({key: row[key] for key in copy})
        cards = row.get("cards", []) if use_model else []
        cards = [item for item in cards if isinstance(item, dict) and all(
            isinstance(item.get(key), str) and 0 < len(item[key]) <= 100 for key in ("label", "sublabel"))
            and numbers_supported(item["label"] + " " + item["sublabel"], available)] if isinstance(cards, list) else []
        fallback_metrics = False
        if not cards and role == "abstract":
            anchor = next((a for a in contract["quantitative_anchors"]
                           if a.get("comparison_rows") and len(a.get("headers", [])) > 1), None)
            if anchor:
                rows = anchor["comparison_rows"]
                indices = list(range(1, len(anchor["headers"])))
                numeric_column = next((i for i in indices if any(i < len(r) and
                    re.fullmatch(r"[~≈]?\s*\d+(?:\.\d+)?%?", r[i]) for r in rows)), None)
                if numeric_column is not None:
                    shown = [r for r in rows if numeric_column < len(r) and len(words(r[0])) <= 5 and
                             re.fullmatch(r"[~≈]?\s*\d+(?:\.\d+)?%?", r[numeric_column])]
                    for r in shown[:1] + shown[-1:] if len(shown) >= 2 else shown:
                        header = anchor["headers"][numeric_column]
                        cards.append({"label": r[numeric_column], "sublabel": f"{r[0]} · {header}"})
                    fallback_metrics = bool(cards)
        if not cards and role == "abstract":
            for anchor in contract["quantitative_anchors"]:
                if anchor.get("source_kind") != "prose":
                    continue
                metric = METRIC.search(anchor["text"])
                baseline_phrase = re.search(r"\b(?:against|versus|relative to|compared with|compared to)\s+[^.?!]+",
                                            anchor["text"], re.I)
                if metric and baseline_phrase and len(words(baseline_phrase[0])) <= 11:
                    cards.append({"label": metric[0].strip(), "sublabel": baseline_phrase[0].capitalize()})
                if len(cards) == 2:
                    break
            fallback_metrics = bool(cards)
        if not cards and not use_model and role == "conclusion":
            cards = [{"label": "Scope boundary", "sublabel": visible_copy(point).removeprefix("**Evidence:** ")}
                     for point in points if visible_copy(point).removeprefix("**Evidence:** ") != takeaway][:2]
        cards = list({tuple(words(item["sublabel"])): item for item in cards}.values())
        cards = [item for item in cards if not visible_issues(
            copy["title"], copy["takeaway"], [], [item])]
        if len(cards) < 2 and not figures and not table_refs:
            supporting = [{"label": "Supporting evidence", "sublabel": sentence}
                     for text in texts for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", visible_copy(text))
                     if sentence.endswith(".") and 4 <= len(words(sentence)) <= 24
                     and not visible_issues(copy["title"], copy["takeaway"], [],
                                           [{"label": "Supporting evidence", "sublabel": sentence}])]
            used_copy = {tuple(words(item["sublabel"])) for item in cards}
            supporting = list({tuple(words(item["sublabel"])): item for item in supporting
                               if tuple(words(item["sublabel"])) not in used_copy}.values())
            cards.extend(supporting[:2 - len(cards)])
            fallback_metrics = False
        deck.append({
            "slide_id": f"beat-{index+1}", "slide_number": index + 2,
            "section_id": tree["section_id"], "section_ids": sections, "paragraph_ids": ids, "role": role,
            "archetype": ARCHETYPES[role], **copy, "editorial_validated": use_model,
            "source_ids": list(dict.fromkeys(
                [ref["source_id"] for ref in figures + table_refs if ref.get("source_id")]
                + evidence_sources)),
            "matched_figures": figures, "matched_tables": table_refs, "visual_items": cards,
            "visual_element": None if figures or table_refs else ("stats_callout" if role == "abstract" and len(cards) >= 2 and (use_model or fallback_metrics)
                                                                 else "comparison" if role in ("conclusion", "method") else "callout_cards"),
        })
    return deck, {
        "status": status, "quotas": modes, "covered_paragraphs": len(required),
        "regrouped_slots": sum(set(ids) != set(row["paragraph_ids"])
                               for (_, ids), row in zip(baseline, proposed)),
        "omitted_paragraph_ids": sorted(set(paragraphs) - required),
        "markdown_chars": len(markdown), "section_roles": role_by_section,
    }, paragraphs, evidence
