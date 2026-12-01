"""Log 261: a tie is explained by what separates its candidates, for every workflow.

The spec sheet printed every registered field of every candidate. The user
asked for method notes only where they matter; a post-transcriptional
degradation question should point at PUMA's miRNA design, not repeat six
mathematical interpretations.
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from workflow_registry import OUTPUT_CAPABILITIES  # noqa: E402
from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import RequestedOutcome  # noqa: E402
from netzoo_agent_core.interpretation.method_philosophy import method_philosophies_for  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
SHEET_LABELS = ("Registered purpose", "Method premise", "Mathematical interpretation", "Declared output")


def _tie(actions, artifact="regulatory_network", question="Which fits your study?", **outcome):
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=0.9, reason="tie", capability_match_status="ambiguous",
        hypothesis_actions=list(actions), clarification_question=question,
        requested_outcome=RequestedOutcome(operation="explain", artifact_type=artifact,
                                           granularity="unknown", **outcome),
    )


def _same_result_ties():
    by_artifact = {}
    for action, cap in OUTPUT_CAPABILITIES.items():
        for artifact in {cap.artifact_type} | set(cap.produced_artifacts):
            by_artifact.setdefault(artifact, []).append(action)
    for artifact, actions in sorted(by_artifact.items()):
        for size in range(2, len(actions) + 1):
            for combo in itertools.combinations(sorted(actions), size):
                yield artifact, combo


def test_the_puma_note_states_what_the_code_does_not_do():
    (note,) = [n for n in method_philosophies_for(["mirna_regulation"])]
    assert "miRNA's own expression is not used" in note
    assert "anti-correlation receives no special weight for repression" in note


