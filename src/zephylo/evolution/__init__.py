"""Zephylo Top-Venue Benchmark Evolution System.

Provides:
- ``FreeCriticClient``: Zero-cost / free-tier API adapter for Observer & Aesthetic Critic
- ``CorpusBenchmarkIndex``: Read-only index over top-venue corpora
- ``SpaceRuleMemory``: Per-space distilled rule store + regression gate
- Four independent per-space evolution frameworks under ``zephylo.evolution.spaces``
"""

from .base import BaseSpaceEvolutionFramework, RubricDimension
from .corpus_index import CorpusBenchmarkIndex
from .critic import CriticEndpoint, FreeCriticClient, resolve_critic_endpoint
from .injector import evolved_layout_rules, format_evolved_rules_for_prompt
from .memory import EvolvedRule, SpaceRuleMemory
from .spaces import (
    PosterEvolutionFramework,
    SPACE_EVOLUTION_CLASSES,
    SlideEvolutionFramework,
    VideoEvolutionFramework,
    WebEvolutionFramework,
    all_space_summaries,
    get_space_framework,
)

__all__ = [
    "BaseSpaceEvolutionFramework",
    "CorpusBenchmarkIndex",
    "CriticEndpoint",
    "EvolvedRule",
    "FreeCriticClient",
    "PosterEvolutionFramework",
    "RubricDimension",
    "SPACE_EVOLUTION_CLASSES",
    "SlideEvolutionFramework",
    "SpaceRuleMemory",
    "VideoEvolutionFramework",
    "WebEvolutionFramework",
    "all_space_summaries",
    "get_space_framework",
    "resolve_critic_endpoint",
]
