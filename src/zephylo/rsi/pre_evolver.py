"""Offline batch RSI pre-evolution with Train/Val splits and VLM aesthetic judging.

Trains baseline modality policies across a curated multi-paper corpus before users
ever upload a PDF, promoting candidates only when they improve on held-out validation
papers across 5 measured objectives:
- scientific_rigor
- quiz_retention
- spatial_clean_rate
- aesthetic_score (Reference-Guided VLM comparison)
- efficiency_score
"""

from typing import Any
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

from zephylo.contracts.narrative import Mode
from zephylo.contracts.telemetry import EpisodeTrace
from zephylo.pipeline.brains import evaluate_aesthetic_visual, reflect_space_evolution
from zephylo.pipeline.llm_client import LLMClient
from zephylo.pipeline.runner import run_paper_pipeline
from zephylo.rsi.gepa_evolver import save
from zephylo.spaces.manager import SpaceManager

FIVE_OBJECTIVES = (
    "scientific_rigor",
    "quiz_retention",
    "spatial_clean_rate",
    "aesthetic_score",
    "efficiency_score",
)


def capture_modality_screenshot(
    html_path: "Path", out_png: "Path", modality: "str"
) -> "Path | None":
    """Render an HTML deliverable in Chromium and save a PNG for VLM inspection."""
    if not html_path.is_file():
        return None
    out_png.parent.mkdir(parents=True, exist_ok=True)
    viewport = (
        {"width": 2000, "height": 1415}
        if modality == "poster"
        else {"width": 1440, "height": 900}
        if modality == "web"
        else {"width": 1280, "height": 720}
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport=viewport)
        page.goto(html_path.as_uri(), wait_until="networkidle")
        page.screenshot(path=str(out_png), full_page=(modality == "web"))
        browser.close()
    return out_png


def composite_score(scores: "dict[str, float]") -> "float":
    """Return unweighted mean across all 5 measured RSI objectives."""
    values = [float(scores.get(key, 0.0)) for key in FIVE_OBJECTIVES]
    return round(sum(values) / len(values), 4)


def should_promote(
    candidate: "dict[str, float]", champion: "dict[str, float]"
) -> "bool":
    """Promote only when candidate improves composite score without major regression."""
    no_major_drop = all(
        candidate.get(key, 0.0) >= champion.get(key, 0.0) - 0.03
        for key in FIVE_OBJECTIVES
    )
    no_spatial_drop = candidate.get("spatial_clean_rate", 0.0) >= champion.get(
        "spatial_clean_rate", 0.0
    )
    strictly_better = composite_score(candidate) > composite_score(champion) + 0.005
    return no_major_drop and no_spatial_drop and strictly_better


