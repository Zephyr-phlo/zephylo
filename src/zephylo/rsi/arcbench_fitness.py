"""R1 score interface. Benchmarking never mutates the RSI archive."""

from math import isfinite


def arcbench_alignment(report, system="zephylo"):
    """Return mean quiz accuracy on the complete paired cohort, scaled to [0, 1]."""
    from zephylo.evaluation.arcbench import CATEGORIES

    rows = report["papers"]
    if (report["split"] != "dev" or len(rows) != 20
            or any(not all(item["systems"].get(name, {}).get("status") == "complete"
                           for name in ("zephylo", "author", "arcdeck")) for item in rows)):
        raise ValueError("R1 requires all 20 dev papers with matched complete systems")
    if system not in ("zephylo", "author", "arcdeck"):
        raise ValueError("Unknown ArcBench system")
    return sum(row["systems"][system]["quiz"][category]
               for row in rows for category in CATEGORIES) / (100 * len(rows) * len(CATEGORIES))


def r1_fitness(*, external_alignment, rendered_quality, visual_win_rate, efficiency):
    """Combine R1 inputs without treating missing inputs as zero."""
    scores = (external_alignment, rendered_quality, visual_win_rate, efficiency)
    if any(type(score) not in (int, float) or not isfinite(score) or not 0 <= score <= 1 for score in scores):
        raise ValueError("R1 requires four measured scores in [0, 1]")
    return sum(weight * score for weight, score in zip((.4, .3, .2, .1), scores))
