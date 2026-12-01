from __future__ import annotations

import sys
from pathlib import Path



SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.contracts import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)


def outcome(**updates) -> RequestedOutcome:
    values = {
        "operation": "infer",
        "artifact_type": "regulatory_network",
        "entity_types": ["mirna", "gene"],
        "display_entities": ["miRNA", "gene"],
        "regulator_types": ["mirna"],
        "target_types": ["gene"],
        "granularity": "sample_specific",
        "unresolved_dimensions": [],
    }
    values.update(updates)
    return RequestedOutcome(**values)


def advisory_hypothesis(
    requested: RequestedOutcome,
    *evidence: OutcomeEvidence,
    assumptions: list[str] | None = None,
) -> OutcomeHypothesis:
    return OutcomeHypothesis(
        outcome=requested,
        confidence=0.9,
        evidence=list(evidence),
        assumptions=assumptions or ["One outcome dimension remains unconfirmed."],
    )


