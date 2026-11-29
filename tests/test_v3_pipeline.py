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


def test_three_layer_table_slice_preserves_exact_digits() -> None:
    from zephylo.contracts.logic_v4 import TableSliceSpec, slice_parsed_table

    headers = ["Method", "FID↓", "IS↑", "Precision↑", "Recall↑", "Nparams"]
    rows = [
        ["BigGan-deep", "6.95", "203.6±2.6", "0.87", "0.28", "340M"],
        ["ADM", "10.94", "100.98", "0.69", "0.63", "554M"],
        ["ADM-G", "4.59", "186.7", "0.82", "0.52", "608M"],
        ["LDM-4 (ours)", "10.56", "103.49±1.24", "0.71", "0.62", "400M"],
        ["LDM-4-G (ours)", "3.60", "247.67±5.59", "0.87", "0.48", "400M"],
    ]
    spec = TableSliceSpec(
        table_id="table_3",
        row_selectors=["ADM-G", "LDM-4-G"],
        col_selectors=["FID↓", "Recall↑", "Nparams"],
        condition_note="ImageNet 256x256, 250 DDIM steps",
    )
    sh, sr = slice_parsed_table(headers, rows, spec)
    assert sh == ["Method", "FID↓", "Recall↑", "Nparams"]
    assert sr == [
        ["ADM-G", "4.59", "0.52", "608M"],
        ["LDM-4-G (ours)", "3.60", "0.48", "400M"],
    ]


def test_three_layer_contracts_and_projection() -> None:
    from zephylo.contracts.logic_v4 import (
        ContentPlanBundle,
        LogicClaim,
        LogicEdge,
        LogicExhibit,
        PaperLogicGraph,
        PlannedSlide,
        PosterEvidenceBlock,
        PosterHeroVisual,
        PosterPlan,
        SlidePlan,
        TableSliceSpec,
        WebPlan,
        WebSectionPlan,
    )

    logic = PaperLogicGraph(
        paper_id="ldm_test",
        title="High-Resolution Image Synthesis with Latent Diffusion Models",
        one_line_breakthrough="Perceptual compression enables efficient latent-space diffusion at 3.60 FID.",
        hero_kpis=[HeroKPI(value="3.60 FID", label="ImageNet 256x256", context="vs ADM-G 4.59 FID")],
        claims=[
            LogicClaim(claim_id="C1", category="problem", statement="Pixel diffusion wastes compute on imperceptible details."),
            LogicClaim(claim_id="C2", category="mechanism", statement="Autoencoder compresses images to perceptual latent space.", supporting_exhibits=["figure_1"]),
            LogicClaim(claim_id="C3", category="benchmark", statement="LDM-4-G reaches 3.60 FID with fewer parameters.", conditions="ImageNet 256x256", supporting_exhibits=["table_3"]),
        ],
        exhibits=[
            LogicExhibit(exhibit_id="figure_1", kind="figure", page=3, caption="Architecture"),
            LogicExhibit(exhibit_id="table_3", kind="table", page=6, caption="ImageNet benchmark", row_keys=["ADM-G", "LDM-4-G"]),
        ],
        boundaries=["Guidance trades recall for fidelity"],
        edges=[LogicEdge(source="C1", target="C2", relation="motivates")],
    )
    bundle = ContentPlanBundle(
        paper_id=logic.paper_id,
        title=logic.title,
        slide_plan=SlidePlan(
            slides=[
                PlannedSlide(slide_number=1, role="intro", title="Why leave pixel space?", core_takeaway="Pixel diffusion wastes compute.", screen=["Imperceptible detail dominates compute"], speech=" ".join(["word"] * 65), claim_ids=["C1"]),
                PlannedSlide(slide_number=2, role="experiments", title="Does latent diffusion match quality?", core_takeaway="3.60 FID vs 4.59.", screen=["LDM-4-G: 3.60 FID (400M)", "ADM-G: 4.59 FID (608M)"], speech=" ".join(["word"] * 65), exhibits=["table_3"], table_slice=TableSliceSpec(table_id="table_3", row_selectors=["ADM-G", "LDM-4-G"]), claim_ids=["C3"]),
                PlannedSlide(slide_number=3, role="conclusion", title="Takeaways & Scope", core_takeaway="Latent diffusion balances fidelity and compute.", screen=["3.60 FID at lower compute", "Guidance reduces recall"], speech=" ".join(["word"] * 65), claim_ids=["C2", "C3"]),
            ]
        ),
        poster_plan=PosterPlan(
            headline_thesis=logic.one_line_breakthrough,
            hero_kpis=logic.hero_kpis,
            hero_visual=PosterHeroVisual(title="Latent Diffusion Architecture", figure_id="figure_1", mechanism_points=["Perceptual compression + U-Net denoising"]),
            evidence_blocks=[
                PosterEvidenceBlock(block_id="P1", role="motivation", title="Compute Bottleneck", points=["Pixel diffusion models high-frequency noise"]),
                PosterEvidenceBlock(block_id="P2", role="benchmark", title="ImageNet Comparison", condition_badge="ImageNet 256x256", table_slice=TableSliceSpec(table_id="table_3", row_selectors=["ADM-G", "LDM-4-G"]), points=["3.60 FID with 34% fewer params"], scope_note="Recall drops from 0.62 to 0.48 under guidance"),
                PosterEvidenceBlock(block_id="P3", role="ablation", title="Downsampling Factor", points=["f=4/8 balances fidelity and speed"]),
            ],
            takeaways=["Separate perceptual and semantic stages"],
            scope_boundaries=["Reconstruction bounds fine text"],
        ),
        web_plan=WebPlan(
            tldr=logic.one_line_breakthrough,
            hero_figure_id="figure_1",
            hero_kpis=logic.hero_kpis,
            sections=[
                WebSectionPlan(section_id="s1", nav_label="Problem", title="Why Latent Space", summary_lead="Pixel diffusion is expensive."),
                WebSectionPlan(section_id="s2", nav_label="Method", title="Two-Stage Architecture", summary_lead="Autoencoder + DM.", figure_ids=["figure_1"]),
                WebSectionPlan(section_id="s3", nav_label="Results", title="ImageNet SOTA", summary_lead="3.60 FID.", highlight_table_slice=TableSliceSpec(table_id="table_3", row_selectors=["ADM-G", "LDM-4-G"]), full_table_ids=["table_3"], source_pages=[6]),
            ],
        ),
    )
    projected = bundle.slide_plan.to_outline_v3(logic, ["figure_1", "table_3"])
    assert len(projected.slides) == 3
    assert projected.slides[-1].role == "conclusion"
    assert bundle.summary_stats()["slides"] == 3
