"""Section-level RST discourse parser (ArcDeck A4) with offline and LLM modes.

Parses each extracted academic section into a structured Nucleus/Satellite tree
preserving section boundaries, quantitative claims, and failure boundaries.
"""

import json
import re

from zephylo.narrative.commitment_builder import source_sentences
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from zephylo.pipeline.llm_client import LLMClient


def _deterministic_section_tree(section: "dict[str, Any]") -> "dict[str, Any]":
    """Build a clean deterministic Nucleus/Satellite RST tree for one section."""
    text = " ".join(str(section.get("text", "")).split())
    paragraphs = section.get("paragraphs") or [text]
    sentences = [
        sentence for paragraph in paragraphs for sentence in source_sentences(paragraph)
        if sentence.endswith((".", "!", "?"))
        and sentence[0].isalpha()
        and not any(ord(char) < 32 for char in sentence)
        and not re.search(r"^(?:Table|Fig(?:ure)?\.?)\s+\d+\s*[:.]|^(?:Ours|Input)\s+(?:Input|Single view)",
                          sentence, re.I)
    ]
    kind = section.get("kind")
    kind_signal = {
        "abstract": r"We (present|propose|introduce|develop)",
        "experiments": r"compar|outperform|improv|benchmark|results|speedup",
        "ablation": r"ablation|variants|alternating|compared",
        "limitations": r"limitation|fail|future|cannot|does not|limited",
        "method": r"we (use|introduce|apply|define)|input|algorithm",
    }.get(kind)
    if len(sentences) < 2:
        sentences.extend(sentence for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
                         if 3 <= len(sentence.split()) <= 12
                         and sentence.endswith((".", "!", "?")) and sentence not in sentences)
    sentences.sort(key=lambda sentence: (
        len(sentence) > 220,
        bool(re.match(r"^(?:For instance|For example|Furthermore|However|This)\b", sentence)),
        not bool(kind_signal and re.search(kind_signal, sentence, re.I)),
    ))
    nucleus = sentences[0] if sentences else text[:220]
    satellites: list[dict[str, Any]] = []
    for idx, sent in enumerate(sentences[1:6], start=1):
        lower = sent.casefold()
        if re.search(r"limit|fail|future|however|constrain|trade.?off", lower):
            relation = "limitation"
        elif re.search(r"\d+(?:\.\d+)?\s*(?:%|×|x|ms|gb)|outperform|improv|baseline|speedup", lower):
            relation = "evidence"
        elif re.search(r"unlike|contrast|whereas|compared|prior", lower):
            relation = "contrast"
        else:
            relation = "elaboration"
        satellites.append(
            {
                "id": f"{section['id']}_sat_{idx}",
                "role": "satellite",
                "relation": relation,
                "text": sent,
                "source_ids": list(section.get("source_ids", []))[:2],
            }
        )
    return {
        "section_id": section["id"],
        "section_title": section["title"],
        "section_kind": section.get("kind", "other"),
        "source_ids": list(section.get("source_ids", [])),
        "nucleus": nucleus,
        "satellites": satellites,
    }


def parse_sections_rst(
    sections: "list[dict[str, Any]]",
    *,
    client: "LLMClient | None" = None,
    out_path: "Path | None" = None,
) -> "list[dict[str, Any]]":
    """Parse major academic sections into per-section RST discourse trees."""
    from zephylo.narrative.rst_hierarchy import MULTINUC, RST, deterministic_tree, paragraphs_for, validate_tree

    result = []
    for section in sections:
        tree = _deterministic_section_tree(section)
        paragraphs, locators = paragraphs_for(section)
        root, groups = deterministic_tree(paragraphs)
        tree.update(paragraphs=paragraphs, paragraph_sources=locators, root=root, groups=groups, parse_status="deterministic")
        result.append(tree)
    if client is not None and not client.offline:
        # Trees are batched by EDU count, never by clipped section text.
        batches = []
        for tree in result:
            if len(tree["paragraphs"]) < 2:
                continue
            if not batches or sum(len(t["paragraphs"]) for t in batches[-1]) + len(tree["paragraphs"]) > 65:
                batches.append([])
            batches[-1].append(tree)
        for batch in batches:
            raw = client.complete_json(
                "A4 RST discourse parser. Parse each section into a rooted binary tree with every EDU "
                "exactly once, nearby composition first. Return JSON keyed by section_id. Each value has "
                "root and nodes, an array ordered children first. Node i is implicitly g{i+1}. Each row "
                "is [relation,child1,child2]. In asymmetric relations child1 is nucleus and child2 satellite. "
                f"Asymmetric: {sorted(RST)}. Multinuclear: {sorted(MULTINUC)}. Preserve EDU ids exactly.\n"
                + json.dumps([{"section_id": t["section_id"], "title": t["section_title"],
                               "paragraphs": t["paragraphs"]} for t in batch], ensure_ascii=False),
                dict, role="narrative", timeout=150,
            )
            for tree in batch:
                row = raw.get(tree["section_id"], {}) if isinstance(raw, dict) else {}
                nodes = row.get("nodes", []) if isinstance(row, dict) else []
                groups = {}
                for index, item in enumerate(nodes if isinstance(nodes, list) else []):
                    if not isinstance(item, list) or len(item) != 3 or not all(isinstance(v, str) for v in item):
                        break
                    relation, left, right = item
                    groups[f"g{index + 1}"] = (
                        {"type": "rst", "relation": relation, "nucleus": left, "satellite": right}
                        if relation in RST else
                        {"type": "multinuc", "relation": relation, "left": left, "right": right}
                    )
                root = row.get("root") if isinstance(row, dict) else None
                if validate_tree(root, groups, tree["paragraphs"]):
                    tree.update(root=root, groups=groups, parse_status="online")
                else:
                    tree["parse_status"] = (
                        "invalid_tree_fallback" if client.last_status == "online" else client.last_status
                    )

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result
