"""Log 283: role paths, folded alternatives, stated-only downstream notes, compact card."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    AdvisoryCondition, AdvisoryRecommendation, OutcomeHypothesis, RequestedOutcome,
)
from netzoo_agent_core.interpretation.input_bindings import request_input_bindings  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
BLIND = {c["id"]: c["prompt"] for c in json.loads((ROOT / "tests/fixtures/logs/blind/blind_en.json").read_text())}


def test_a_role_name_inside_a_file_name_is_not_a_role_keyword():
    case7 = dict(request_input_bindings(BLIND["case7-en"]).values)
    assert case7 == {"expression_file": "data/blind-neutral/case-7/layer1.tsv"}
    assert dict(request_input_bindings(BLIND["case9-en"]).values) == {
        "network_file": "data/blind-neutral/case-9/bipartite.tsv"}
    assert dict(request_input_bindings("omics layers: layer2 = data/x/meth.tsv").values)["omics_layer_2"] == "data/x/meth.tsv"


def _puma_recommendation():
    outcome = RequestedOutcome(operation="explain", artifact_type="regulatory_network", granularity="unknown")
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question", confidence=0.9,
        reason="tie", capability_match_status="ambiguous", requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9)],
        hypothesis_actions=["run_panda", "run_puma", "run_lioness_panda", "run_lioness_puma", "run_otter", "run_giraffe"],
        advisory_recommendation=AdvisoryRecommendation(action="run_puma", conditions=[
            AdvisoryCondition(axis="regulator_class", value="mirna", text_span="short non-coding molecule")]),
        clarification_question="Should I use PUMA, or does another listed option fit your study better?",
    )


