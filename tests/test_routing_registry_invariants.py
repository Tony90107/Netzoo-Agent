"""Registry-derived invariants: new workflows inherit these tests automatically.

These check deterministic contracts, not natural-language model performance.
No graph engine, provider credentials, scientific packages or Docker required.
"""
from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import RequestedOutcome  # noqa: E402
from workflow_registry import OUTPUT_CAPABILITIES  # noqa: E402
from netzoo_agent_core.contracts.artifact_semantics import ARTIFACT_SEMANTICS  # noqa: E402


def requested(capability, input_artifact):
    granularity = next(value for value in ("sample_specific", "aggregate", "not_applicable")
                       if value in capability.granularities)
    return RequestedOutcome(
        operation=capability.operation, input_artifacts=[input_artifact],
        artifact_type=capability.artifact_type, entity_types=sorted(capability.entity_types & (
            ARTIFACT_SEMANTICS[capability.artifact_type].entities or capability.entity_types
        )),
        regulator_types=sorted(capability.regulator_types),
        target_types=sorted(capability.target_types), granularity=granularity,
    )


def test_every_registered_workflow_has_a_testable_input_and_output_contract():
    for action, capability in OUTPUT_CAPABILITIES.items():
        assert capability.input_artifacts, action
        assert capability.granularities, action
        assert not capability.input_artifacts & capability.incompatible_input_artifacts, action
        assert capability.artifact_type != "unknown", action
