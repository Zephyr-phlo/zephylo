"""Public Zephylo command line."""

import argparse
import json
import sys
import subprocess
from playwright.sync_api import Error as PlaywrightError
from pathlib import Path
from zephylo.contracts.narrative import Mode
from zephylo.narrative.parser import load_narrative
from zephylo.narrative.rst_pruner import prune
from zephylo.design.program_planner import plan_design, density_for_mode
from zephylo.rsi.trace_store import TraceStore
from zephylo.rsi.pareto_evolver import summarize
from zephylo.spatial.engine import SpatialEngine


def main(argv: "list[str] | None" = None) -> int:
    """Dispatch the command-line interface and return an exit status."""
    parser = argparse.ArgumentParser(
        prog="zephylo", description="Typed scientific publishing across four modalities"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    studio = commands.add_parser("serve", help="Open the local Studio")
    studio.add_argument("--host", default="127.0.0.1")
    studio.add_argument("--port", type=int, default=8792)
    spatial = commands.add_parser(
        "spatial", help="Inspect live Chromium geometry; exit 1 for blockers"
    )
    spatial.add_argument("--mode", choices=["slide", "poster", "web"], required=True)
    spatial.add_argument("path", type=Path)
    for name in ("plan", "build"):
        sub = commands.add_parser(name)
        sub.add_argument("source", type=Path, help="UnifiedNarrativeIR JSON")
        sub.add_argument(
            "--mode", choices=[publishing_mode.value for publishing_mode in Mode], required=True
        )
        sub.add_argument("--budget", type=int)
        sub.add_argument("--traces", type=Path, help="Read cross-paper pruning and design priors")
        sub.add_argument("--output", "-o", type=Path, required=True)
    rsi = commands.add_parser("rsi-summary")
    rsi.add_argument("directory", type=Path)
    run = commands.add_parser("run", help="Execute the complete PDF pipeline")
    run.add_argument("pdf", type=Path)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--pipeline", choices=["v3", "legacy"], default="v3")
    run.add_argument("--mode", choices=["all", "slide", "poster", "web", "video"], default="all")
    run.add_argument("--target-slides", type=int, default=11)
    run.add_argument("--audience", default="expert conference audience")
    run.add_argument("--minutes", type=int, default=15)
    run.add_argument("--confirm-outline", action="store_true")
    run.add_argument("--no-inspect", action="store_true")
    run.add_argument(
        "--palette", choices=["auto", "bio-teal", "crimson", "indigo", "slate"], default="auto"
    )
    from zephylo.library.arcdeck_themes import GENES
    for key, choices in GENES.items():
        flag = "--" + key.replace("_", "-")
        flags = {
            "arcdeck_design": ("--arcdeck-decoration",),
            "arcdeck_pptx_template": ("--pptx-template", "--arcdeck-master"),
        }
        run.add_argument(flag, *flags.get(key, ()), type=type(choices[0]), choices=choices)
    run.add_argument("--offline", action="store_true")
    run.add_argument("--rsi-store", type=Path)
    benchmark = commands.add_parser("eval", help="Run fresh fixed-split PDF benchmarks")
    benchmark.add_argument("--split", choices=["train", "val", "all"], required=True)
    benchmark.add_argument("--out", type=Path, required=True)
    benchmark.add_argument("--limit", type=int)
    benchmark.add_argument("--papers")
    benchmark.add_argument("--jobs", "--workers", type=int, default=1)
    benchmark.add_argument("--offline", action="store_true")

    arc = commands.add_parser("arcbench", help="Evaluate against frozen official ArcBench data")
    arc.add_argument("--split", choices=["dev", "test"], required=True)
    arc.add_argument("--systems", default="zephylo,author,arcdeck")
    arc.add_argument("--out", type=Path, required=True)
    arc.add_argument("--limit", type=int)
    arc.add_argument("--ids", help="Comma-separated paper IDs within the frozen split")
    arc.add_argument("--jobs", type=int, default=1)
    arc.add_argument("--repeats", type=int, default=3)
    arc.add_argument("--stability", action="store_true")
    arc.add_argument("--generator", metavar="PROVIDER:MODEL")
    arc.add_argument("--quiz-writer", metavar="PROVIDER:MODEL")
    arc.add_argument("--judge", metavar="PROVIDER:MODEL")
    arc.add_argument("--arcdeck-repo", type=Path)
    arc.add_argument("--arcdeck-python", type=Path)

    evolve = commands.add_parser("rsi-evolve")
    evolve.add_argument("--store", type=Path, default=Path("data/rsi"))
    pre = commands.add_parser(
        "pre-evolve",
        help="Run offline Train/Val batch RSI pre-evolution with VLM aesthetic judging",
    )
    pre.add_argument("--modality", choices=["slide", "poster", "web"], required=True)
    pre.add_argument("--train-dir", type=Path, default=Path("benchmarks/papers/train"))
    pre.add_argument("--val-dir", type=Path, default=Path("benchmarks/papers/val"))
    pre.add_argument("--references-dir", type=Path)
    pre.add_argument("--out", type=Path)
    pre.add_argument("--generations", type=int, default=2)
    pre.add_argument("--train-batch", type=int, default=2)
    pre.add_argument("--offline", action="store_true")
    pre.add_argument("--no-commit", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "pre-evolve":
            from zephylo.rsi.pre_evolver import pre_evolve_modality

            refs_dir = args.references_dir or Path("benchmarks/references") / args.modality
            out_dir = args.out or Path("benchmarks/runs") / f"{args.modality}_pre_evolve"
            report = pre_evolve_modality(
                args.modality,
                train_dir=args.train_dir,
                val_dir=args.val_dir,
                references_dir=refs_dir,
                out_dir=out_dir,
                generations=args.generations,
                train_sample_size=args.train_batch,
                offline=args.offline,
                commit_to_space=not args.no_commit,
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if args.command == "rsi-evolve":
            from zephylo.rsi.gepa_evolver import ZephyloRSI

            print(ZephyloRSI(args.store).evolve_once().model_dump_json(indent=2))
            return 0
        if args.command == "arcbench":
            from zephylo.evaluation.arcbench import SYSTEMS, run as run_arcbench

            project = Path(__file__).resolve().parents[2]
            systems = list(dict.fromkeys(item.strip() for item in args.systems.split(",")))
            if not set(systems) <= set(SYSTEMS) or args.repeats < 3 or args.repeats % 2 == 0:
                raise ValueError("Use valid systems and an odd repeat count of at least 3")
            config = {"systems": systems, "repeats": args.repeats, "stability": args.stability,
                      "arcdeck_repo": str((args.arcdeck_repo or project.parent / "refs_2026/ArcDeck").resolve()),
                      "arcdeck_python": str(args.arcdeck_python.resolve()) if args.arcdeck_python else None}
            import os
            from zephylo.pipeline.llm_client import LLMClient

            brain = LLMClient()
            for key, value, role in (("generator", args.generator, "general"),
                                     ("writer", args.quiz_writer, "arcbench_quiz_writer"),
                                     ("judge", args.judge, "arcbench_checklist")):
                if value:
                    provider, _, model = value.partition(":")
                else:
                    provider = brain.provider_for_role(role)
                    default_model = brain.antigravity_model if provider == "antigravity" else brain.model_for_role(role)
                    env_key = {"writer": "ZEPHYLO_ARCBENCH_QUIZ_MODEL", "judge": "ZEPHYLO_ARCBENCH_JUDGE_MODEL"}.get(key)
                    model = os.getenv(env_key, default_model) if env_key else default_model
                if not model or provider not in ("codex", "openai", "antigravity"):
                    raise ValueError(f"{key} requires an available provider and configured model")
                config[key] = (provider, model)
            report = run_arcbench(project / "benchmarks/arcbench", args.out, args.split, config, args.jobs, args.limit, args.ids)
            return int(any(len(row["systems"]) != len(systems) or row["issues"]
                           or any(item["status"] != "complete" or item.get("stable") is False
                                  for item in row["systems"].values())
                           or any("error" in item for item in row["pairwise"].values())
                           for row in report["papers"]))
        if args.command == "eval":
            from zephylo.evaluation.benchmark import evaluate

            root = Path(__file__).resolve().parents[2] / "benchmarks/papers"
            report = evaluate(root, args.out, args.split, args.papers, args.limit, args.jobs, args.offline)
            return int(any(row["failed"] for row in report["papers"]))
        if args.command == "run":
            modalities = (
                ("slide", "poster", "web", "video") if args.mode == "all" else (args.mode,)
            )
            if args.pipeline == "v3":
                from zephylo.pipeline.v3.runner import run_v3_pipeline

                result = run_v3_pipeline(
                    args.pdf,
                    args.out,
                    modalities=modalities,
                    target_slides=args.target_slides,
                    audience=args.audience,
                    minutes=args.minutes,
                    confirm_outline=args.confirm_outline,
                    inspect=not args.no_inspect,
                    deterministic_tts=args.offline,
                )
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0 if result["status"] in ("complete", "awaiting_confirmation") else 1

            from zephylo.pipeline.runner import run_paper_pipeline

            result = run_paper_pipeline(
                args.pdf,
                args.out,
                modalities=modalities,
                palette=args.palette,
                offline=args.offline,
                rsi_store_dir=args.rsi_store,
                arcdeck_choices={key: getattr(args, key) for key in GENES
                                 if getattr(args, key) is not None},
            )
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "complete" else 1
        if args.command == "serve":
            from zephylo.web.server import serve

            serve(args.host, args.port)
            return 0
        if args.command == "spatial":
            report = SpatialEngine().check(args.path, args.mode)
            print(json.dumps(report.as_dict(), indent=2))
            return 1 if report.blockers else 0
        if args.command == "rsi-summary":
            if not args.directory.is_dir():
                raise ValueError("trace directory does not exist")
            print(json.dumps(summarize(TraceStore(args.directory).read_all()), indent=2))
            return 0
        feedback = summarize(TraceStore(args.traces).read_all()) if args.traces else {}
        capacity = density_for_mode(Mode(args.mode), feedback.get("design_priors")).max_words
        budget = min(args.budget, capacity) if args.budget is not None else capacity
        plan = prune(
            load_narrative(args.source), Mode(args.mode), budget, feedback.get("pruning_priors")
        )
        program = plan_design(plan, failure_priors=feedback.get("design_priors"))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.command == "plan":
            args.output.write_text(
                json.dumps(
                    {
                        "narrative": plan.model_dump(mode="json"),
                        "design": program.model_dump(mode="json"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        elif plan.mode == Mode.VIDEO:
            from zephylo.renderers.video_synth import synthesize

            synthesize(plan, args.output)
        else:
            from zephylo.renderers import slide_html, poster_html, web_html

            renderer = {Mode.SLIDE: slide_html, Mode.POSTER: poster_html, Mode.WEB: web_html}[
                plan.mode
            ]
            args.output.write_text(renderer.render(plan, program), encoding="utf-8")
            report = SpatialEngine().check(args.output, plan.mode)
            print(json.dumps(report.as_dict(), indent=2))
            if report.blockers:
                return 1
        print(str(args.output.resolve()))
        return 0
    except (
        ValueError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        PlaywrightError,
    ) as error:
        print(f"zephylo: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
