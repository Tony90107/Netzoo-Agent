"""Semantic consistency checks for bounded Router outcome hypotheses."""

from __future__ import annotations

from collections.abc import Sequence

from ..contracts import OutcomeHypothesis
from .request_integrity import granularity_left_open

__all__ = [
    "select_primary_hypothesis",
]


def select_primary_hypothesis(
    hypotheses: Sequence[OutcomeHypothesis],
    *,
    user_task: str = "",
) -> OutcomeHypothesis | None:
    """Select one evidence-leading hypothesis while preserving equal-score ties."""
    scored = sorted(
        (
            sum(
                2 if item.source == "explicit" else 1
                for item in hypothesis.evidence
            ),
            hypothesis.confidence,
            index,
            hypothesis,
        )
        for index, hypothesis in enumerate(hypotheses)
    )
    if not scored:
        return None
    best = scored[-1]
    granularity_open = bool(user_task and granularity_left_open(user_task))
    tied = len(scored) > 1 and best[:2] == scored[-2][:2]
    if tied:
        if not granularity_open:
            return None
        top_outcomes = [
            item[3].outcome.model_dump(
                exclude={"granularity", "unresolved_dimensions"}
            )
            for item in scored if item[:2] == best[:2]
        ]
        if any(outcome != top_outcomes[0] for outcome in top_outcomes[1:]):
            return None
    primary = best[3]
    if (
        granularity_open
        and primary.outcome.granularity in {"aggregate", "sample_specific"}
    ):
        # Hypotheses may rank a plausible alternative above the neutral reading
        # because inferred evidence adds to the evidence score. A request that
        # explicitly leaves granularity undecided has not selected that result;
        # keep the strongest shared outcome fields while withholding this one.
        unresolved = list(dict.fromkeys([
            *primary.outcome.unresolved_dimensions,
            "granularity",
        ]))[:4]
        outcome = primary.outcome.model_copy(update={
            "granularity": "unknown",
            "unresolved_dimensions": unresolved,
        })
        return primary.model_copy(update={
            "outcome": outcome,
            "evidence": [
                item for item in primary.evidence
                if item.dimension != "granularity"
            ],
        })
    if (
        granularity_open
        and primary.outcome.granularity == "unknown"
        and "granularity" not in primary.outcome.unresolved_dimensions
    ):
        outcome = primary.outcome.model_copy(update={
            "unresolved_dimensions": list(dict.fromkeys([
                *primary.outcome.unresolved_dimensions,
                "granularity",
            ]))[:4],
        })
        return primary.model_copy(update={"outcome": outcome})
    return primary
