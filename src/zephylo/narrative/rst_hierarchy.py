"""Binary RST trees with complete EDU coverage and auditable provenance."""

import re

RST = frozenset("elaboration explanation context purpose evaluation organization evidence cause solutionhood concession limitation".split())
MULTINUC = frozenset("joint same-unit contrast sequence".split())


def paragraphs_for(section):
    """Rejoin PDF equation-wrap continuations while retaining all cited page locators."""
    paragraphs = section.get("paragraphs") or re.split(r"\n\s*\n", section.get("text", ""))
    cleaned = []
    locators = []
    paragraph_sources = section.get("paragraph_sources", [])
    for index, text in enumerate(paragraphs):
        text = re.sub(r"!\[[^]]*\]\([^)]*\)|\$[^$]+\$|\[\d+(?:[ ,–-]+\d+)*\]", "", text)
        text = " ".join(text.split())
        if re.match(r"^(?:Figure|Table|Fig\.)\s+\d+\s*[:.]", text, re.I):
            continue
        if not text:
            continue
        sources = [paragraph_sources[index]] if index < len(paragraph_sources) else section.get("source_ids", [])
        continuation = re.match(r"^(?:[a-z]|[0-9∈∑∂=])", text)
        if cleaned and (cleaned[-1].endswith("-") or
                        continuation and not re.search(r"[.!?]$", cleaned[-1])):
            if cleaned[-1].endswith("-") and text[0].islower():
                cleaned[-1] = cleaned[-1][:-1] + text
            else:
                cleaned[-1] += " " + text
            locators[-1] = list(dict.fromkeys(locators[-1] + sources))
        elif len(text) >= 20 and re.search(r"[A-Za-z]{3,}", text):
            cleaned.append(text)
            locators.append(sources)
    texts = {f"{section['id']}_{i}": text for i, text in enumerate(cleaned)}
    return texts, dict(zip(texts, locators))


def validate_tree(root, groups, paragraphs):
    """Check node shape, connectivity and one occurrence of every EDU."""
    if not isinstance(root, str) or not isinstance(groups, dict) or len(groups) != max(0, len(paragraphs) - 1):
        return False
    if not paragraphs:
        return root == "" and not groups
    seen = set()
    pending = [root]
    while pending:
        node = pending.pop()
        if not isinstance(node, str) or node in seen:
            return False
        seen.add(node)
        if node in paragraphs:
            continue
        group = groups.get(node)
        if not isinstance(group, dict) or node == "":
            return False
        kind = group.get("type")
        relation = group.get("relation")
        if not isinstance(relation, str):
            return False
        if kind == "rst" and relation in RST:
            children = ("nucleus", "satellite")
        elif kind == "multinuc" and relation in MULTINUC:
            children = ("left", "right")
        else:
            return False
        if set(group) != {"type", "relation", *children}:
            return False
        pending.extend(group[key] for key in children)
    return not (set(paragraphs) & set(groups)) and seen == set(paragraphs) | set(groups)


def leaves(tree, node):
    group = tree["groups"].get(node)
    if group is None:
        return [node] if node else []
    keys = ("nucleus", "satellite") if group["type"] == "rst" else ("left", "right")
    return [leaf for key in keys for leaf in leaves(tree, group[key])]


def deterministic_tree(paragraphs):
    groups = {}

    def compose(ids):
        if len(ids) < 2:
            return next(iter(ids), "")
        split = len(ids) // 2
        left, right = compose(ids[:split]), compose(ids[split:])
        text = paragraphs[ids[split]].casefold()
        signals = (
            (r"however|limitation|fails?\b|cannot", "limitation"),
            (r"baseline|outperform|accuracy|\bauc\b|results? (show|in)", "evidence"),
            (r"because|therefore|as a result", "cause"),
            (r"specifically|for example|in particular", "elaboration"),
        )
        relation = next((label for pattern, label in signals if re.search(pattern, text)), None)
        if relation is None and len(ids) == 2:
            relation = "elaboration"
        node = f"g{len(groups) + 1}"
        groups[node] = (
            {"type": "rst", "relation": relation, "nucleus": left, "satellite": right}
            if relation else
            {"type": "multinuc", "relation": "sequence", "left": left, "right": right}
        )
        return node

    root = compose(list(paragraphs))
    return root, groups
