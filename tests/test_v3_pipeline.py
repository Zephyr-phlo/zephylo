"""Unit tests for Zephylo v3 contracts, Stage 1 extraction invariants, and Stage 3 rendering."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from zephylo.contracts.outline_v3 import HeroKPI, OutlineSlide, OutlineV3


def _sample_slides(last_role: str = "conclusion", dup_exhibit: bool = False) -> list[OutlineSlide]:
    return [
        OutlineSlide(
            slide_number=1, role="intro", title="Why replace recurrence?",
            core_takeaway="Transformer achieves 28.4 BLEU with parallel self-attention.",
            bullets=["Eliminates sequential bottleneck", "28.4 BLEU on WMT14 En-De"],
            exhibits=["figure_1"],
            screen=["WMT14 En-De: 28.4 BLEU (+2.0)", "Parallel training: 3.5 days on 8 P100s"],
            speech="Recurrent neural networks process input tokens strictly sequentially, which blocks parallelization across sequence positions and slows training on long sentences. The Transformer removes recurrence and convolutions completely, relying solely on self-attention to connect distant positions in constant path length. On WMT14 English-to-German translation, Transformer big reaches 28.4 BLEU in only 3.5 days on eight P100 GPUs. Next, let us examine how scaled dot-product attention works under the hood.",
        ),
        OutlineSlide(
            slide_number=2, role="method", title="How does multi-head attention work?",
            core_takeaway="Parallel attention heads project Q, K, V into 8 subspaces.",
            bullets=["Attention(Q,K,V) = softmax(QK^T / sqrt(d_k)) V"],
            exhibits=["figure_1"] if dup_exhibit else ["figure_2"],
            screen=["8 parallel heads, d_k = 64", "O(1) max path length vs O(n) RNN"],
            speech="Instead of computing a single attention function over the full hidden dimension, multi-head attention linearly projects queries, keys, and values into eight 64-dimensional subspaces in parallel. Dividing dot products by the square root of key dimension prevents softmax gradients from saturating, while allowing different heads to attend to both syntactic and semantic dependencies simultaneously without increasing total compute cost. Now let us review the core scope boundaries and take-home conclusions.",
        ),
        OutlineSlide(
            slide_number=3, role=last_role, title="Limitations & Take-Home Messages",
            core_takeaway="Self-attention trades quadratic sequence memory for parallelism.",
            bullets=["O(n^2) memory for long sequences", "28.4 BLEU En-De / 41.8 BLEU En-Fr"],
            exhibits=["table_1"],
            screen=["Quadratic O(n^2) sequence cost", "Autoregressive decoding remains sequential"],
            speech="To wrap up, the Transformer delivers strong machine translation and constituency parsing performance at a fraction of prior training compute, yet dense self-attention scales quadratically with sequence length and autoregressive decoding remains sequential at inference time. Keep three key takeaways in mind: pure attention replaces recurrence cleanly, multi-head projections capture diverse long-range dependencies, and training wall-clock time drops dramatically across benchmarks.",
        ),
    ]


def test_outline_v3_valid_passes_all_guards() -> None:
    o = OutlineV3(
        paper_id="test_paper",
        title="Attention Is All You Need",
        hero_kpis=[HeroKPI(value="28.4 BLEU", label="WMT14 En-De", context="Transformer big")],
        slides=_sample_slides(),
        valid_exhibits=["figure_1", "figure_2", "table_1"],
    )
    assert o.check_screen_speech() == []


def test_outline_v3_rejects_missing_conclusion() -> None:
    with pytest.raises(ValidationError, match="conclusion"):
        OutlineV3(
            paper_id="test_paper",
            title="Test",
            slides=_sample_slides(last_role="limitations"),
            valid_exhibits=["figure_1", "figure_2", "table_1"],
        )


def test_outline_v3_rejects_duplicate_exhibit() -> None:
    with pytest.raises(ValidationError, match="duplicated"):
        OutlineV3(
            paper_id="test_paper",
            title="Test",
            slides=_sample_slides(dup_exhibit=True),
            valid_exhibits=["figure_1", "figure_2", "table_1"],
        )


def test_outline_v3_rejects_appendix_or_unknown_exhibit() -> None:
    with pytest.raises(ValidationError, match="unknown/appendix"):
        OutlineV3(
            paper_id="test_paper",
            title="Test",
            slides=_sample_slides(),
            valid_exhibits=["figure_1", "figure_2"],  # table_1 excluded
        )


def test_hero_kpi_requires_digit() -> None:
    with pytest.raises(ValidationError, match="number"):
        HeroKPI(value="Best SOTA", label="WMT14")
