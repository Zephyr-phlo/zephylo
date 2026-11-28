"""Evidence-guided policy proposals and measured Pareto selection.

Mutations remain candidates until a new runtime episode evaluates that policy.
No simulated improvements are promoted as measured rewards.
"""

from typing import Any
import json
import hashlib
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from zephylo.contracts.telemetry import EvolutionPolicy, EvolutionRound, EpisodeTrace
from zephylo.contracts.narrative import Mode
from zephylo.rsi.trace_store import TraceStore
from zephylo.rsi.quiz_judge import build_paper_quiz, evaluate_deliverable

# === Shared evolution state ===
LOCK = threading.RLock()
OBJECTIVES = ("scientific_rigor", "quiz_retention", "spatial_clean_rate", "efficiency_score")


# === Persistence and policy comparison ===
def save(path: "Path", value: "Any") -> "None":
    """Write indented JSON, creating the parent directory when needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def archetype(text: "str") -> "str":
    """Classify paper text into a policy specialization."""
    text = text.casefold()
    return (
        "ai4science_bio"
        if any(key in text for key in ("protein", "biology", "plm", "bio-"))
        else (
            "cv_3d"
            if any(key in text for key in ("vggt", "geometry", "3d", "vision"))
            else "llm_systems" if any(key in text for key in ("language model", "flashattention", "attention kernel")) else "general"
        )
    )


def dominates(a: "dict[str, float]", b: "dict[str, float]") -> "bool":
    """Return whether the first candidate Pareto-dominates the second."""
    return all(a.get(key, 0) >= b.get(key, 0) for key in OBJECTIVES) and any(
        a.get(key, 0) > b.get(key, 0) for key in OBJECTIVES
    )


def policy_frontier(policies: "list[EvolutionPolicy]") -> "list[EvolutionPolicy]":
    """Select nondominated policies within comparable evaluation groups."""
    active = [policy for policy in policies if policy.evaluation_status in ("baseline", "measured")]

    def outranks(q: "EvolutionPolicy", p: "EvolutionPolicy") -> "bool":
        """Compare policies only within compatible evaluation groups."""
        comparable = q.archetype == p.archetype and q.evaluation_dataset == p.evaluation_dataset
        return (
            comparable
            and q.evaluation_status == "measured"
            and (
                dominates(q.scores, p.scores)
                or (q.scores == p.scores and q.generation > p.generation)
            )
        )

    return [
        policy
        for policy in active
        if not any(
            outranks(candidate_policy, policy)
            for candidate_policy in active
            if candidate_policy != policy
        )
    ]


# === Evidence ingestion and measured evolution ===
class ZephyloRSI:
    """Propose policies and promote them using measured replay evidence."""

    def __init__(self, store_dir: Path) -> "None":
        """Initialize the instance and its local resources."""
        with LOCK:
            self._initialize(store_dir)

    def _initialize(self, store_dir: "Path") -> "None":
        """Create baseline policy and history files when absent."""
        self.store_dir = Path(store_dir)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.traces = TraceStore(self.store_dir / "traces")
        archive = self.store_dir / "pareto_archive.json"
        if not archive.exists():
            policies = []
            for kind in ("general", "cv_3d", "ai4science_bio", "llm_systems"):
                policies.append(
                    EvolutionPolicy(
                        policy_id="gen0_" + kind,
                        generation=0,
                        archetype=kind,
                        layer1_pruning_rules={
                            "relation_weights": {
                                "evidence": 1.0,
                                "limitation": 1.0,
                                "background": 0.5,
                            },
                            "word_budgets": {
                                "slide": 150,
                                "poster": 500,
                                "web": 1800,
                                "video": 250,
                            },
                            "directives": [
                                "Quote source evidence; never invent unreported metrics."
                            ],
                        },
                        layer2_design_priors={
                            "palette_affinity": {
                                "general": "slate",
                                "cv_3d": "crimson",
                                "ai4science_bio": "bio-teal",
                                "llm_systems": "indigo",
                            }[kind],
                            "column_ratio": [1.12, 1.0, 1.0],
                            "table_ratio": 0.3,
                            "chart_ratio": 0.4,
                        },
                    ).model_dump(mode="json")
                )
            save(archive, policies)
        if not (self.store_dir / "evolution_history.json").exists():
            save(self.store_dir / "evolution_history.json", [])

    def policies(self) -> "list[EvolutionPolicy]":
        """Load validated policies from the archive."""
        return [
            EvolutionPolicy.model_validate(observation)
            for observation in json.loads((self.store_dir / "pareto_archive.json").read_text())
        ]

    def ingest_runs(self) -> "None":
        """Import existing run evidence under the shared evolution lock."""
        with LOCK:
            self._ingest_runs()

    def _ingest_runs(self) -> "None":
        """Import validated episode records and measured historical evidence."""
        from zephylo.web import registry

        known = {trace.episode_id for trace in self.traces.read_all()}
        for run in registry.runs().values():
            run_nodes = registry.nodes(run)
            existing = [
                record["content"]
                for record in run_nodes["records"]
                if record["path"].endswith("episode_trace.json")
            ]
            valid_existing = False
            for content in existing:
                entries = content if isinstance(content, list) else [content]
                for item in entries:
                    try:
                        trace = EpisodeTrace.model_validate_json(json.dumps(item))
                    except ValueError:
                        continue
                    valid_existing = True
                    if trace.episode_id not in known:
                        self.traces.append(trace)
                        known.add(trace.episode_id)
            eid = "historical_poster_v2_" + run["id"]
            if valid_existing or eid in known:
                continue
            reports = []
            for record in run_nodes["spatial"]:
                if "poster" not in record["path"].casefold():
                    continue
                record_content = record["content"]
                if isinstance(record_content, dict) and isinstance(
                    record_content.get("blockers"), int
                ):
                    reports.append(record_content)
                elif isinstance(record_content, dict) and "overlaps" in record_content:
                    reports.append(
                        {
                            "blockers": sum(
                                len(record_content.get(key, []))
                                for key in ("overlaps", "overflow", "out_of_bounds")
                            )
                        }
                    )
                elif isinstance(record_content, dict) and "desktop" in record_content:
                    for view in record_content.values():
                        if isinstance(view, dict):
                            reports.append(
                                {
                                    "blockers": sum(
                                        len(view.get(key, []))
                                        for key in ("overlaps", "overflow", "out_of_bounds")
                                    )
                                }
                            )
            if not reports:
                continue
            paper = str((run_nodes["source"]["paper"] or {}).get("content", ""))
            artifacts = []
            for alias, artifact_path in registry.inventory(run):
                if artifact_path.suffix == ".html" and "poster" in str(artifact_path).casefold():
                    artifacts.append(artifact_path.read_text(errors="replace"))
            repairs = []
            for record in run_nodes["repairs"]:
                if "poster" not in record["path"].casefold():
                    continue
                record_content = record["content"]
                if isinstance(record_content, list):
                    repairs.extend(record_content)
                elif isinstance(record_content, dict):
                    for key in ("steps", "repairs", "iterations"):
                        if isinstance(record_content.get(key), list):
                            repairs.extend(record_content[key])
                            break
            credit = evaluate_deliverable(
                "\n".join(artifacts), build_paper_quiz(paper), reports, repairs, source_text=paper
            )
            scores = {key: getattr(credit, key) for key in OBJECTIVES}
            self.traces.append(
                EpisodeTrace(
                    episode_id=eid,
                    paper_id=run["id"],
                    mode=Mode.POSTER,
                    spatial_blockers=sum(record["blockers"] for record in reports),
                    quiz_score=credit.quiz_retention,
                    fidelity=credit.scientific_rigor,
                    cost=float(len(repairs)),
                    scores=scores,
                    stage_gradients=credit.stage_gradients,
                    evidence=[
                        "Historical aggregate; lexical quiz proxy; policy attribution unknown"
                    ]
                    + [record["path"] for record in run_nodes["spatial"]],
                )
            )

    def resolve_policy(self, archetype: str) -> "EvolutionPolicy":
        """Choose the strongest active policy for the requested specialization."""
        peers = [
            policy
            for policy in self.policies()
            if policy.archetype == archetype
            and policy.evaluation_status in ("baseline", "measured")
        ]
        return max(
            peers or [policy for policy in self.policies() if policy.archetype == "general"],
            key=lambda p: (
                p.scores.get("spatial_clean_rate", 0) == 1,
                sum(p.scores.values()),
                p.generation,
            ),
        )

    def evaluate_policy(self, policy: "EvolutionPolicy") -> "bool":
        """Replay source-grounded IR through real planner/renderer/Chromium.

        Parent and mutation use the same saved inputs, not assigned score gains.
        """
        from zephylo.web import registry
        from zephylo.contracts.narrative import UnifiedNarrativeIR
        from zephylo.contracts.design import Palette
        from zephylo.narrative.rst_pruner import prune
        from zephylo.design.program_planner import plan_design
        from zephylo.renderers.poster_html import render
        from zephylo.spatial.engine import SpatialEngine

        inputs = []
        for run in registry.runs().values():
            path = run["roots"]["run"] / "narrative/rst_tree.json"
            if not path.is_file():
                continue
            try:
                ir = UnifiedNarrativeIR.model_validate_json(path.read_text())
            except ValueError:
                continue
            if (
                policy.archetype != "general"
                and archetype(ir.source_pack.title) != policy.archetype
            ):
                continue
            inputs.append((run["id"], ir))
        if not inputs:
            return False
        observations = []
        evaluated = []
        for paper, ir in inputs:
            directory = self.store_dir / "evaluations" / policy.policy_id / paper
            directory.mkdir(parents=True, exist_ok=True)
            try:
                budget = min(650, policy.layer1_pruning_rules["word_budgets"]["poster"])
                plan = prune(
                    ir,
                    Mode.POSTER,
                    budget,
                    {
                        key: 1 - value
                        for key, value in policy.layer1_pruning_rules["relation_weights"].items()
                    },
                )
                if len(plan.nodes) > 6:
                    kept = [plan.nodes[0]] + sorted(
                        plan.nodes[1:], key=lambda n: n.priority, reverse=True
                    )[:5]
                    plan = plan.model_copy(
                        update={
                            "nodes": kept,
                            "used_words": sum(discourse_node.word_cost for discourse_node in kept),
                            "omitted_ids": plan.omitted_ids
                            + [
                                discourse_node.id
                                for discourse_node in plan.nodes
                                if discourse_node not in kept
                            ],
                        }
                    )
                ids = {sid for discourse_node in plan.nodes for sid in discourse_node.source_ids}
                plan = plan.model_copy(
                    update={
                        "sources": [
                            source.model_copy(update={"locator": source.id})
                            for source in ir.source_pack.sources
                            if source.id in ids
                        ]
                    }
                )
                color = {
                    "bio-teal": "#0F766E",
                    "crimson": "#A8102E",
                    "indigo": "#4338CA",
                    "slate": "#334155",
                }[policy.layer2_design_priors["palette_affinity"]]
                html = render(
                    plan,
                    plan_design(
                        plan,
                        Palette(paper="#FFFFFF", accent=color),
                        design_priors=policy.layer2_design_priors,
                    ),
                )
                ratio = policy.layer2_design_priors.get("column_ratio", [1.12, 1.0, 1.0])
                html = html.replace(
                    "grid-template-columns:1.12fr 1fr 1fr",
                    "grid-template-columns:"
                    + " ".join(str(observation) + "fr" for observation in ratio),
                )
                path = directory / "poster.html"
                path.write_text(html)
                report = SpatialEngine().check(path, Mode.POSTER)
                credit = evaluate_deliverable(
                    html,
                    build_paper_quiz(ir),
                    report,
                    0,
                    source_text=" ".join(source.excerpt for source in ir.source_pack.sources),
                )
                save(directory / "spatial_metrics.json", report.as_dict())
                scores = {key: getattr(credit, key) for key in OBJECTIVES}
                observations.append(scores)
                evaluated.append(paper + hashlib.sha256(ir.model_dump_json().encode()).hexdigest())
                fingerprint = hashlib.sha256(
                    (ir.model_dump_json() + html + json.dumps(scores, sort_keys=True)).encode()
                ).hexdigest()[:12]
                eid = f"eval_{policy.policy_id}_{paper}_{fingerprint}"
                if not (self.store_dir / "traces" / f"{eid}.json").exists():
                    self.traces.append(
                        EpisodeTrace(
                            episode_id=eid,
                            paper_id=paper,
                            mode=Mode.POSTER,
                            spatial_blockers=report.blockers,
                            quiz_score=credit.quiz_retention,
                            fidelity=credit.scientific_rigor,
                            cost=0.0,
                            scores=scores,
                            stage_gradients=credit.stage_gradients,
                            policy_id=policy.policy_id,
                            evidence=[
                                str(path),
                                "Offline source-IR replay; lexical proxy, not held-out validation",
                            ],
                        )
                    )
            except (ValueError, OSError):
                continue
        if not observations:
            return False
        policy.scores = {
            key: sum(observation[key] for observation in observations) / len(observations)
            for key in OBJECTIVES
        }
        policy.evaluation_status = "measured"
        policy.evaluation_dataset = hashlib.sha256("|".join(sorted(evaluated)).encode()).hexdigest()
        return True

    def evolve_once(self) -> "EvolutionRound":
        """Evaluate parents and mutations, then persist the resulting frontier."""
        with LOCK:
            self.ingest_runs()
            traces = self.traces.read_all()
            policies = self.policies()
            history = json.loads((self.store_dir / "evolution_history.json").read_text())
            generation = len(history) + 1
            gradients = {stage: [] for stage in ("extract", "plan", "render")}
            for trace in traces:
                for stage in gradients:
                    gradients[stage].extend(
                        f"{trace.paper_id}: {observation}"
                        for observation in trace.stage_gradients.get(stage, [])
                    )
            accepted = []
            # Re-evaluate comparable parents on the exact current replay set.
            previous_ids = set(history[-1]["pareto_frontier_ids"]) if history else set()
            for policy in policies:
                if policy.evaluation_status in ("baseline", "measured"):
                    if previous_ids and policy.policy_id not in previous_ids:
                        policy.evaluation_status = "retired"
                    else:
                        self.evaluate_policy(policy)
            frontier = policy_frontier(policies)
            proposed = []
            for kind in ("general", "cv_3d", "ai4science_bio", "llm_systems"):
                peers = [policy for policy in frontier if policy.archetype == kind]
                parent = max(
                    peers,
                    key=lambda p: (
                        p.scores.get("spatial_clean_rate", 0) == 1,
                        sum(p.scores.values()),
                        p.generation,
                    ),
                )
                rules = json.loads(json.dumps(parent.layer1_pruning_rules))
                priors = json.loads(json.dumps(parent.layer2_design_priors))
                rules["relation_weights"]["limitation"] = min(
                    2.0, rules["relation_weights"].get("limitation", 1.0) + 0.1
                )
                rules["directives"] = list(
                    dict.fromkeys(
                        rules["directives"]
                        + ["Mark missing comparator, ablation, and failure boundary as unreported."]
                    )
                )
                if gradients["render"]:
                    rules["word_budgets"] = {
                        key: max(80, int(value * 0.9))
                        for key, value in rules["word_budgets"].items()
                    }
                priors["column_ratio"] = [1.0, 1.0, 1.0]
                candidate = EvolutionPolicy(
                    policy_id=f"gen{generation}_{kind}",
                    generation=generation,
                    archetype=kind,
                    parent_id=parent.policy_id,
                    layer1_pruning_rules=rules,
                    layer2_design_priors=priors,
                    mutation_rationale=(
                        "Protect failure boundaries; reduce density only when repair evidence exists. "
                        "Requires paired runtime evaluation."
                    ),
                    evaluation_status="candidate",
                )
                self.evaluate_policy(candidate)
                proposed.append(
                    {
                        "before": parent.model_dump(mode="json"),
                        "after": candidate.model_dump(mode="json"),
                    }
                )
                policies.append(candidate)
            frontier = policy_frontier(policies)
            for policy in policies:
                if policy.evaluation_status == "measured" and policy not in frontier:
                    policy.evaluation_status = "retired"
            accepted = [
                policy.policy_id for policy in frontier if policy.evaluation_status == "measured"
            ]
            record = EvolutionRound(
                generation=generation,
                timestamp=datetime.now(timezone.utc).isoformat(),
                traces_analyzed=len(traces),
                stage_gradients=gradients,
                proposed_mutations=proposed,
                accepted_policies=accepted,
                pareto_frontier_ids=[policy.policy_id for policy in frontier],
                delta_summary=(
                    f"{len(traces)} input traces; {len(proposed)} proposals; "
                    f'{sum(mutation["after"]["evaluation_status"] == "measured" for mutation in proposed)} '
                    "measured source-IR replays. Unmeasured candidates remain inactive; "
                    "proxy scores require held-out validation."
                ),
            )
            save(
                self.store_dir / "pareto_archive.json",
                [policy.model_dump(mode="json") for policy in policies],
            )
            save(
                self.store_dir / "evolution_history.json",
                history + [record.model_dump(mode="json")],
            )
            return record

    def dashboard(self) -> "dict[str, Any]":
        """Return episode, policy, and evolution summaries under the shared lock."""
        with LOCK:
            return self._dashboard()

    def _dashboard(self) -> "dict[str, Any]":
        """Assemble current episode, policy, and evolution summaries."""
        self.ingest_runs()
        episodes = self.traces.read_all()
        history = json.loads((self.store_dir / "evolution_history.json").read_text())
        policies = self.policies()
        return {
            "episodes": [
                trace.model_dump(mode="json") | {"paper": trace.paper_id} for trace in episodes
            ],
            "policies": [policy.model_dump(mode="json") for policy in policies],
            "evolution_history": history,
            "stage_gradients": history[-1]["stage_gradients"] if history else {},
            "generation": len(history),
            "spatial_clean_rate": sum(trace.spatial_blockers == 0 for trace in episodes)
            / max(1, len(episodes)),
            "frontier_ids": (
                history[-1]["pareto_frontier_ids"]
                if history
                else [policy.policy_id for policy in policies]
            ),
        }
