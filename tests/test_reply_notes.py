"""Log 188: a tie's reply says what was assumed, and what a read folder holds."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)

TIE = ["run_panda", "run_otter", "run_giraffe"]


def _decision(artifact_source: str = "inferred", **update) -> TaskDecision:
    outcome = RequestedOutcome(operation="infer", artifact_type="regulatory_network",
                               granularity="aggregate", regulator_types=["tf"],
                               target_types=["gene"], input_artifacts=["expression_matrix"])
    evidence = [OutcomeEvidence(
        dimension="artifact_type", value="regulatory_network", source=artifact_source,
        text_span="regulatory network" if artifact_source == "explicit" else None, rationale="t",
    )]
    fields = dict(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=1.0, reason="guidance", requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9, evidence=evidence)],
        hypothesis_actions=list(TIE), capability_match_status="ambiguous",
        clarification_question="Is memory or runtime a concern?",
    )
    fields.update(update)
    return TaskDecision(**fields)


