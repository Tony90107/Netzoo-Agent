"""Log 136: `sample` as the granularity axis and settled clarification dimensions."""

from __future__ import annotations

import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.contracts import (  # noqa: E402
    RequestedOutcome,
)
from workflow_registry import OUTPUT_CAPABILITIES  # noqa: E402

def _per_patient_coexpression(**update) -> RequestedOutcome:
    fields = dict(
        operation="infer",
        input_artifacts=["expression_matrix"],
        artifact_type="coexpression_network",
        entity_types=["gene", "sample"],
        granularity="sample_specific",
    )
    fields.update(update)
    return RequestedOutcome(**fields)


def test_sample_axis_premise_no_capability_uses_sample_as_a_node_type_per_sample():
    """The axis rule is only sound while no sample-specific capability treats
    `sample` as a genuine node type of its result. If one is added, this rule
    would wrongly admit requests for it; revisit Log 136 before relaxing this."""
    offenders = [
        action
        for action, capability in OUTPUT_CAPABILITIES.items()
        if "sample_specific" in capability.granularities
        and "sample" in capability.entity_types
    ]

    assert offenders == [], (
        "A sample-specific capability declares `sample` as a node entity; the "
        "Log 136 granularity-axis rule in _supported_entities no longer holds."
    )


# Log 172: on an axis artifact, `sample` is the axis at any granularity.


