"""Shared visible-copy checks for slide authoring, rendering, and evaluation."""

import re
import unicodedata

CITATIONS = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")
SECTION = re.compile(r"^\d+(?:\.\d+)*\.?\s+(?=[A-Z])")
PAGE_SPLICE = re.compile(r"\b([a-z]{3,})\d{1,2}\s+(ods|ing|ed|tion|tions|tional|ment|ments|ors|ures|ations|ence|ances|ties)\b")
TRANSITION = re.compile(r"^(?:Hence|Moreover|Furthermore|Nevertheless|Therefore|For instance|As such),?\s+", re.I)
ELLIPSIS = re.compile(r"\.{3,}|…")
ANCHOR = re.compile(r"^\*\*([^*]{2,45}:)\*\*\s*(.+)$")


def clean_pdf_text(text):
    """Remove common extraction noise while preserving technical identifiers."""
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(?i)\bstructure-from\s*[-–]?\s*motion\b", "structure-from-motion", text)
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    text = re.sub(r"(?<=[a-z])- +(ent|ing|tion|ment|ments|ence|ance|ances)\b", r"\1", text)
    text = PAGE_SPLICE.sub(r"\1\2", text)
    return "".join(c for c in text if ord(c) >= 32 or c in "\n\t")


def visible_copy(text):
    """Clean slide-only citations and prose transitions."""
    text = CITATIONS.sub("", clean_pdf_text(text))
    text = TRANSITION.sub("", text.strip())
    return re.sub(r"\s+([.,:])", r"\1", " ".join(text.split()))


def bullet_parts(text):
    """Return the bold anchor and speech copy."""
    match = ANCHOR.fullmatch(text)
    return match.groups() if match else ("", text)


def words(text):
    return re.findall(r"[\w]+(?:[-'][\w]+)*", text.casefold())


def similarity(a, b):
    left, right = words(a), words(b)
    if not left or not right:
        return 0.0
    return len(set(left) & set(right)) / max(len(set(left)), len(set(right)))


def visible_issues(title, takeaway, bullets, visual_items=(), caption="", *, require_anchors=False):
    issues = []
    if SECTION.search(title):
        issues.append(("section_heading", "header h1"))
    for selector, value in [("header h1", title), (".takeaway", takeaway),
                            (".tbl-caption", caption), *[(f".bullets li:nth-child({i})", b)
                            for i, b in enumerate(bullets, 1)]]:
        for code, pattern in (("citation_fragment", CITATIONS), ("page_word_splice", PAGE_SPLICE),
                              ("truncation", ELLIPSIS), ("paper_transition", TRANSITION)):
            if pattern.search(value):
                issues.append((code, selector))
        if re.search(r"\b(?:Structure-fromMotion|the|from|and|which|of|with|to)\s*$", value, re.I):
            issues.append(("incomplete_copy", selector))
    for i, bullet in enumerate(bullets, 1):
        selector = f".bullets li:nth-child({i})"
        if len(words(bullet)) > (22 if require_anchors else 26):
            issues.append(("long_bullet", selector))
        if require_anchors and not ANCHOR.fullmatch(bullet):
            issues.append(("missing_bold_anchor", selector))
    seen_cards = set()
    for i, item in enumerate(visual_items, 1):
        card_key = tuple(words(str(item.get("sublabel", ""))))
        if card_key and card_key in seen_cards:
            issues.append(("repeated_visual_copy", f".ve-box item {i}"))
        seen_cards.add(card_key)
        visual = str(item.get("label", "")) + " " + str(item.get("sublabel", ""))
        if any(similarity(value, candidate) > .65 for value in (title, takeaway) for candidate in
               (visual, str(item.get("sublabel", "")))):
            issues.append(("repeated_visual_copy", f".ve-box item {i}"))
    return issues
