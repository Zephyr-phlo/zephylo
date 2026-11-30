"""Registry-driven modality spaces with isolated evidence and preference memory."""

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

from zephylo.contracts.blueprint import normalize_arcdeck_fields
from zephylo.contracts.telemetry import EpisodeTrace
from zephylo.narrative.talk_preferences import DEFAULT_SLIDE_COUNT, TALK_DEFAULTS, talk_preferences
from zephylo.pipeline.brains import reflect_space_evolution
from zephylo.rsi.gepa_evolver import OBJECTIVES, dominates, save
from zephylo.web import registry

LOCK = RLock()


@dataclass(frozen=True)
class ModalitySpaceConfig:
    """Declare all presentation, persistence, and policy defaults for a space."""

    modality: str
    title: str
    subtitle: str
    accent: str
    tint: str
    icon: str
    templates: tuple[str, ...]
    preview_names: tuple[str, ...]
    output_names: tuple[str, ...]
    parameter: str
    parameter_default: Any
    parameter_choices: tuple[Any, ...]
    layer1: dict[str, Any]
    layer2: dict[str, Any]
    rules: tuple[str, ...]


SPACE_CONFIGS = {
    config.modality: config
    for config in (
        ModalitySpaceConfig(
            "slide",
            "Slide 空间",
            "让每一页，只讲清一个关键证据。",
            "#0071E3",
            "#EEF6FF",
            "▤",
            ("Apple Keynote Editorial", "Data-First Benchmark", "Oral Pitch Compact"),
            ("slides_sheet.png", "redeck_sheet.png"),
            ("slides/index.html", "slide_code/slide_01.html"),
            "slide_target_count",
            DEFAULT_SLIDE_COUNT,
            tuple(range(6, 25)),
            {"word_cap": 120},
            {"native_table_threshold": 6, "layout_rotation": True},
            (
                "每页正文不超过 120 词",
                "六行以上优先原生 HTML 表格",
                "轮换布局，保留证据边界",
            ),
        ),
        ModalitySpaceConfig(
            "poster",
            "Poster 空间",
            "把完整研究，凝练成一眼可读的学术现场。",
            "#DF4B2E",
            "#FFF3F0",
            "▥",
            ("Swiss Editorial 3-Column", "Bio-Science Clean Grid", "Visual Hero Split"),
            ("poster_4k.png", "poster_redeck.png"),
            ("poster_4k.png", "poster_redeck.png"),
            "poster_aspect",
            "landscape",
            ("landscape", "portrait", "square"),
            {"word_cap": 480},
            {"column_balance_tolerance_px": 35, "footer_safety_gap_px": 32},
            (
                "顶层 RST 正文预算不超过 480 词",
                "三栏底边差控制在 35px 内",
                "为页脚保留至少 32px 安全距离",
            ),
        ),
        ModalitySpaceConfig(
            "web",
            "Web 空间",
            "让读者按自己的节奏，探索研究证据。",
            "#0D8A72",
            "#ECFDF8",
            "⌘",
            ("Distill Interactive Funnel", "Minimal Paper Reader"),
            ("web_desktop_top.png",),
            ("web/index.html", "web_vggt/index.html"),
            "web_default_mode",
            "progressive",
            ("progressive", "reader"),
            {"word_cap": 2400},
            {"fold_depth": 2, "mobile_breakpoint_px": 600},
            (
                "两层渐进披露，核心证据先行",
                "600px 以下切换移动布局",
                "桌面与手机分别验证溢出",
            ),
        ),
        ModalitySpaceConfig(
            "video",
            "Video 空间",
            "用有节奏的叙述，带观众走进研究。",
            "#6E56CF",
            "#F5F2FF",
            "▷",
            ("2-Min Oral Teaser", "Deep-Dive Narrated Deck"),
            ("video_sheet.png",),
            ("presentation.mp4",),
            "video_target_minutes",
            2,
            (1, 2, 5, 10),
            {"word_cap": 90},
            {"spoken_words_per_minute": 130, "scene_pause_seconds": 1},
            (
                "每场景口播不超过 90 词",
                "以每分钟 130 词安排节奏",
                "场景之间保留一秒停顿",
            ),
        ),
    )
}


