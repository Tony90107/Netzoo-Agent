"""Registry-wide typed routing contracts; raw-model accuracy is tested separately."""

import json
from pathlib import Path
import sys


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    MethodCapabilityGap, RequestedOutcome,
)
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
CASES = json.loads((ROOT / "tests/fixtures/manual_tests/all_workflow_routing_2026_09_28/cases.json").read_text())
SCIENTIFIC = [item for item in CASES if item.get("expected_artifact")]
METHODS = {
    "run_bonobo": ["bayesian"], "run_cobra": ["covariate_association"],
    "run_condor": ["bipartite_community_detection"], "run_dragon": ["partial_correlation"],
    "run_giraffe": ["biologically_informed_matrix_factorization"],
    "run_lioness_coexpression": ["leave_one_out_network_inference"],
    "run_lioness_panda": ["leave_one_out_network_inference", "message_passing"],
    "run_lioness_puma": ["leave_one_out_network_inference", "message_passing"],
    "run_otter": ["relaxed_graph_matching"], "run_panda": ["message_passing"],
    "run_puma": ["message_passing"], "run_sambar": ["somatic_mutation", "pathway_scores"],
    "run_lioness_dragon": ["leave_one_out_network_inference", "partial_correlation"],
    "run_porcupine": ["pathway_heterogeneity"],
    "run_scorpion": ["single_cell"],
}


def test_every_registered_workflow_has_bilingual_unnamed_method_cases():
    assert set(METHODS) == set(POLICY.workflows)
    for action, spec in POLICY.workflows.items():
        rows = [r for r in CASES if r.get("expected_action") == action and r.get("expected_artifact")]
        assert {r["language"] for r in rows} == {"en", "zh"}
        for row in rows:
            assert spec.workflow.casefold() not in row["prompt"].casefold()


def gap_decision():
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=.9,
                        reason="Required prior-uncertainty philosophy is unavailable", intent_type="answer_question",
                        capability_match_status="ambiguous",
                        requested_outcome=RequestedOutcome(operation="explain", artifact_type="regulatory_network",
                                                           granularity="unknown"),
                        hypothesis_actions=["run_panda", "run_puma", "run_lioness_panda",
                                            "run_lioness_puma", "run_otter", "run_giraffe"],
                        advisory_capability_gap=MethodCapabilityGap(selection_tags=["bayesian"],
                          text_spans=["以機率量化先驗可靠度"], rationale="No qualified workflow estimates posterior motif reliability."),
                        clarification_question="Would you accept a different modeling philosophy, or do you need probabilistic prior reliability?")


