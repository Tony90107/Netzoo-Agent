"""Log 194: a one-candidate tie with no routing question still gets a deterministic reply."""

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
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()


def _tie(actions, question=None, **outcome) -> TaskDecision:
    fields = dict(operation="infer", artifact_type="community_assignment", granularity="aggregate")
    fields.update(outcome)
    requested = RequestedOutcome(**fields)
    evidence = [OutcomeEvidence(
        dimension="artifact_type", value=requested.artifact_type, source="inferred", rationale="t",
    )]
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=0.9, reason="guidance", requested_outcome=requested,
        outcome_hypotheses=[OutcomeHypothesis(outcome=requested, confidence=0.9, evidence=evidence)],
        hypothesis_actions=list(actions), capability_match_status="ambiguous",
        clarification_question=question,
    )


