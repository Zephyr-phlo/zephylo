"""Render-based, calibrated deck-quality measurements."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import groupby
import math
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

from zephylo.narrative.slide_quality import CITATIONS, ELLIPSIS, PAGE_SPLICE, bullet_parts, words

MEASURES = ("variety", "card_uniqueness", "card_relevance", "vertical_balance",
            "body_font", "originality", "image_utilization", "text_cleanliness")
WEIGHTS = dict(zip(MEASURES, (.12, .11, .08, .07, .08, .18, .08, .28)))
SNAPSHOT = r"""() => {
 const canvas = document.querySelector('[data-canvas]') || document.body;
 const frame = canvas.getBoundingClientRect();
 const shown = (e) => {
   const r=e.getBoundingClientRect(), s=getComputedStyle(e);
   return r.width>0 && r.height>0 && s.visibility==='visible' && s.display!=='none' && s.opacity!=='0';
 };
 const pick = (sel) => [...canvas.querySelectorAll(sel)].filter(shown);
 const content = pick('main .takeaway, main .bullets li, main img, main table, main .ve-box, main figure, main .text-pane');
 const body = pick('main .takeaway, main .bullets li, main .ve-box strong, main .ve-box span, main .ve-box small');
 const describe = (e,i) => ({text:e.innerText, selector:e.tagName.toLowerCase()+'['+i+']',
   font:Math.min(...[e,...e.querySelectorAll('*')].filter(shown).filter(n=>n.innerText?.trim()).map(n=>parseFloat(getComputedStyle(n).fontSize))) * 1280/frame.width});
 const heading=canvas.querySelector('h1');
 return {template:[...canvas.classList].find(c=>/^tpl-t\d+$/.test(c)) || null,
  title:heading?.innerText || '',
  takeaway:pick('.takeaway')[0]?.innerText || '',
  bullets:pick('.bullets li').map(describe), body:body.filter(e=>e.innerText?.trim()).map(describe),
  text:pick('header h1, main .takeaway, main .bullets li, main figcaption, main .tbl-caption, main td, main .ve-box strong, main .ve-box span, main .ve-box small').map(describe),
  cards:pick('.ve-card, .ve-stat, .ve-step, .ve-pane, .ve-banner, .ve-row').map(describe),
  images:pick('img').filter(e=>e.complete && e.naturalWidth).map(e=>e.currentSrc),
  gap: content.length ? (Math.min(...content.map(x=>x.getBoundingClientRect().top))-frame.top)/frame.height : 1
 };
}"""


def normalized(text):
    return " ".join(words(text))


def similarity(left, right):
    left, right = normalized(left), normalized(right)
    return SequenceMatcher(None, left, right, autojunk=False).ratio() if left and right else 0


def tfidf_relevance(text, takeaway):
    """Cosine on a fixed two-document TF-IDF vocabulary, with light English stemming."""
    stop = {"the", "and", "with", "from", "this", "that", "for", "are", "was", "can", "into", "using"}
    counts = [Counter(re.sub(r"(?:ing|ed|s)$", "", token) for token in words(value)
                      if len(token) >= 3 and token not in stop) for value in (text, takeaway)]
    a, b = ({key: value * (1 + math.log(3 / (1 + sum(key in c for c in counts))))
             for key, value in count.items()} for count in counts)
    norm = math.sqrt(sum(x*x for x in a.values()) * sum(x*x for x in b.values()))
    return sum(x * b.get(key, 0) for key, x in a.items()) / norm if norm else 0.0


class SourceSentences:
    def __init__(self, source):
        self.texts = [normalized(s) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n\s*\n", source)]
        self.index = defaultdict(set)
        for i, sentence in enumerate(self.texts):
            for word in set(sentence.split()):
                self.index[word].add(i)

    def overlap(self, text):
        text = normalized(bullet_parts(text)[1])
        tokens = set(text.split())
        if len(text) < 25:
            return 0
        candidates = Counter(i for token in tokens for i in self.index[token])
        return max((SequenceMatcher(None, text, self.texts[i], autojunk=False)
                    .find_longest_match().size / len(text)
                    for i, shared in candidates.items() if shared >= max(2, len(tokens) * .45)), default=0)


def score_pages(pages, source="", extracted=()):
    """Score every family independently and retain the exact rendered evidence for penalties."""
    issues = []
    source_index = SourceSentences(source)

    def add(kind, page, selector, value, threshold, blocker=False, **details):
        issues.append(dict(kind=kind, slide=page, selector=selector, value=round(value, 4),
                           threshold=threshold, severity="blocker" if blocker else "penalty", **details))

    cards = []
    used = set()
    for template, group in groupby(pages, key=lambda page: page["template"]):
        streak = list(group)
        if template:
            for offset, page in enumerate(streak[1:], 2):
                add("variety", page["slide"], "[data-canvas]", offset, 3, offset >= 3, template=template)
    for page in pages:
        number = page["slide"]
        for uri in page.get("images", []):
            used.add(Path(unquote(urlsplit(uri).path)).name)
        if re.match(r"^\d+(?:\.\d+)*[.:]?\s+(?=[A-Z])", page.get("title", "")):
            add("text_cleanliness", number, "h1", 1, 0, True, contamination="section_heading")
        for element in page.get("text", []):
            for pattern, name in ((CITATIONS, "citation"), (ELLIPSIS, "truncation"), (PAGE_SPLICE, "page_splice")):
                if match := pattern.search(element["text"]):
                    add("text_cleanliness", number, element["selector"], 1, 0, True,
                        contamination=name, excerpt=match[0])
        if page.get("template") == "tpl-t19":
            continue
        if page["gap"] > .18:
            add("vertical_balance", number, "main", page["gap"], .18)
        for element in page.get("body", []):
            if element["font"] is not None and element["font"] < 18:
                add("body_font", number, element["selector"], element["font"], 18)
        for bullet in page.get("bullets", []):
            overlap = source_index.overlap(bullet["text"])
            if overlap > .7:
                add("originality", number, bullet["selector"], overlap, .7)
        for card in page.get("cards", []):
            text = card["text"]
            for prior_number, prior in cards:
                overlap = similarity(text, prior["text"])
                if overlap > .8:
                    add("card_uniqueness", number, card["selector"], overlap, .8, True,
                        other_slide=prior_number, other_selector=prior["selector"])
            cards.append((number, card))
            relevance = tfidf_relevance(text, page.get("takeaway") or page.get("title", ""))
            if relevance < .35:
                add("card_relevance", number, card["selector"], relevance, .35)
    extracted = set(extracted)
    utilization = len(used & extracted) / len(extracted) if extracted else None
    if utilization is not None and utilization < .4:
        add("image_utilization", None, "deck images", utilization, .4,
            used=sorted(used & extracted), unused=sorted(extracted - used))
    counts = Counter(issue["kind"] for issue in issues)
    body_pages = max(1, sum(page.get("template") != "tpl-t19" for page in pages))
    penalties = {
        "variety": .15 * counts["variety"],
        "card_uniqueness": counts["card_uniqueness"] / max(1, len(cards)),
        "card_relevance": counts["card_relevance"] / max(1, len(cards)),
        "vertical_balance": counts["vertical_balance"] / body_pages,
        "body_font": counts["body_font"] / max(1, sum(len(page.get("body", [])) for page in pages)),
        "originality": counts["originality"] / max(1, sum(len(page.get("bullets", [])) for page in pages)),
        "image_utilization": max(0, 1 - utilization / .4) if utilization is not None else 0,
        "text_cleanliness": len({i["slide"] for i in issues if i["kind"] == "text_cleanliness"}) / body_pages,
    }
    scores = {key: round(max(0, 1 - penalties[key]), 4) for key in MEASURES}
    # Text contamination and duplicate evidence invalidate a page's usable content.
    content_blocked = {i["slide"] for i in issues if i["kind"] in ("text_cleanliness", "card_uniqueness")}
    weighted = sum(scores[name] * WEIGHTS[name] for name in MEASURES)
    overall = weighted * (1 - .65 * len(content_blocked) / max(1, len(pages)))
    return {"overall": round(overall, 4), "dimensions": scores, "issues": issues,
            "blockers": sum(i["severity"] == "blocker" for i in issues),
            "measurements": {"image_utilization": utilization, "pages": len(pages)},
            "scope": "chromium_rendered_deck_v1"}


def measure_deck(root):
    root = Path(root).resolve()
    files = sorted((root / "slides").glob("slide_*.html"))
    if not files:
        raise ValueError("No rendered slide HTML")
    pages = []
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        for path in files:
            page.goto(path.as_uri(), wait_until="load")
            page.evaluate("document.fonts.ready")
            row = page.evaluate(SNAPSHOT)
            row["slide"] = int(path.stem.removeprefix("slide_"))
            pages.append(row)
        browser.close()
    source = (root / "narrative/paper_full.md").read_text(encoding="utf-8")
    extracted = [path.name for path in (root / "figures").glob("*.png")]
    return score_pages(pages, source, extracted)
