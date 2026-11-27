"""Zephylo program planner: publishing components and layer interfaces."""

from typing import Any, TYPE_CHECKING
from zephylo.contracts.design import DesignProgram, DensityBudget, Palette
from zephylo.contracts.narrative import Mode, NarrativePlan
from zephylo.pipeline.brains import enrich_design_priors

if TYPE_CHECKING:
    from zephylo.pipeline.llm_client import LLMClient

SPECS = {
    Mode.SLIDE: (1280, 720, 170, 6, 22),
    Mode.POSTER: (2000, 1415, 650, 15, 24),
    Mode.WEB: (1440, None, 2400, 100, 18),
    Mode.VIDEO: (1280, 720, 320, 12, 22),
}


def density_for_mode(mode: Mode, failure_priors: dict[str, float] | None = None) -> DensityBudget:
    """Return modality limits adjusted for measured rendering pressure."""
    _, _, words, blocks, font = SPECS[mode]
    pressure = min(0.35, max(0.0, (failure_priors or {}).get("render", 0.0)))
    return DensityBudget(max_words=int(words * (1 - pressure)), max_blocks=blocks, min_font_px=font)


def plan_design(
    plan: NarrativePlan,
    palette: Palette | None = None,
    failure_priors: dict[str, float] | None = None,
    design_priors: dict[str, Any] | None = None,
    *,
    client: "LLMClient | None" = None,
    space_policy: dict[str, Any] | None = None,
) -> DesignProgram:
    """Build and validate the visual program, optionally enriched by Brain 2."""
    width, height, *_ = SPECS[plan.mode]
    enriched_priors = enrich_design_priors(
        plan, design_priors or {}, client, space_policy=space_policy
    )
    # Recurrent spatial failures lower density, without mutating color/family.
    program = DesignProgram(
        priors=enriched_priors,
        mode=plan.mode,
        palette=palette or Palette(),
        width=width,
        height=height,
        density=density_for_mode(plan.mode, failure_priors),
    )
    check_compatibility(plan, program)
    return program


def check_compatibility(plan: NarrativePlan, program: DesignProgram) -> None:
    """Reject mismatched modalities, geometry, or excessive density."""
    if plan.mode != program.mode:
        raise ValueError("narrative and design modes differ")
    width, height, *_ = SPECS[program.mode]
    if (program.width, program.height) != (width, height):
        raise ValueError("incompatible canvas dimensions")
    if plan.used_words > program.density.max_words or len(plan.nodes) > program.density.max_blocks:
        raise ValueError("narrative exceeds design density; prune or paginate first")