ARCDECK_AUTO = {
    "arcdeck_theme": "auto", "arcdeck_pptx_theme": "auto", "arcdeck_design": -1,
    "arcdeck_pptx_template": 0, "arcdeck_palette": "auto",
}


class SpaceManager:
    """Persist each registered space independently of the global RSI archive."""

    def __init__(self, root: Path | None = None) -> None:
        """Use the project root or an explicitly isolated test root."""
        self.root = Path(root) if root is not None else registry.ROOT

    def config(self, modality: str) -> ModalitySpaceConfig:
        """Resolve a registered modality without accepting arbitrary paths."""
        if modality not in SPACE_CONFIGS:
            raise KeyError("Unknown modality space")
        return SPACE_CONFIGS[modality]

    def directory(self, modality: str) -> Path:
        """Create missing defaults only inside the requested modality folder."""
        config = self.config(modality)
        directory = self.root / "data/spaces" / modality
        defaults = {
            "templates": [
                {"id": f"{modality}-{i}", "name": name}
                for i, name in enumerate(config.templates)
            ],
            "showcase": [],
            "rsi_archive": [],
            "rsi_history": [],
            "feedback": [],
            "preferences": {
                "preferred_palette": "auto",
                "density_style": "balanced",
                "include_failure_boundaries": True,
                "custom_note": "",
                "active_template": f"{modality}-0",
                config.parameter: config.parameter_default,
            },
        }
        with LOCK:
            for name, value in defaults.items():
                path = directory / f"{name}.json"
                if not path.exists():
                    save(path, value)
        return directory

    def read(self, modality: str, name: str) -> Any:
        """Read a persisted space record after initializing its defaults."""
        record = registry.read(self.directory(modality) / f"{name}.json")
        if name != "preferences":
            return record
        defaults = TALK_DEFAULTS if modality == "slide" else {}
        return ARCDECK_AUTO | defaults | normalize_arcdeck_fields(record)

    def save_preferences(self, modality: str, values: dict[str, Any]) -> dict[str, Any]:
        """Validate a partial preference update and publish it atomically."""
        config = self.config(modality)
        if not isinstance(values, dict):
            raise ValueError("Preferences must be an object")
        from zephylo.library.arcdeck_themes import GENES

        values = normalize_arcdeck_fields(values)

        with LOCK:
            current = self.read(modality, "preferences")
            if values.keys() - current.keys():
                raise ValueError("Unknown preference field")
            updated = current | values
            if modality == "slide":
                updated.update(talk_preferences(updated))
            choices = {
                **{key: (ARCDECK_AUTO[key], *allowed) for key, allowed in GENES.items()},
                "preferred_palette": ("auto", "bio-teal", "crimson", "indigo", "slate"),
                "density_style": ("compact", "balanced", "evidence_rich"),
                "active_template": tuple(
                    t["id"] for t in self.read(modality, "templates")
                ),
                config.parameter: config.parameter_choices,
            }
            for field, allowed in choices.items():
                if (
                    type(updated[field]) is not type(allowed[0])
                    or updated[field] not in allowed
                ):
                    raise ValueError(f"Invalid {field}")
            if type(updated["include_failure_boundaries"]) is not bool:
                raise ValueError("include_failure_boundaries must be boolean")
            if (
                not isinstance(updated["custom_note"], str)
                or len(updated["custom_note"]) > 2000
            ):
                raise ValueError("custom_note must be text of at most 2000 characters")
            save(self.directory(modality) / "preferences.json", updated)
            return updated

    def save_feedback(
        self, modality: str, note: str, rating: str = "neutral"
    ) -> list[dict[str, Any]]:
        """Persist one explicit user critique for future Reflective GEPA-RSI rounds."""
        self.config(modality)
        cleaned = str(note or "").strip()
        if not cleaned or len(cleaned) > 1000:
            raise ValueError("Feedback note must be 1 to 1000 characters")
        allowed_ratings = ("positive", "neutral", "negative")
        chosen_rating = rating if rating in allowed_ratings else "neutral"
        with LOCK:
            items = list(self.read(modality, "feedback") or [])
            items.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "rating": chosen_rating,
                    "note": cleaned,
                }
            )
            items = items[-20:]
            save(self.directory(modality) / "feedback.json", items)
            return items

    def traces(self, modality: str) -> list[EpisodeTrace]:
        """Load validated traces and filter by modality before any aggregation."""
        self.config(modality)
        found = {}
        paths = list((self.root / "data/rsi/traces").glob("*.json"))
        paths += list((self.root / "runs").glob("*/episode_trace.json"))
        for path in sorted(paths):
            content = registry.read(path)
            for item in content if isinstance(content, list) else [content]:
                try:
                    trace = EpisodeTrace.model_validate_json(json.dumps(item))
                except ValueError:
                    continue
                if trace.mode.value == modality:
                    found[trace.episode_id] = trace
        return list(found.values())

    def pareto(self, modality: str) -> list[dict[str, Any]]:
        """Select measured specialists only from attributable same-modality episodes."""
        groups: dict[str, list[EpisodeTrace]] = {}
        for trace in self.traces(modality):
            if trace.policy_id and all(key in trace.scores for key in OBJECTIVES):
                groups.setdefault(trace.policy_id, []).append(trace)
        policies = []
        for policy_id, traces in groups.items():
            policies.append(
                {
                    "policy_id": policy_id,
                    "modality": modality,
                    "evaluation_status": "measured",
                    "scores": {
                        key: sum(t.scores[key] for t in traces) / len(traces)
                        for key in OBJECTIVES
                    },
                    "episode_ids": [t.episode_id for t in traces],
                    "evaluation_dataset": sorted({t.paper_id for t in traces}),
                    "rules": self.config(modality).rules,
                    "score_provenance": (
                        "Historical policy-attributed modality episodes"
                    ),
                }
            )
        unique = {}
        for policy in policies:
            key = (
                tuple(policy["evaluation_dataset"]),
                tuple(policy["scores"][objective] for objective in OBJECTIVES),
            )
            unique[key] = policy
        policies = list(unique.values())
        return [
            p
            for p in policies
            if not any(
                q["evaluation_dataset"] == p["evaluation_dataset"]
                and dominates(q["scores"], p["scores"])
                for q in policies
                if q is not p
            )
        ]

    def runtime_policy(self, modality: str) -> dict[str, Any]:
        """Snapshot scoped rules and current preferences for a new run."""
        config = self.config(modality)
        preferences = self.read(modality, "preferences")
        archive = self.read(modality, "rsi_archive")
        latest = archive[-1] if archive else {}
        layer1 = dict(latest.get("layer1_pruning_rules", config.layer1))
        layer2 = dict(latest.get("layer2_design_priors", config.layer2))
        layer1["word_cap"] = min(
            config.layer1["word_cap"], layer1.get("base_word_cap", layer1["word_cap"])
        )
        layer1["base_word_cap"] = layer1["word_cap"]
        if preferences["density_style"] == "compact":
            layer1["word_cap"] = int(layer1["word_cap"] * 0.8)
        layer2["template_id"] = preferences["active_template"]
        template_index = next(
            (
                i
                for i, template in enumerate(self.read(modality, "templates"))
                if template["id"] == preferences["active_template"]
            ),
            0,
        )
        if modality == "poster":
            layer2["column_ratio"] = (
                [1.12, 1.0, 1.0],
                [1.0, 1.0, 1.0],
                [1.4, 0.8, 0.8],
            )[template_index % 3]
        v2_genes = latest.get(
            "v2_genes",
            {
                "dialect": "apple_keynote" if modality == "slide" else "swiss_editorial",
                "avoid_consecutive_same": True,
                "preferred_templates": ["T2_ImageRight", "T3_ImageLeft", "T4_ImageTop"],
                "visual_element_overrides": {
                    "method": "process_flow",
                    "results": "stats_callout",
                    "ablation": "comparison",
                },
                "poster_chart_preference": "table_and_svg",
            },
        )
        v2_genes = normalize_arcdeck_fields(v2_genes)
        return {
            "modality": modality,
            "policy_id": latest.get("policy_id", f"{modality}-baseline"),
            "rules": list(latest.get("rules", config.rules)),
            "prompt_patch": str(latest.get("prompt_patch", "")).strip(),
            "v2_genes": v2_genes,
            "layer1_pruning_rules": layer1,
            "layer2_design_priors": layer2 | preferences | {"v2_genes": v2_genes},
            "preferences": preferences,
        }

    def evolve_space(
        self, modality: str, *, client: Any = None
    ) -> dict[str, Any]:
        """Record one isolated evidence-guided proposal with optional Brain 5 reflection."""
        with LOCK:
            traces = self.traces(modality)
            config = self.config(modality)
            history = self.read(modality, "rsi_history")
            archive = self.read(modality, "rsi_archive")
            feedback = self.read(modality, "feedback") or []
            spatial_evidence = self.showcase(modality)
            generation = len(history) + 1
            scores = {}
            for key in OBJECTIVES:
                measured = [t.scores[key] for t in traces if key in t.scores]
                scores[key] = sum(measured) / len(measured) if measured else None
            scores["spatial_clean_rate"] = (
                sum(t.spatial_blockers == 0 for t in traces) / len(traces)
                if traces
                else None
            )
            base_policy = self.runtime_policy(modality)
            reflected = reflect_space_evolution(
                modality=modality,
                config_rules=config.rules,
                traces=traces,
                spatial_evidence=spatial_evidence,
                preferences=base_policy["preferences"],
                feedback=feedback,
                client=client,
            )
            policy = base_policy | {
                "policy_id": f"{modality}-gen{generation}",
                "generation": generation,
                "scores": scores,
                "evaluation_status": "candidate",
                "score_provenance": (
                    "Observed modality trace aggregate, not candidate evaluation"
                ),
                "rules": reflected["rules"],
                "reflection": reflected["reflection"],
                "prompt_patch": reflected["prompt_patch"],
                "v2_genes": reflected["v2_genes"],
                "brain_provider": reflected["brain_provider"],
                "brain_status": reflected["brain_status"],
            }
            policy["layer2_design_priors"] = dict(policy["layer2_design_priors"]) | {
                "v2_genes": reflected["v2_genes"]
            }
            gradients: dict[str, list[str]] = {}
            for trace in traces:
                for stage, messages in trace.stage_gradients.items():
                    gradients.setdefault(stage, []).extend(messages)
            factor = reflected["word_cap_factor"]
            if any(t.spatial_blockers for t in traces) or any(
                item["metrics"].get("blockers") for item in spatial_evidence
            ):
                factor = min(factor, 0.9)
            if factor != 1.0:
                policy["layer1_pruning_rules"]["base_word_cap"] = int(
                    config.layer1["word_cap"] * factor
                )
                density_factor = (
                    0.8 if policy["preferences"]["density_style"] == "compact" else 1
                )
                policy["layer1_pruning_rules"]["word_cap"] = int(
                    policy["layer1_pruning_rules"]["base_word_cap"] * density_factor
                )
            round_record = {
                "generation": generation,
                "modality": modality,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "traces_analyzed": len(traces),
                "episode_ids": [t.episode_id for t in traces],
                "spatial_evidence": spatial_evidence,
                "stage_gradients": gradients,
                "preferences": policy["preferences"],
                "feedback_count": len(feedback),
                "reflection": reflected["reflection"],
                "prompt_patch": reflected["prompt_patch"],
                "brain_provider": reflected["brain_provider"],
                "brain_status": reflected["brain_status"],
                "delta_summary": reflected["reflection"],
                "policy_id": policy["policy_id"],
            }
            save(self.directory(modality) / "rsi_archive.json", archive + [policy])
            save(
                self.directory(modality) / "rsi_history.json", history + [round_record]
            )
            return {
                "round": round_record,
                "policies": [policy],
                "pareto": self.pareto(modality),
                "candidates": [policy],
            }

    def showcase(self, modality: str) -> list[dict[str, Any]]:
        """Link locally available artifacts across all completed runs for this modality."""
        config = self.config(modality)
        result = []
        available = registry.runs() if self.root == registry.ROOT else {}
        output_suffixes = {
            "slide": ("slides/slide_01.html", "slides/index.html", "index.html"),
            "poster": ("poster/poster_4k.png", "poster/poster.html", "poster_redeck.png"),
            "web": ("web/index.html", "web_vggt/index.html"),
            "video": ("video/presentation.mp4", "video_vggt/presentation.mp4", "video.mp4"),
        }.get(modality, config.output_names)
        for rid, run in available.items():
            files = registry.inventory(run)
            output_hit = next(
                (
                    (a, p)
                    for name in (*output_suffixes, *config.output_names)
                    for a, p in files
                    if p.as_posix().endswith(name)
                ),
                None,
            )
            if not output_hit:
                continue
            previews = [
                (a, p)
                for name in (*config.preview_names, "poster_4k.png", "slide_01.png", "figure_3.png", "figure_1.png")
                for a, p in files
                if p.name == name
            ]
            if not previews:
                previews = [(a, p) for a, p in files if p.suffix.lower() == ".png"][:1]
            alias, path = previews[0] if previews else output_hit
            reports = []
            for a, p in files:
                if p.suffix != ".json" or not (
                    "final" in p.name or "spatial_metrics" in p.name or "poster_inspect" in p.name
                ):
                    continue
                content = registry.read(p)
                matches_mode = isinstance(content, dict) and (
                    content.get("mode") == modality
                    or (modality == "poster" and "poster_inspect" in p.name)
                    or (
                        modality in str(p.relative_to(run["roots"][a])).lower()
                        and "spatial_metrics" in p.name
                    )
                )
                if matches_mode:
                    blk = content.get("blockers", content.get("spatial_blockers"))
                    if isinstance(blk, int):
                        reports.append({**content, "blockers": blk})
            metrics = {
                "blockers": sum(r["blockers"] for r in reports) if reports else 0
            }
            for report in reports:
                metrics.update(report.get("measurements", {}))
                if "bottom_delta" in report:
                    metrics["column_bottom_delta"] = report["bottom_delta"]
                if "footer_gap" in report:
                    metrics["footer_gap"] = report["footer_gap"]
            out_alias, out_path = output_hit
            result.append(
                {
                    "run_id": rid,
                    "title": run["title"],
                    "preview_url": registry.url(run, alias, path),
                    "metrics": metrics,
                    "workspace_url": f"/#run={rid}",
                    "output_url": registry.url(run, out_alias, out_path),
                }
            )
        save(self.directory(modality) / "showcase.json", result)
        return result

    def payload(self, modality: str) -> dict[str, Any]:
        """Return a full space view with scoped history and recent evidence."""
        traces = self.traces(modality)
        archive = self.read(modality, "rsi_archive")
        return {
            "config": asdict(self.config(modality)),
            "templates": self.read(modality, "templates"),
            "showcase": self.showcase(modality),
            "preferences": self.read(modality, "preferences"),
            "feedback": self.read(modality, "feedback") or [],
            "rsi": {
                "generation": len(self.read(modality, "rsi_history")),
                "policies": self.pareto(modality) + archive[-1:],
                "pareto": self.pareto(modality),
                "history": self.read(modality, "rsi_history"),
                "spatial_clean_rate": sum(t.spatial_blockers == 0 for t in traces)
                / len(traces)
                if traces
                else None,
            },
            "recent_runs": [t.model_dump(mode="json") for t in traces[-6:]],
        }

    def summaries(self) -> list[dict[str, Any]]:
        """List registered spaces with measured summary statistics."""
        result = []
        for modality in SPACE_CONFIGS:
            payload = self.payload(modality)
            result.append(
                payload["config"]
                | {
                    "template_count": len(payload["templates"]),
                    "showcase_count": len(payload["showcase"]),
                    "active_rsi_generation": payload["rsi"]["generation"],
                    "spatial_clean_rate": payload["rsi"]["spatial_clean_rate"],
                }
            )
        return result