def _deck_contact_sheet(screenshots: "list[Path]", target: "Path") -> "Path":
    """Sample cover and body pages so slide evolution observes more than the cover."""
    from PIL import Image

    indices = sorted({0, min(1, len(screenshots) - 1), len(screenshots) // 2, len(screenshots) - 1})
    board = Image.new("RGB", (1280, 360 * ((len(indices) + 1) // 2)), "white")
    for position, index in enumerate(indices):
        with Image.open(screenshots[index]) as page:
            page.thumbnail((640, 360))
            board.paste(page.convert("RGB"), (640 * (position % 2), 360 * (position // 2)))
    board.save(target)
    return target


def evaluate_policy_on_papers(
    *,
    modality: "str",
    policy: "dict[str, Any]",
    papers: "list[Path]",
    references: "list[Path]",
    work_dir: "Path",
    client: "LLMClient",
) -> "dict[str, Any]":
    """Run pipeline + Playwright + VLM aesthetic judge on a batch of papers."""
    per_paper: list[dict[str, Any]] = []
    traces: list[EpisodeTrace] = []
    aesthetic_critiques: list[str] = []
    totals = {key: 0.0 for key in FIVE_OBJECTIVES}

    for pdf_path in papers:
        run_dir = work_dir / pdf_path.stem
        result = run_paper_pipeline(
            pdf_path,
            run_dir,
            modalities=(modality,),
            palette="auto",
            offline=client.offline,
            rsi_store_dir=work_dir / "_rsi_tmp",
            space_context={modality: policy},
        )
        episode = result["episodes"][0] if result.get("episodes") else {}
        output_file = Path(result["outputs"][modality])
        screenshots = sorted((run_dir / "slides/png").glob("slide_*.png"))
        if modality == "slide" and screenshots:
            preview_png = _deck_contact_sheet(screenshots, run_dir / "slide_preview.png")
        elif modality == "poster" and (run_dir / "poster/poster_4k.png").is_file():
            preview_png: Path | None = run_dir / "poster/poster_4k.png"
        elif output_file.suffix == ".html":
            preview_png = capture_modality_screenshot(
                output_file, run_dir / f"{modality}_preview.png", modality
            )
        else:
            preview_png = None

        aesthetic = evaluate_aesthetic_visual(preview_png, references, modality, client)
        scores = {
            "scientific_rigor": float(episode.get("scores", {}).get("scientific_rigor", 0.0)),
            "quiz_retention": float(episode.get("scores", {}).get("quiz_retention", 0.0)),
            "spatial_clean_rate": float(episode.get("scores", {}).get("spatial_clean_rate", 0.0)),
            "aesthetic_score": float(aesthetic["aesthetic_score"]),
            "efficiency_score": float(episode.get("scores", {}).get("efficiency_score", 0.0)),
        }
        for key in FIVE_OBJECTIVES:
            totals[key] += scores[key]

        stage_gradients = dict(episode.get("stage_gradients", {}))
        if aesthetic["critiques"]:
            stage_gradients["aesthetic"] = aesthetic["critiques"]
            aesthetic_critiques.extend(aesthetic["critiques"])

        trace = EpisodeTrace(
            episode_id=episode.get("episode_id", pdf_path.stem),
            paper_id=pdf_path.stem,
            mode=Mode(modality),
            spatial_blockers=int(episode.get("spatial_blockers", 0)),
            quiz_score=scores["quiz_retention"],
            fidelity=scores["scientific_rigor"],
            cost=float(episode.get("cost", 0.0)),
            evidence=[str(output_file)],
            scores={k: scores[k] for k in scores if k != "aesthetic_score"},
            stage_gradients=stage_gradients,
            policy_id=policy.get("policy_id", f"{modality}-baseline"),
        )
        traces.append(trace)
        per_paper.append(
            {
                "paper": pdf_path.name,
                "status": result["status"],
                "blockers": trace.spatial_blockers,
                "scores": scores,
                "composite": composite_score(scores),
                "aesthetic_subscores": aesthetic["subscores"],
                "aesthetic_critiques": aesthetic["critiques"],
                "preview_png": str(preview_png) if preview_png else None,
            }
        )

    count = max(1, len(per_paper))
    mean_scores = {key: round(totals[key] / count, 4) for key in FIVE_OBJECTIVES}
    return {
        "mean_scores": mean_scores,
        "composite": composite_score(mean_scores),
        "papers": per_paper,
        "traces": traces,
        "aesthetic_critiques": aesthetic_critiques,
    }


def pre_evolve_modality(
    modality: "str",
    *,
    train_dir: "Path",
    val_dir: "Path",
    references_dir: "Path | None" = None,
    out_dir: "Path",
    generations: "int" = 2,
    train_sample_size: "int" = 2,
    offline: "bool" = False,
    commit_to_space: "bool" = True,
    root: "Path | None" = None,
) -> "dict[str, Any]":
    """Run offline Train/Val batch RSI pre-evolution for one modality space."""
    manager = SpaceManager(root=root)
    config = manager.config(modality)
    train_pdfs = sorted(Path(train_dir).glob("*.pdf"))
    val_pdfs = sorted(Path(val_dir).glob("*.pdf"))
    if not train_pdfs or not val_pdfs:
        raise ValueError("Both train_dir and val_dir must contain at least one PDF")

    refs = (
        sorted(Path(references_dir).glob("*.png"))
        if references_dir and Path(references_dir).is_dir()
        else []
    )
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    client = LLMClient(offline=offline, root=root)

    champion_policy = manager.runtime_policy(modality)
    champion_policy["rules"] = list(champion_policy.get("rules", config.rules))
    baseline_val = evaluate_policy_on_papers(
        modality=modality,
        policy=champion_policy,
        papers=val_pdfs,
        references=refs,
        work_dir=out / "gen0_val",
        client=client,
    )
    champion_val_scores = baseline_val["mean_scores"]
    curve: list[dict[str, Any]] = [
        {
            "generation": 0,
            "policy_id": champion_policy["policy_id"],
            "promoted": True,
            "val_scores": champion_val_scores,
            "val_composite": baseline_val["composite"],
            "val_papers": baseline_val["papers"],
        }
    ]

    promoted_any = False
    for gen in range(1, max(1, generations) + 1):
        start = ((gen - 1) * train_sample_size) % len(train_pdfs)
        batch = [
            train_pdfs[(start + i) % len(train_pdfs)]
            for i in range(min(train_sample_size, len(train_pdfs)))
        ]
        train_eval = evaluate_policy_on_papers(
            modality=modality,
            policy=champion_policy,
            papers=batch,
            references=refs,
            work_dir=out / f"gen{gen}_train",
            client=client,
        )
        synthetic_feedback = [
            {"rating": "negative", "note": critique}
            for critique in train_eval["aesthetic_critiques"][:6]
        ]
        reflected = reflect_space_evolution(
            modality=modality,
            config_rules=tuple(champion_policy["rules"]),
            traces=train_eval["traces"],
            spatial_evidence=[
                {"title": p["paper"], "metrics": {"blockers": p["blockers"]}}
                for p in train_eval["papers"]
            ],
            preferences=champion_policy["preferences"],
            feedback=synthetic_feedback,
            client=client,
        )
        candidate = dict(champion_policy)
        candidate["layer1_pruning_rules"] = dict(champion_policy["layer1_pruning_rules"])
        candidate["layer2_design_priors"] = dict(
            champion_policy.get("layer2_design_priors", {})
        ) | {"v2_genes": reflected["v2_genes"]}
        candidate["v2_genes"] = reflected["v2_genes"]
        candidate["policy_id"] = f"{modality}-pretrain-gen{gen}"
        candidate["rules"] = reflected["rules"]
        candidate["prompt_patch"] = reflected["prompt_patch"]
        candidate["reflection"] = reflected["reflection"]
        candidate["brain_provider"] = reflected["brain_provider"]
        candidate["brain_status"] = reflected["brain_status"]
        base_cap = int(
            config.layer1["word_cap"] * float(reflected["word_cap_factor"])
        )
        candidate["layer1_pruning_rules"]["base_word_cap"] = base_cap
        candidate["layer1_pruning_rules"]["word_cap"] = base_cap

        val_eval = evaluate_policy_on_papers(
            modality=modality,
            policy=candidate,
            papers=val_pdfs,
            references=refs,
            work_dir=out / f"gen{gen}_val",
            client=client,
        )
        promoted = should_promote(val_eval["mean_scores"], champion_val_scores)
        if promoted:
            champion_policy = candidate
            champion_val_scores = val_eval["mean_scores"]
            promoted_any = True

        curve.append(
            {
                "generation": gen,
                "policy_id": candidate["policy_id"],
                "promoted": promoted,
                "reflection": reflected["reflection"],
                "rules": reflected["rules"],
                "prompt_patch": reflected["prompt_patch"],
                "brain_provider": reflected["brain_provider"],
                "train_scores": train_eval["mean_scores"],
                "train_composite": train_eval["composite"],
                "val_scores": val_eval["mean_scores"],
                "val_composite": val_eval["composite"],
                "val_papers": val_eval["papers"],
            }
        )

    if commit_to_space and promoted_any:
        archive = manager.read(modality, "rsi_archive")
        history = manager.read(modality, "rsi_history")
        promoted_record = champion_policy | {
            "generation": len(history) + 1,
            "evaluation_status": "measured",
            "evaluation_dataset": [p.stem for p in val_pdfs],
            "scores": champion_val_scores,
            "score_provenance": "Held-out validation batch pre-evolution",
        }
        round_entry = {
            "generation": len(history) + 1,
            "modality": modality,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "traces_analyzed": len(train_pdfs) + len(val_pdfs),
            "reflection": champion_policy.get(
                "reflection", "离线跨学科论文预进化已通过验证集晋升。"
            ),
            "prompt_patch": champion_policy.get("prompt_patch", ""),
            "brain_provider": champion_policy.get("brain_provider", client.provider),
            "brain_status": champion_policy.get("brain_status", "online"),
            "val_scores": champion_val_scores,
            "policy_id": champion_policy["policy_id"],
        }
        save(manager.directory(modality) / "rsi_archive.json", archive + [promoted_record])
        save(manager.directory(modality) / "rsi_history.json", history + [round_entry])

    report = {
        "modality": modality,
        "provider": client.provider,
        "train_papers": [p.name for p in train_pdfs],
        "val_papers": [p.name for p in val_pdfs],
        "references": [p.name for p in refs],
        "promoted_any": promoted_any,
        "champion_policy_id": champion_policy["policy_id"],
        "champion_val_scores": champion_val_scores,
        "champion_val_composite": composite_score(champion_val_scores),
        "curve": curve,
    }
    save(out / "pre_evolve_report.json", report)
    return report
