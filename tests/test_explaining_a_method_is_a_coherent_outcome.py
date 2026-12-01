"""A conceptual question had no legal shape in the outcome contract.

Observed live on "Explain the difference between PANDA and PUMA. Do not run
anything.": the interpreter returned `request_mode=guidance`,
`operation=explain` grounded on an explicit span, `artifact_type=unknown` and
`granularity=not_applicable` — which is what both field descriptions ask for.
`inconsistent_not_applicable_outcome` rejected it twice and the turn ended in
`semantic_interpreter_failed`, selecting no workflow.

The only shape that passed was `operation=unknown` with no evidence at all, so
the contract's own rules could only be satisfied by discarding a correct,
explicitly grounded reading. The research log measured this issue at 28
occurrences and a 0% pass rate.

These tests pin the two halves: `explain` is coherent with a not-applicable
outcome, and the rule still fires on the contradictions it exists for.
"""

from __future__ import annotations

import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)

TASK = "Explain the difference between PANDA and PUMA. Do not run anything."
SPAN = "Explain the difference between PANDA and PUMA."
ISSUE = "hypothesis[0].inconsistent_not_applicable_outcome"


def _hypothesis(outcome: RequestedOutcome, evidence=()) -> OutcomeHypothesis:
    return OutcomeHypothesis(
        confidence=1.0, evidence=list(evidence), outcome=outcome
    )


def _explain_evidence() -> OutcomeEvidence:
    return OutcomeEvidence(
        dimension="operation",
        source="explicit",
        value="explain",
        text_span=SPAN,
        rationale="The user asks for an explanation of two methods.",
    )


