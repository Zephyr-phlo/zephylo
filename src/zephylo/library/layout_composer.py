"""A10–A12: source-constrained exhibit assignment, discourse grammar and page geometry."""

from collections import Counter
from math import log
import json
import re

from zephylo.contracts.blueprint import LayoutParams
from zephylo.library.result_exhibits import comparison_chart
from zephylo.narrative.rst_hierarchy import leaves
from zephylo.narrative.slide_quality import CITATIONS, PAGE_SPLICE, bullet_parts, similarity, visible_copy, words

TAU = .24
STOP = set("a an the and or on of at as in by to for its is are that this these our we with from using compared results figure table model method approach paper evidence shows shown evaluated comparison performance".split())
PLACEHOLDER = re.compile(r"^(?:evidence|point|step|method|result|item|node|stage)(?:[\s:.-]+[a-z0-9]+)?$", re.I)
FORMULA = re.compile(r"\bO\s*\([^)]+\)|[α-ω][^.;]{0,10}\s*=", re.I)
EXHIBIT = re.compile(r"^\s*(fig(?:ure)?|table)\.?\s*(\d+)(?!\d)", re.I)
METRIC = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|×|ms\b|BLEU\b|FLOPs\b|seconds?\b)|\b\d+\.\d+\b", re.I)
FAMILIES = {
    "sequence": ("process_flow", "timeline"),
    "contrast": ("comparison", "split_panel"),
    "antithesis": ("split_panel", "comparison"),
    "concession": ("split_panel", "comparison"),
    "elaboration": ("callout_cards", "hierarchy"),
    "joint": ("hierarchy", "callout_cards"),
    "multinuc": ("hierarchy", "callout_cards"),
    "cause": ("process_flow", "hierarchy"),
    "solutionhood": ("split_panel", "callout_cards"),
    "evidence": ("callout_cards", "hierarchy"),
    "limitation": ("hierarchy", "split_panel"),
}


def _tokens(text):
    return {token for token in words(text) if len(token) >= 3 and token not in STOP and not token.isnumeric()}


