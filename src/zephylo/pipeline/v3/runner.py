"""Zephylo v3 orchestration: extract -> outline -> (confirm) -> render -> inspect."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

from zephylo.contracts.outline_v3 import OutlineV3

STAGES = ("extract", "outline", "screen_speech", "render", "inspect", "finished")

# Wall-clock budget for one full run; overridable for tests/small papers.
PIPELINE_TIMEOUT_S = float(os.environ.get("ZEPHYLO_PIPELINE_TIMEOUT_S", str(20 * 60)))


class PipelineTimeoutError(RuntimeError):
    """Raised inside a worker when the run is aborted after exceeding its budget."""


def _save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class V3Run:
    """File-backed state for one v3 run directory."""

    def __init__(self, out: Path, progress_cb: Callable[[dict[str, Any]], None] | None = None):
        self.out = Path(out).resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        self.cb = progress_cb
        self.log: list[dict[str, Any]] = []
        self.timeline: list[dict[str, Any]] = (_load(self.out / "v3_timeline.json")
                                               if (self.out / "v3_timeline.json").is_file() else [])
        # Cooperative abort: set once a run exceeds its wall-clock budget so a
        # lingering worker cannot keep advancing the status past "failed".
        self.aborted = False

    # -- state -------------------------------------------------------------
    def _degraded_stages(self) -> list[str]:
        """Stages that recorded an explicit ``degraded`` entry in any brain-call log."""
        stages: list[str] = []
        for fname in ("brain_calls.json",):
            path = self.out / fname
            if not path.is_file():
                continue
            data = _load(path)
            for call in data.get("calls", []) if isinstance(data, dict) else []:
                if call.get("status") == "degraded":
                    stage = str(call.get("stage") or "unknown")
                    if stage not in stages:
                        stages.append(stage)
        for entry in self.log:  # in-flight entries not yet flushed
            if entry.get("status") == "degraded":
                stage = str(entry.get("stage") or "unknown")
                if stage not in stages:
                    stages.append(stage)
        return stages

    def progress(self, stage: str, status: str = "running", **extra: Any) -> None:
        if self.aborted and status != "failed":
            raise PipelineTimeoutError(f"run aborted (budget exceeded) at stage '{stage}'")
        state = {"pipeline": "v3", "stage": stage, "status": status, **extra}
        degraded = self._degraded_stages()
        if degraded:
            state["degraded"] = True
            state["degraded_stages"] = degraded
        self.timeline.append({"stage": stage, "status": status, "t": round(time.time(), 1)})
        _save(self.out / "status.json", state)
        _save(self.out / "v3_timeline.json", self.timeline)
        if self.cb:
            self.cb(state)

    def flush_log(self) -> None:
        prev = _load(self.out / "brain_calls.json").get("calls", []) if (self.out / "brain_calls.json").is_file() else []
        _save(self.out / "brain_calls.json", {"provider": "codex", "calls": prev + self.log})
        self.log = []

    @property
    def paper(self) -> dict[str, Any]:
        return _load(self.out / "extracted_v3.json")

    @property
    def outline(self) -> OutlineV3:
        return OutlineV3.model_validate(_load(self.out / "outline.json"))

    def save_outline(self, outline: OutlineV3, note: str) -> None:
        hist = self.out / "outline_history"
        hist.mkdir(exist_ok=True)
        if (self.out / "outline.json").is_file():
            k = len(list(hist.glob("outline_*.json"))) + 1
            shutil.copy2(self.out / "outline.json", hist / f"outline_{k:02d}.json")
        _save(self.out / "outline.json", outline.model_dump())
        notes = _load(self.out / "outline_notes.json") if (self.out / "outline_notes.json").is_file() else []
        notes.append({"t": round(time.time(), 1), "note": note, "slides": len(outline.slides)})
        _save(self.out / "outline_notes.json", notes)

    # -- stages ------------------------------------------------------------
    def extract(self, pdf: Path) -> dict[str, Any]:
        from zephylo.pipeline.v3.extract import extract_paper

        self.progress("extract")
        paper = extract_paper(Path(pdf))
        _save(self.out / "extracted_v3.json", paper)
        _save(self.out / "narrative/metadata.json", {"title": paper["title"], "pipeline": "v3",
                                                    "figures": paper["figures"], "tables_count": len(paper["tables"])})
        if not (self.out / "source.pdf").is_file():
            shutil.copy2(pdf, self.out / "source.pdf")
        return paper

    @property
    def logic_graph(self):
        from zephylo.contracts.logic_v4 import PaperLogicGraph

        return PaperLogicGraph.model_validate(_load(self.out / "logic_graph.json"))

    @property
    def content_plan(self):
        from zephylo.contracts.logic_v4 import ContentPlanBundle

        return ContentPlanBundle.model_validate(_load(self.out / "content_plan.json"))

    def plan(self, *, target_slides: int = 11, audience: str = "expert conference audience", minutes: int = 15,
             directives: str = "") -> OutlineV3:
        """3-Layer Planning:
        Step 1: Build medium-agnostic `logic_graph.json` (1 LLM call, cached per paper!)
        Step 2: Run unified `ContentPlanner` (3 parallel medium branches -> `content_plan.json` + `outline.json`)
        """
        from zephylo.pipeline.v3.planner import build_logic_graph, run_content_planner

        paper = self.paper
        if (self.out / "logic_graph.json").is_file():
            logic = self.logic_graph
        else:
            self.progress("logic_graph")
            logic = build_logic_graph(paper, log=self.log)
            _save(self.out / "logic_graph.json", logic.model_dump())

        self.progress("content_plan")
        bundle = run_content_planner(
            logic,
            target_slides=target_slides,
            audience=audience,
            minutes=minutes,
            directives=directives,
            mediums=("slide", "poster", "web"),
            log=self.log,
        )
        _save(self.out / "content_plan.json", bundle.model_dump())

        valid_ids = [e.exhibit_id for e in logic.exhibits]
        outline = bundle.slide_plan.to_outline_v3(logic, valid_ids)
        _save(
            self.out / "outline_trace.json",
            {
                "mechanism": "three_layer_content_planner_v4",
                "critique": f"基于 {len(logic.claims)} 条科学主张与 {len(logic.edges)} 条跨章逻辑边，并行生成 PPT（{len(bundle.slide_plan.slides)}页）、海报（自洽四板块）与网页（{len(bundle.web_plan.sections)}章渐进披露）三套专属方案。",
                "cross_links": [
                    {"from": e.source, "to": e.target, "relation": e.relation, "rationale": e.rationale}
                    for e in logic.edges
                ],
                "round2_remaining_issues": [],
            },
        )
        _save(self.out / "screen_speech_stats.json", {"llm_ok": True, "violations": outline.check_screen_speech()})
        self.save_outline(outline, "generated_v4_3layer")
        self.flush_log()
        # Re-emit status now that the log is persisted so degraded_stages is complete
        # (any LLM stage that failed during planning is now in brain_calls.json).
        self.progress("content_plan", "running", detail="planned")
        return outline

    def global_edit(self, instruction: str, medium: str = "all") -> dict[str, Any]:
        """Re-run ContentPlanner on cached `logic_graph.json` without re-reading the PDF!

        `medium`: 'all' | 'slide' | 'poster' | 'web'.
        """
        from zephylo.pipeline.v3.planner import build_logic_graph, run_content_planner

        paper = self.paper
        if not (self.out / "logic_graph.json").is_file():
            logic = build_logic_graph(paper, log=self.log)
            _save(self.out / "logic_graph.json", logic.model_dump())
        else:
            logic = self.logic_graph

        existing = self.content_plan if (self.out / "content_plan.json").is_file() else None
        target_meds = ("slide", "poster", "web") if medium == "all" else (medium,)
        self.progress("content_plan", detail=f"replan_{medium}")
        new_bundle = run_content_planner(
            logic,
            target_slides=len(existing.slide_plan.slides) if existing else 11,
            audience=existing.audience if existing else "expert conference audience",
            minutes=existing.duration_minutes if existing else 15,
            directives=instruction,
            mediums=target_meds,
            existing=existing,
            log=self.log,
        )
        _save(self.out / "content_plan.json", new_bundle.model_dump())
        valid_ids = [e.exhibit_id for e in logic.exhibits]
        new_outline = new_bundle.slide_plan.to_outline_v3(logic, valid_ids)
        self.save_outline(new_outline, f"replan({medium}): {instruction}")
        self.flush_log()
        result = {
            "medium": medium,
            "instruction": instruction,
            "summary": new_bundle.summary_stats(),
        }
        self.progress("awaiting_confirmation", "awaiting_confirmation", last_edit=result)
        return result

    def render(self, modalities: tuple[str, ...] = ("slide", "poster", "web", "video"), *,
               inspect: bool = True, deterministic_tts: bool = False) -> dict[str, Any]:
        from zephylo.pipeline.v3 import render as R

        outline, paper = self.outline, self.paper
        outputs: dict[str, Any] = {}
        R.write_deck_outline(outline, self.out)
        params: dict[int, dict[str, Any]] = {}
        need_slides = bool({"slide", "video"} & set(modalities))
        if need_slides:
            self.progress("render", modality="slide")
            paths = R.render_slides(outline, paper, self.out, params=params)
            if inspect:
                from zephylo.renderers.inspect import inspect_and_fix_slides

                self.progress("inspect", modality="slide")
                trace = inspect_and_fix_slides(outline, paper, self.out, log=self.log)
                outputs["inspect"] = {"slides_defects_before": trace["rounds"][0]["defect_count"] if trace["rounds"] else 0,
                                      "slides_defects_after": trace["final_defect_count"],
                                      "overflow_after": trace["final_overflow"]}
            blockers = R.spatial_blockers(paths)
            outputs["slide"] = {"path": str(paths[0]), "count": len(paths), "overflow_blockers": sum(blockers.values()),
                                "per_slide_blockers": blockers}
        if "poster" in modalities:
            self.progress("render", modality="poster")
            outputs["poster"] = R.render_poster(outline, paper, self.out)
            if inspect:
                from zephylo.renderers.inspect import inspect_poster

                self.progress("inspect", modality="poster")
                outputs["poster_inspect"] = inspect_poster(outline, paper, self.out, log=self.log)
        if "video" in modalities:
            self.progress("render", modality="video")
            outputs["video"] = R.render_video(self.out, deterministic_tts=deterministic_tts)
        if "web" in modalities:
            self.progress("render", modality="web")
            outputs["web"] = R.render_web(outline, paper, self.out)
        _save(self.out / "v3_outputs.json", outputs)
        self.flush_log()
        status = "complete" if all(
            outputs.get(k, {}).get("overflow_blockers", 0) == 0 for k in ("slide",)
        ) else "needs_repair"
        self.progress("finished", status, outputs={k: v.get("path") for k, v in outputs.items()
                                                    if isinstance(v, dict) and v.get("path")})
        return {"status": status, "outputs": outputs}

    def edit_slide(self, slide_number: int, instruction: str) -> dict[str, Any]:
        from zephylo.pipeline.v3 import render as R
        from zephylo.pipeline.v3.outline import regenerate_slide

        paths = sorted((self.out / "slides").glob("slide_*.html"))
        before = R.file_hashes(paths)
        new, trace = regenerate_slide(self.outline, self.paper, slide_number, instruction, log=self.log)
        self.save_outline(new, f"slide_edit {slide_number}: {instruction}")
        params = {int(k): v for k, v in (_load(self.out / "slides/layout_params.json").items()
                                         if (self.out / "slides/layout_params.json").is_file() else [])}
        R.render_slides(new, self.paper, self.out, params=params, only={slide_number})
        R.write_deck_outline(new, self.out)
        after = R.file_hashes(paths)
        changed = sorted(k for k in after if before.get(k) != after[k])
        self.flush_log()
        result = {**trace, "changed_files": changed,
                  "unchanged_files": len([k for k in after if before.get(k) == after[k]])}
        _save(self.out / "slides/last_slide_edit.json", result)
        return result


def run_v3_pipeline(pdf: Path, out: Path, *, modalities: tuple[str, ...] = ("slide", "poster", "web", "video"),
                    progress_cb: Callable[[dict[str, Any]], None] | None = None, target_slides: int = 11,
                    audience: str = "expert conference audience", minutes: int = 15, directives: str = "",
                    confirm_outline: bool = False, inspect: bool = True, deterministic_tts: bool = False,
                    max_seconds: float | None = None) -> dict[str, Any]:
    """Full v3 run with a hard wall-clock budget (default 20 min).

    The pipeline body executes in a worker thread; if it does not finish within
    ``max_seconds`` the run is marked ``failed`` (``error=timeout``) and the call
    raises :class:`PipelineTimeoutError`. The worker is cooperatively aborted via
    ``V3Run.aborted`` so it cannot overwrite the terminal status. With
    ``confirm_outline`` the run stops after planning (Studio two-step flow).
    """
    budget = PIPELINE_TIMEOUT_S if max_seconds is None else float(max_seconds)
    run = V3Run(out, progress_cb)
    box: dict[str, Any] = {}

    def _work() -> None:
        t0 = time.perf_counter()
        try:
            run.extract(pdf)
            run.plan(target_slides=target_slides, audience=audience, minutes=minutes, directives=directives)
            if confirm_outline:
                run.progress("awaiting_confirmation", "awaiting_confirmation")
                box["result"] = {"status": "awaiting_confirmation", "outline": str(run.out / "outline.json")}
                return
            result = run.render(modalities, inspect=inspect, deterministic_tts=deterministic_tts)
            result["elapsed_s"] = round(time.perf_counter() - t0, 1)
            box["result"] = result
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc

    worker = threading.Thread(target=_work, daemon=True)
    worker.start()
    worker.join(budget)
    if worker.is_alive():
        # Flip status first so the UI leaves "running", then signal the worker.
        run.aborted = True
        run.flush_log()
        run.progress("failed", "failed", error=f"timeout: exceeded {int(budget)}s budget")
        raise PipelineTimeoutError(f"pipeline exceeded {int(budget)}s budget")

    if "error" in box:
        exc = box["error"]
        run.flush_log()
        run.progress("failed", "failed", error=f"{type(exc).__name__}: {exc}")
        raise exc

    return box.get("result", {})
