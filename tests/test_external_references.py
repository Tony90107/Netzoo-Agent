"""Log 267 (item 1, user decision): published methods this agent cannot run.

A capability-gap reply may name them for the missing principle and result.
They are never candidates, recommendations or prompt inputs.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from workflow_registry import EXTERNAL_REFERENCES, OUTPUT_CAPABILITIES, SELECTION_TAG_GLOSSARY  # noqa: E402
from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import MethodCapabilityGap, RequestedOutcome  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()


def _gap(tags, artifact):
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=0.9, reason="gap", capability_match_status="ambiguous",
        hypothesis_actions=["run_panda", "run_otter"],
        requested_outcome=RequestedOutcome(operation="explain", artifact_type=artifact, granularity="unknown"),
        advisory_capability_gap=MethodCapabilityGap(selection_tags=tags, text_spans=["x"], rationale="No qualified workflow."),
    )


def test_entries_use_the_registry_vocabulary_and_cite_a_source():
    names = {spec.workflow for spec in POLICY.workflows.values()}
    for ref in EXTERNAL_REFERENCES:
        assert ref.selection_tags <= set(SELECTION_TAG_GLOSSARY), ref.name
        assert ref.name not in names and ref.source.strip() and ref.availability.strip()
    assert not {ref.name for ref in EXTERNAL_REFERENCES} & set(OUTPUT_CAPABILITIES)