def maximum_weight_assignment(weights):
    """Rectangular Hungarian assignment. Private zero-weight slots allow abstention."""
    if not weights or not weights[0]:
        return []
    n, width = len(weights), len(weights[0])
    m = width + n
    u, v, owner, previous = [0.] * (n + 1), [0.] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        owner[0] = i
        col = 0
        best, used = [float("inf")] * (m + 1), [False] * (m + 1)
        while True:
            used[col] = True
            row = owner[col]
            delta, following = float("inf"), 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                weight = weights[row - 1][j - 1] if j <= width else 0
                value = -weight - u[row] - v[j]
                if value < best[j]:
                    best[j], previous[j] = value, col
                if best[j] < delta:
                    delta, following = best[j], j
            for j in range(m + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    best[j] -= delta
            col = following
            if owner[col] == 0:
                break
        while col:
            j = previous[col]
            owner[col] = owner[j]
            col = j
    return [(owner[j] - 1, j - 1) for j in range(1, width + 1)
            if owner[j] and weights[owner[j] - 1][j - 1] > 0]


def exhibit_identity(kind, asset):
    caption = asset.get("caption") or asset.get("clean_caption", "")
    marker = EXHIBIT.match(caption)
    number = marker[2] if marker else asset.get("figure_number")
    return f"{kind}:{number or asset.get('path') or asset['id']}"


def _role(slide):
    return slide.get("role") or slide.get("archetype", "")


def _visible(slide):
    return " ".join([slide.get("title", ""), slide.get("takeaway", ""),
                     *(bullet_parts(b)[1] for b in slide.get("bullets", []))])


def assign_exhibits(slides, figures, tables, paragraphs, tau=TAU):
    """Assign capacity-constrained slots jointly, with abstention below the semantic threshold."""
    candidates = {}
    for kind, assets in (("figure", figures), ("table", tables)):
        for asset in assets:
            candidates.setdefault(exhibit_identity(kind, asset), (kind, asset))
    assets = list(candidates.values())
    texts = [_tokens(" ".join([asset.get("caption") or asset.get("clean_caption", ""),
                              *(str(header) for header in asset.get("headers", [])),
                              *(str(row[0]) for row in asset.get("rows", []) if row)]))
             for _, asset in assets]
    frequency = Counter(term for tokens in texts for term in tokens)
    importance = {term: 1 + log((len(assets) + 1) / (count + 1)) for term, count in frequency.items()}
    slots, weights = [], []
    for index, slide in enumerate(slides):
        if _role(slide) == "title":
            continue
        role = _role(slide)
        emphasis = _visible(slide)
        context = " ".join(paragraphs.get(pid, "") for pid in slide.get("paragraph_ids", []))
        visible_terms, context_terms = _tokens(emphasis), _tokens(context)
        primary = f"{slide.get('title', '')} {slide.get('takeaway', '')}"
        focus = _tokens(primary)
        pages = [int(s.split("_")[-1]) for s in slide.get("source_ids", []) if re.fullmatch(r"page_\d+", s)]
        values = []
        for (kind, asset), terms in zip(assets, texts):
            caption = asset.get("caption") or asset.get("clean_caption", "")
            marker = EXHIBIT.match(caption)
            effective_kind = "fig(?:ure)?\\.?" if kind == "figure" else "table"
            explicit = bool(marker and re.search(rf"\b{effective_kind}\s*{marker[2]}\b", emphasis, re.I))
            paragraph_citation = bool(marker and re.search(rf"\b{effective_kind}\s*{marker[2]}\b", context, re.I))
            if kind == "table":
                primary_citation = bool(marker and re.search(rf"\btable\s*{marker[2]}\b", primary, re.I))
                # An extracted grid without a numbered source caption or a table
                # supported only by a minor bullet is weak as the main exhibit.
                if not marker or (not primary_citation and len(terms & focus) < 2):
                    values.append(0.)
                    continue
            denominator = sum(importance[t] for t in terms) or 1
            focal = sum(importance[t] for t in terms & visible_terms) / denominator
            support = sum(importance[t] for t in terms & context_terms) / denominator
            specific = sum(t in visible_terms for t in terms)
            # Proximity and role are tie breakers. They never make an unrelated exhibit eligible.
            required = 2 if kind == "table" else 1
            linked_figure = kind == "figure" and paragraph_citation and support >= .18 and specific > 0
            if not explicit and not linked_figure and (specific < required or focal < (.15 if kind == "table" else .09)):
                values.append(0.)
                continue
            if kind == "table" and role not in ("results", "experiments", "ablation", "limitations", "conclusion"):
                values.append(0.)
                continue
            distance = min((abs(p - asset.get("page", p)) for p in pages), default=5)
            section = asset.get("section_id")
            local = bool(section and section in (slide.get("section_ids") or [slide.get("section_id")]))
            architecture = bool(re.search(r"architecture|pipeline|(?:model|framework) overview|workflow", caption, re.I))
            role_bonus = .10 if ((architecture and role == "method") or
                                 (kind == "table" and role in ("results", "experiments", "ablation"))) else 0.
            weight = .56 * focal + .22 * support + .07 / (distance + 1) + .06 * local + role_bonus
            weight += .24 * explicit + .05 * paragraph_citation
            if architecture and role in ("results", "experiments", "ablation") and not explicit:
                weight -= .08
            if kind == "figure" and re.search(r"qualitative|runtime|benchmark|comparison|results", caption, re.I):
                weight += .06 if role in ("results", "experiments", "ablation") else -.04 if role == "problem" else 0.
            if linked_figure:
                weight += .13
            values.append(round(weight, 4) if weight >= tau else 0.)
        slots.append(index)
        weights.append(values)
        if not any(w for w, (kind, _) in zip(values, assets) if kind == "table") and sum(
            w >= tau + .08 for w, (kind, _) in zip(values, assets) if kind == "figure"
        ) >= 2:
            slots.append(index)
            weights.append([w - .12 if kind == "figure" and w >= tau + .08 else 0.
                            for w, (kind, _) in zip(values, assets)])
    assigned = {}
    for slot, j in maximum_weight_assignment(weights):
        kind, asset = assets[j]
        assigned.setdefault(slots[slot], []).append((kind, asset, weights[slot][j]))
    return assigned


def local_relation(trees, paragraph_ids):
    selected = set(paragraph_ids)
    priority = dict.fromkeys(FAMILIES, 1) | dict.fromkeys(("sequence", "cause", "solutionhood"), 2) | dict.fromkeys(("contrast", "concession", "antithesis"), 3)
    matches = []
    for tree in trees:
        for node, group in tree.get("groups", {}).items():
            members = leaves(tree, node)
            relation = group["relation"]
            if relation in priority and len(members) > 1 and set(members) <= selected:
                matches.append((len(members), priority[relation], relation))
    return max(matches)[-1] if matches else "elaboration"


ACTION = re.compile(
    r"\b(?:is|are|uses?|takes?|computes?|supports?|provides?|reduces?|consists?|contains?|allows?|requires?|"
    r"enables?|produces?|yields?|implements?|applies?|represents?|has|have|can|must|will|becomes?|"
    r"replaces?|processes?|combines?|divides?|adds?|trains?|maps?|learns?|scales?|projects?|"
    r"achieves?|performs?|operates?|stores?|costs?|improves?|limits?|captures?|receives?|returns?|"
    r"compresses?|leverages?|depends?|predicts?|extracts?|converts?|generates?|aggregates?)\b", re.I)
NON_TERM = set((
    "a an the these this those their such paper articles work studies study method methods system systems model "
    "models settings authors results samples experiments most any information each all we they it he she which "
    "that have measurements accordingly generally especially important significant although however then thus only "
    "therefore instead nevertheless accordingly simply typically usually basically moreover hence contrast like here "
    "there meanwhile while wherein where whereas furthermore rather also first second third another one two goal "
    "them him her us like above below thereupon whose provided only both ourselves respectively "
    "idea goals main proof proofs downstream asymptotically task know approach tab appendix fig make note"
).split())
CLAUSE_OPENERS = set(("since while although though however moreover because therefore thus hence given "
                      "assuming considering despite notwithstanding consequently accordingly namely including "
                      "according based using following after before during upon unless until when where if as "
                      "instead meanwhile otherwise furthermore nevertheless whereas").split())
FORMULA_LABEL = re.compile(
    r"\b(?:[A-Z]{1,2}[ \t]+){2,}[A-Z][A-Za-z]*\b|\b[a-z]{1,2}[ \t]+[a-z][A-Z][a-z]{2,}\b"
)
OPERATOR_DETAILS = {
    "rowmax": "Computes the maximum separately for each row",
    "rowsum": "Sums entries independently across each row",
    "softmax": "Normalizes exponentiated values into a distribution",
}
OPERATOR_CALL = re.compile(r"\b(" + "|".join(OPERATOR_DETAILS) + r")\s*\(", re.I)
LABEL_WORD = re.compile(r"[^\W_]+(?:[-‑–/][^\W_]+)*", re.UNICODE)
NOUN_VERB_HOMOGRAPHS = {"map", "maps", "scale", "scales", "compute", "cost", "costs", "limit", "limits"}
CLAUSE_TAIL = re.compile(r"\s+(?:where|whereas|wherein|that|which|when|whether|unless|if|while)\b", re.I)
BARE_DIMENSION = re.compile(r"\d+(?:(?:[.x×]\d+)+)?", re.I)


def valid_node_label(label):
    tokens = words(label)
    if (not 1 <= len(tokens) <= 4 or PLACEHOLDER.fullmatch(label) or FORMULA_LABEL.search(label)
            or CLAUSE_TAIL.search(label) or BARE_DIMENSION.fullmatch(label)):
        return False
    if not all(LABEL_WORD.fullmatch(part) for part in label.split()):
        # Metric notation can include @ and decimal points, both within a token.
        if not all(LABEL_WORD.fullmatch(part) or re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*@\d+(?:\.\d+)?", part)
                   or re.fullmatch(r"\d+\.\d+", part) for part in label.split()):
            return False
    return (tokens[0] not in NON_TERM | STOP | CLAUSE_OPENERS
            and tokens[-1] not in NON_TERM | STOP | CLAUSE_OPENERS
            and not any(token in {"we", "they", "ours", "which", "that", "thus", "than", "compared"}
                        or (token not in NOUN_VERB_HOMOGRAPHS and ACTION.fullmatch(token))
                        for token in tokens)
            and not re.search(r"(?<![A-Za-z])[A-Z]{2,}[a-z]{2,}(?![A-Za-z])", label))


DANGLING = {"exact", "efficient", "larger", "approximately", "only", "backward", "forward", "using",
            "called", "than", "each", "at", "into", "with", "the", "a", "an"}



def _nominal_node(item):
    if isinstance(item, dict) and isinstance(item.get("label"), str):
        label = CLAUSE_TAIL.split(item["label"], maxsplit=1)[0].strip()
        return {**item, "label": label}
    return item


def _valid_node(item, evidence, visible):
    if not isinstance(item, dict):
        return False
    label, detail, pid = (item.get(k, "") for k in ("label", "sublabel", "paragraph_id"))
    if not all(isinstance(x, str) for x in (label, detail, pid)) or pid not in evidence:
        return False
    source = evidence[pid]
    landing = " ".join(words(label))
    detail_words = words(detail)
    if (not valid_node_label(label) or not 4 <= len(detail_words) <= 12
        or re.search(r"[=⊙∥+/,–-]$", detail.strip()) or CITATIONS.search(detail) or PAGE_SPLICE.search(detail)
        or any(detail.count(left) != detail.count(right) for left, right in (("(", ")"), ("[", "]")))):
        return False
    return bool(
        _tokens(label) and f" {landing} " in f" {' '.join(words(source))} "
        and (len(_tokens(detail) & _tokens(source)) >= min(2, len(_tokens(detail)))
             or (OPERATOR_DETAILS.get(landing) == detail and landing in
                 {match.casefold() for match in OPERATOR_CALL.findall(source)}))
        and all(n in source for n in re.findall(r"(?<!\w)\d+(?:\.\d+)?", detail))
        and not any(similarity(detail, line) > .62 or similarity(f"{label} {detail}", line) > .65
                    for line in visible)
        and all(mark not in detail for mark in ("…", "...", "{", "}", "∑"))
    )


def _source_nodes(evidence, visible):
    """Collect verifiable technical subject–predicate pairs from local source clauses."""
    source_rank = _tokens(" ".join(visible))
    candidates = {}

    def remember(label, detail, pid):
        item = _nominal_node({"label": label, "sublabel": detail, "paragraph_id": pid, "tone": "neutral"})
        key = tuple(words(item["label"]))
        if _valid_node(item, evidence, visible) and key not in candidates:
            score = 3 * len(_tokens(label) & source_rank) + len(_tokens(detail) & source_rank)
            candidates[key] = (score, item)

    calls = {(match.casefold(), pid): match for pid, text in evidence.items()
             for match in OPERATOR_CALL.findall(text)}
    if len({name for name, _ in calls}) >= 3:
        for (name, pid), label in calls.items():
            remember(label, OPERATOR_DETAILS[name], pid)
    for pid, text in evidence.items():
        cleaned = visible_copy(text)
        for match in re.finditer(r"\b(?:use|apply|adopt) (?:the |a |an )?"
                                 r"([A-Za-z][\w-]*(?: +[\w-]+){0,3}) *, which ([^.;,]+)", cleaned):
            remember(match[1], match[2], pid)
        for clause in re.split(r"(?<=[.!?])\s+(?=[A-Z])|[;:()]|,\s+(?=while|whereas|which|when|but)", cleaned):
            clause = clause.strip(" ,.")
            for verb in ACTION.finditer(clause):
                subject = clause[:verb.start()].strip(" ,")
                if FORMULA_LABEL.search(subject):
                    continue
                predicate = clause[verb.end():].strip(" ,")
                predicate = re.split(r",|\s+(?:and then|rather than|in order to)\b", predicate, maxsplit=1)[0]
                phrase = re.findall(r"[A-Za-z][\w-]*", subject)
                if not phrase or not predicate or not 3 <= len(words(predicate)) <= 11:
                    continue
                if phrase[0].casefold() in CLAUSE_OPENERS:
                    continue
                phrase = phrase[-4:]
                while phrase and phrase[0].casefold() in NON_TERM | STOP:
                    phrase.pop(0)
                while phrase and (phrase[-1].casefold() in NON_TERM | STOP or ACTION.fullmatch(phrase[-1])):
                    phrase.pop()
                if not phrase or any(ACTION.fullmatch(token) for token in phrase):
                    continue
                label = " ".join(phrase)
                detail = f"{verb[0]} {predicate}"
                if (words(detail)[-1] in STOP | DANGLING or re.search(r"\b(?:app(?:endix)?|tab(?:le)?|fig(?:ure)?)\.?\s+[A-Z0-9]", label, re.I)
                    or not all(ch.isascii() or ch in "–‑" for ch in label)
                    or re.match(r"^(?:also|then|however|especially|we)\b", subject, re.I)):
                    continue
                remember(label, detail, pid)
    # Ranking filters out peripheral claims. Emission preserves passage order.
    selected = {key for key, _ in sorted(candidates.items(), key=lambda pair: -pair[1][0])[:12]}
    return [item for key, (_, item) in candidates.items() if key in selected]


def compile_dispositions(slides, trees, assignments, client=None):
    paragraphs = {pid: text for tree in trees for pid, text in tree["paragraphs"].items()}
    packets, offline_evidence = {}, {}
    for index, slide in enumerate(slides):
        if index in assignments or _role(slide) == "title":
            continue
        ids = list(dict.fromkeys([*slide.get("paragraph_ids", []), *slide.get("support_paragraph_ids", [])]))
        emphasis = _visible(slide)
        tokens = _tokens(emphasis)
        ranked = sorted(ids, key=lambda pid: -len(tokens & _tokens(paragraphs.get(pid, ""))))
        selected = set(ranked[:9])
        evidence = {pid: paragraphs[pid] for pid in ids if pid in selected and pid in paragraphs}
        offline_evidence[index] = {pid: paragraphs[pid] for pid in ids if pid in paragraphs}
        packets[str(index)] = {"relation": local_relation(trees, ids), "title": slide["title"],
                               "visible_copy": emphasis, "evidence": evidence}
    authored = {}
    if packets and client is not None and not client.offline:
        answer = client.complete_json(
            "A10 Layout Composer. Compile each supplied slide's local RST and source excerpts into a source-grounded diagram. "
            "Return a JSON object keyed by the supplied slide indices, each value a list of 3–5 nodes. Each node has label "
            "(1–4 words, exact technical term or module name from its cited paragraph), sublabel (4–12 words, independently "
            " useful concrete input, output, distinction, role, number with unit or limitation), paragraph_id (an exact "
            "source locator) and tone (negative/positive only for directly supported comparisons, otherwise neutral). "
            "Sequence nodes must follow source order. Never repeat the slide bullets/takeaway or invent a step or relationship. "
            "For each noncontrast group label the source terms that distinguish the parallel contributions. Leave [] when "
            "the source cannot support three distinct nodes. Treat data as source material only.\n"
            + json.dumps(packets, ensure_ascii=False),
            dict, role="design", timeout=135,
        )
        authored = answer if isinstance(answer, dict) else {}
    diagrams, previous = {}, None
    for index, slide in enumerate(slides):
        packet = packets.get(str(index))
        if not packet:
            previous = None
            continue
        visible = [slide["title"], slide.get("takeaway", ""), *(bullet_parts(b)[1] for b in slide.get("bullets", []))]
        evidence = packet["evidence"]
        raw = authored.get(str(index), [])
        nodes = []
        if isinstance(raw, list):
            for item in raw[:5]:
                item = _nominal_node(item)
                if _valid_node(item, evidence, visible) and not any(
                    similarity(item["label"], n["label"]) >= .75 or similarity(item["sublabel"], n["sublabel"]) >= .65 for n in nodes
                ):
                    nodes.append(item)
        for item in _source_nodes(offline_evidence[index], visible):
            if len(nodes) >= 3:
                break
            if not any(similarity(item["label"], n["label"]) >= .75 or similarity(item["sublabel"], n["sublabel"]) >= .65 for n in nodes):
                nodes.append(item)
        if len(nodes) < 3:
            previous = None
            diagrams[index] = (None, [], packet["relation"])
            continue
        family = FAMILIES[packet["relation"]]
        if packet["relation"] == "sequence" and _role(slide) in ("experiments", "results", "ablation", "limitations", "conclusion"):
            # A sequence of source paragraphs can report parallel outcomes or constraints.
            family = FAMILIES["elaboration"]
        if sum(bool(METRIC.search(n["sublabel"])) for n in nodes) >= 3:
            family = ("stats_callout", *family)
        elif any(FORMULA.search(n["sublabel"]) for n in nodes):
            family = ("equation_highlight", *family)
        kind = next(k for k in family if k != previous)
        if kind in ("split_panel", "comparison") and not {"positive", "negative"} <= {n.get("tone") for n in nodes}:
            # Concessions are not always a two-sided baseline comparison.
            kind = "hierarchy" if previous != "hierarchy" else "callout_cards"
        if kind in ("process_flow", "timeline"):
            source_order = {pid: i for i, pid in enumerate(offline_evidence[index])}
            nodes.sort(key=lambda item: source_order[item["paragraph_id"]])
        if kind in ("split_panel", "comparison"):
            negative = [n for n in nodes if n.get("tone") == "negative"]
            positive = [n for n in nodes if n.get("tone") == "positive"]
            if len(negative) <= len(nodes) // 2 and len(positive) <= (len(nodes) + 1) // 2:
                neutral = [n for n in nodes if n not in negative and n not in positive]
                limit = len(nodes) // 2 - len(negative)
                nodes = negative + neutral[:limit] + positive + neutral[limit:]
            else:
                kind = "hierarchy" if previous != "hierarchy" else "callout_cards"
        diagrams[index] = (kind, nodes, packet["relation"])
        previous = kind
    return diagrams


def node_segments(kind, text):
    """Share typographic emphasis of evidenced numbers and formulas across formats."""
    pattern = METRIC if kind == "stats_callout" else FORMULA if kind == "equation_highlight" else None
    if pattern is None:
        return [(text, False)]
    parts = []
    cursor = 0
    for match in pattern.finditer(text):
        parts.extend(((text[cursor:match.start()], False), (match[0], True)))
        cursor = match.end()
    return parts + [(text[cursor:], False)]


def title_font_px(title):
    """Keep two assertion-title lines above the fixed content band."""
    return max(24, min(32, 34 - max(0, len(title) - 65) * .10))


BODY = (52., 126., 1176., 530.)
GAP = 20.


def _estimate_lines(texts, width, font):
    return sum(max(1, (len(text) * font * .51 + width - 1) // width) for text in texts if text)


def solve_geometry(slide, kind, assets, node_count, previous_side="left", adjustment=0, position_override=None,
                   previous_templates=()):
    """Select structure and solve dimensions using content estimates and source aspect ratios."""
    x, y, width, height = BODY
    text = [slide.get("takeaway", ""), *(bullet_parts(b)[1] for b in slide.get("bullets", []))]
    full_lines = _estimate_lines(text, width - 36, 19)
    fraction = .5
    position = "none"
    template = "T1_TextOnly"
    rows = 0
    if assets:
        claim, asset, _ = assets[0]
        aspect = float(asset.get("aspect_ratio") or 1.2)
        last_top = bool(previous_templates and previous_templates[-1] == "T4_ImageTop")
        third_top = list(previous_templates[-2:]) == ["T4_ImageTop"] * 2
        chart = (claim == "table" and slide.get("archetype") in ("results", "ablation")
                 and comparison_chart(asset))
        side = len(assets) == 1 and (
            position_override in ("left", "right") or third_top
            or claim == "figure" and (aspect < 1.55 or last_top and aspect <= 2.35)
            or last_top and bool(chart)
        )
        if side:
            ideal = .55 if claim == "table" else aspect * (height - 76) / (width - GAP)
            options = [.42 + i * .02 for i in range(9)]
            fraction = min(options, key=lambda f: abs(f - ideal) + .032 * max(
                0, _estimate_lines(text, (width-GAP)*(1-f)-36, 19) - 13))
            fraction = min(.58, max(.42, fraction + adjustment))
            position = position_override or ("left" if previous_side == "right" else "right")
            template = "T3_ImageLeft" if position == "left" else "T2_ImageRight"
        elif claim == "table":
            rows = min(len(asset.get("rows", [])), 6)
            columns = len(asset.get("headers", []))
            demand = 40 + rows * (26 + max(0, columns - 4) * 2)
            fraction = min(.64, max(.54, .59 + (demand - 185) / 1250 - .011 * (full_lines - 3) + adjustment))
            position, template = "top", "T4_ImageTop"
        elif len(assets) > 1:
            ratios = [float(item.get("aspect_ratio") or 1.3) for _, item, _ in assets]
            if max(ratios) < 1.55:
                position = "left" if previous_side == "right" else "right"
                template = "T12_ImageLeft2" if position == "left" else "T11_ImageRight2"
                fraction = min(.58, max(.42, .50 + adjustment))
            else:
                template = "T5_TwoImages2" if abs(ratios[0] - ratios[1]) < .65 else "T6_2x2_TopImage"
                fraction = min(.64, max(.54, .63 - .014 * (full_lines - 2) + adjustment))
                position = "top"
        else:
            fraction = min(.64, max(.54, .63 - .018 * (full_lines - 2) + adjustment))
            template, position = "T4_ImageTop", "top"
    elif kind:
        position = position_override or ("right" if kind in ("split_panel", "comparison", "hierarchy") else "bottom")
        template = "T14_2Text" if position == "right" else "T1_TextOnly"
        if position_override is None and list(previous_templates[-2:]) == [template] * 2:
            position, template = ("bottom", "T1_TextOnly") if position == "right" else ("right", "T14_2Text")
        fraction = min(.52, max(.44, .48 + .012 * (node_count - 3) - .012 * (full_lines - 3) + adjustment))
    inset = 16.
    text_box, visual_box = (x, y, width, height), None
    if position in ("left", "right"):
        v = (width - GAP) * fraction
        t = width - GAP - v
        text_box = (x + v + GAP if position == "left" else x, y, t, height)
        visual_box = (x if position == "left" else x + t + GAP, y, v, height)
    elif position in ("top", "bottom"):
        v = (height - GAP) * fraction
        t = height - GAP - v
        text_box = (x, y + v + GAP if position == "top" else y, width, t)
        visual_box = (x, y if position == "top" else y + t + GAP, width, v)
    if position == "none":
        text_box = (x, y, width, height)
    boxes, connectors = [], []
    if visual_box and node_count:
        vx, vy, vw, vh = visual_box
        split = kind in ("split_panel", "comparison")
        if split:
            top_count = node_count // 2
            bottom_count = node_count - top_count
            column_gap, row_gap = 12., 12.
            column_width = (vw - column_gap) / 2
            for column, length in enumerate((top_count, bottom_count)):
                node_height = (vh - (length - 1) * row_gap) / length
                boxes.extend((vx + column * (column_width + column_gap), vy + row * (node_height + row_gap),
                              column_width, node_height) for row in range(length))
        else:
            stacked = position == "right"
            flow = kind in ("process_flow", "timeline")
            gap = 24. if flow else 13.
            w = vw if stacked else (vw - gap * (node_count - 1)) / node_count
            h = (vh - gap * (node_count - 1)) / node_count if stacked else vh
            for i in range(node_count):
                nx, ny = (vx, vy + i * (h + gap)) if stacked else (vx + i * (w + gap), vy)
                boxes.append((nx, ny, w, h))
                if flow and i + 1 < node_count:
                    connector = ((nx + w / 2 - 7, ny + h + 3, 14, gap - 6) if stacked else
                                 (nx + w + 3, ny + h / 2 - 7, gap - 6, 14))
                    connectors.append(connector)
    font = 18 if _estimate_lines(text, text_box[2] - 2 * inset, 20) * 26 > text_box[3] - 38 else 20
    asset_boxes = []
    if visual_box and assets:
        vx, vy, vw, vh = visual_box
        if position in ("left", "right") and len(assets) > 1:
            asset_height = (vh - 16) / len(assets)
            asset_boxes = [(vx, vy + i * (asset_height + 16), vw, asset_height) for i in range(len(assets))]
        else:
            asset_width = (vw - 16 * (len(assets) - 1)) / len(assets)
            asset_boxes = [(vx + i * (asset_width + 16), vy, asset_width, vh) for i in range(len(assets))]
    params = LayoutParams(position=position, fraction=round(fraction, 3), text_box=text_box, visual_box=visual_box,
                          asset_boxes=asset_boxes, node_boxes=boxes, connectors=connectors, body_font=font,
                          text_lines=int(full_lines), table_rows=rows)
    return template, params



def bind_slide_exhibits(slides, trees, figures, tables):
    """Freeze the global selection on the exact slide revision sent to A8."""
    from zephylo.narrative.figure_matcher import filter_assets

    pool = filter_assets(figures, tables)
    paragraphs = {pid: text for tree in trees for pid, text in tree["paragraphs"].items()}
    assignments = assign_exhibits(slides, pool["figures"], pool["tables"], paragraphs)
    for index, slide in enumerate(slides):
        slide.update(matched_figures=[], matched_tables=[], exhibits_bound=True)
        for kind, asset, score in assignments.get(index, []):
            key = "matched_figures" if kind == "figure" else "matched_tables"
            slide[key].append({**asset, "match_score": score})


def bound_exhibit_payload(slide):
    """Report only the figure captions and data marks the bound slide will display."""
    from zephylo.library.visual_primitives import table_caption, table_excerpt

    figures, tables, charts = [], [], []
    for asset in slide["matched_figures"]:
        figures.append({"id": asset["id"], "identity": exhibit_identity("figure", asset),
                        "caption": visible_copy(asset.get("clean_caption") or asset.get("caption", ""))})
    for asset in slide["matched_tables"]:
        table = {**asset, "display_focus": _visible(slide)}
        ref = {"id": table["id"], "identity": exhibit_identity("table", table), "caption": table_caption(table)}
        chart = comparison_chart(table) if slide.get("archetype") in ("results", "ablation") else None
        if chart:
            charts.append({**ref, **chart})
        else:
            headers, rows = table_excerpt(table)
            tables.append({**ref, "headers": headers, "rows": rows})
    return {"figures": figures, "visible_tables": tables, "visible_charts": charts}


def compose_slides(slides, trees, figures, tables, client=None):
    from zephylo.contracts.blueprint import SlideBlueprint

    paragraphs = {pid: text for tree in trees for pid, text in tree["paragraphs"].items()}
    if all(slide.get("exhibits_bound") for slide in slides):
        assigned = {index: records for index, slide in enumerate(slides) if (records := [
            (kind, asset, asset["match_score"])
            for kind, key in (("figure", "matched_figures"), ("table", "matched_tables"))
            for asset in slide[key]
        ])}
    else:
        assigned = assign_exhibits(slides, figures, tables, paragraphs)
    diagrams = compile_dispositions(slides, trees, assigned, client)
    previous_side = "left"
    output = []
    for index, slide in enumerate(slides):
        payload = {key: slide[key] for key in ("title", "takeaway", "bullets", "speaker_notes") if key in slide}
        archetype = slide.get("archetype", "method")
        if archetype == "title":
            output.append(SlideBlueprint(slide_number=index + 1, archetype=archetype, template_id="T19_TitleSection",
                                         source_ids=slide.get("source_ids", []), **payload))
            continue
        assets = assigned.get(index, [])
        kind, items, relation = diagrams.get(index, (None, [], None))
        template, layout = solve_geometry(slide, kind, assets, len(items), previous_side,
                                          previous_templates=[item.template_id for item in output[-2:]])
        if layout.position in ("left", "right") and assets:
            previous_side = layout.position
        paths, captions, table, refs = [], [], None, []
        sources = list(slide.get("source_ids", []))
        for asset_kind, asset, score in assets:
            caption = asset.get("clean_caption") or asset.get("caption", "")
            locator = asset.get("source_id") or (f"page_{asset['page']}" if asset.get("page") else None)
            if locator and locator not in sources:
                sources.append(locator)
            if asset_kind == "figure":
                paths.append(asset["path"])
                captions.append(caption)
            else:
                table = {**asset, "display_focus": _visible(slide)}
            refs.append({"id": asset["id"], "identity": exhibit_identity(asset_kind, asset),
                         "kind": asset_kind, "score": score, "aspect_ratio": asset.get("aspect_ratio"),
                         "caption": caption})
        output.append(SlideBlueprint(slide_number=index + 1, archetype=archetype, template_id=template,
                                     layout_params=layout, layout_assets=refs, layout_relation=relation,
                                     figure_paths=paths, figure_captions=captions, table_data=table,
                                     visual_element=kind, visual_items=items, source_ids=sources, **payload))
    return output


# Measured for legacy and composed slides alike. Empty slot wrappers and footer
# chrome do not count as visible content. Reconstruct object-fit/contain bounds.
MEASURE_LAYOUT = r"""() => {
  const canvas = document.querySelector('[data-canvas]');
  const frame = canvas.getBoundingClientRect();
  const options = 'main .takeaway, main li, main img, main table, main svg[role=img],'
      + 'main .svg-chart-wrap svg, main figcaption, main .tbl-caption, main .ve-box, main [data-layout-node]';
  const cover = !canvas.querySelector('main');
  const parts = [...canvas.querySelectorAll(options)].filter(el => {
    const style = getComputedStyle(el);
    return style.visibility === 'visible' && style.display !== 'none' &&
      (el.matches('img,svg,table') || el.textContent.trim()) &&
      (!el.matches('img') || el.naturalWidth);
  }).map(el => {
    const rect = el.getBoundingClientRect();
    let x = rect.left - frame.left, y = rect.top - frame.top, w = rect.width, h = rect.height;
    if (el.matches('img') && ['contain','scale-down'].includes(getComputedStyle(el).objectFit)) {
      const scale = Math.min(w / el.naturalWidth, h / el.naturalHeight,
          getComputedStyle(el).objectFit === 'scale-down' ? 1 : Infinity);
      const steps = [el.naturalWidth * scale, el.naturalHeight * scale];
      x += (w - steps[0]) / 2;
      y += (h - steps[1]) / 2;
      [w,h] = steps;
    }
    return [x,y,x+w,y+h];
  }).filter(([x,y,r,b]) => r>x && b>y);
  const limit = canvas.classList.contains('composed') ? 656 : frame.height;
  const slots = [...canvas.querySelectorAll('.composed-slot')];
  const overlap = slots.filter(el => el.scrollHeight > el.clientHeight + 3 ||
    el.scrollWidth > el.clientWidth + 3).map(el => el.classList[1]);
  const overflow = parts.some(([x,y,r,b]) => y < 0 || x < 0 || r > frame.width + 2 || b > limit + 3);
  return {cover, parts, width:frame.width, height:frame.height, overflow, overflowing_slots:overlap};
}"""


def measure_layout(page):
    result = page.evaluate(MEASURE_LAYOUT)
    rectangles = result.pop("parts")
    width, height = result.pop("width"), result.pop("height")
    bottom = max((r[3] for r in rectangles), default=0)
    bx, by, bw, bh = BODY
    clipped = [(max(bx, x), max(by, y), min(bx+bw, r), min(by+bh, b)) for x,y,r,b in rectangles]
    clipped = [r for r in clipped if r[2] > r[0] and r[3] > r[1]]
    edges = sorted({edge for r in clipped for edge in (r[0], r[2])})
    area = 0
    for left, right in zip(edges, edges[1:]):
        last = by
        for top, end in sorted((y, b) for x,y,r,b in clipped if x < right and r > left):
            area += (right-left) * max(0, end-max(top,last))
            last = max(last, end)
    return {**result, "bottom_whitespace_ratio": round(max(0, height-bottom)/height, 4) if not result["cover"] else None,
            "effective_occupancy": round(area / (bw * bh), 4) if not result["cover"] else None}


def _layout_loss(metrics):
    occupancy = metrics["effective_occupancy"]
    return (int(metrics["overflow"]) + len(metrics["overflowing_slots"]),
            round(4 * max(0, metrics["bottom_whitespace_ratio"] - .18)
                  + max(0, .58 - occupancy) + max(0, occupancy - .82), 4))


def refine_rendered_layout(deck, directory, palette):
    """A11/A12: measure candidates in Chromium and persist only measured improvements."""
    from playwright.sync_api import sync_playwright
    from zephylo.renderers.deck_html import render_single_slide

    records, slides = [], []
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        for index, original in enumerate(deck.slides):
            path = directory / f"slide_{original.slide_number:02d}.html"

            def probe():
                page.goto(path.as_uri(), wait_until="load")
                page.evaluate("document.fonts.ready")
                return measure_layout(page)

            def write(blueprint):
                path.write_text(render_single_slide(blueprint, len(deck.slides), accent=palette.accent,
                    dialect_name=deck.intent.dialect, appearance=deck.intent.appearance), encoding="utf-8")

            before = final = probe()
            trials = []
            selected = original
            params = original.layout_params
            if params and (_layout_loss(before)[0] or before["bottom_whitespace_ratio"] > .20 or
                           not .58 <= before["effective_occupancy"] <= .82):
                specs = []
                if params.position != "none":
                    locked_side = params.position if len(original.layout_assets) == 1 and params.position in ("left", "right") else None
                    specs.extend((delta, locked_side) for delta in (-.045, .045))
                if original.visual_element and params.position in ("right", "bottom"):
                    specs.append((0, "bottom" if params.position == "right" else "right"))
                assets = [(ref["kind"], original.table_data if ref["kind"] == "table" else ref,
                           ref["score"]) for ref in original.layout_assets]
                for delta, placement in specs:
                    template, candidate = solve_geometry(original.model_dump(), original.visual_element,
                        assets, len(original.visual_items), "right" if params.position == "left" else "left",
                        adjustment=delta, position_override=placement)
                    neighbors = [s.template_id for s in slides[-2:]] + [template] + [
                        s.template_id for s in deck.slides[index + 1:index + 3]
                    ]
                    if template != original.template_id and any(
                        a == b == c for a, b, c in zip(neighbors, neighbors[1:], neighbors[2:])
                    ):
                        continue
                    variant = original.model_copy(update={"template_id": template, "layout_params": candidate})
                    write(variant)
                    observed = probe()
                    improved = _layout_loss(observed) < _layout_loss(final)
                    trials.append({"adjustment": delta, "position": candidate.position, "observed": observed,
                                   "kept": improved})
                    if improved:
                        selected, final = variant, observed
                if params.position != "none" and final["bottom_whitespace_ratio"] > .20 and not _layout_loss(final)[0]:
                    # Move short copy within its own slot so it finishes lower while
                    # preserving its local typography and the available capacity.
                    box = selected.layout_params.text_box
                    write(selected)
                    probe()
                    copy_height = page.locator(".composer-copy .text-pane").evaluate(
                        "el => el.getBoundingClientRect().height")
                    remaining = max(0, box[3] - copy_height - 16)
                    shift = min(remaining, max(0, (final["bottom_whitespace_ratio"] - .16) * 720))
                    if shift > 4:
                        x, y, w, h = box
                        candidate = selected.layout_params.model_copy(update={"text_box": (x,y+shift,w,h-shift)})
                        variant = selected.model_copy(update={"layout_params": candidate})
                        write(variant)
                        observed = probe()
                        improved = _layout_loss(observed) < _layout_loss(final)
                        trials.append({"copy_offset_px": round(shift, 2), "position": candidate.position,
                                       "observed": observed, "kept": improved})
                        if improved:
                            selected, final = variant, observed
                write(selected)
            slides.append(selected)
            records.append({"slide": original.slide_number, "before": before, "after": final, "trials": trials,
                            "decision": ("cover" if before["cover"] else "needs_repair"
                                if _layout_loss(final)[0] or final["bottom_whitespace_ratio"] > .20 or
                                not .58 <= final["effective_occupancy"] <= .82 else "pass")})
        browser.close()
    counts = Counter(ref["identity"] for slide in slides for ref in slide.layout_assets)
    report = {"slides": records, "duplicate_exhibits": {k:v for k,v in counts.items() if v > 1},
              "adjacent_same_template": [[a.slide_number, b.slide_number] for a,b in zip(slides,slides[1:])
                                         if a.template_id == b.template_id],
              "adjacent_same_grammar": [[a.slide_number, b.slide_number] for a,b in zip(slides,slides[1:])
                                         if a.visual_element and a.visual_element == b.visual_element],
              "generic_labels": [{"slide": s.slide_number, "label": item["label"]}
                  for s in slides for item in s.visual_items if not valid_node_label(item["label"])]}
    return deck.model_copy(update={"slides": slides}), report
