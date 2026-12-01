"""Log 259: quoted study facts > folder contents > a bare model preference.

Blind case 10 ("All I have is this expression matrix, <path>. Build me a
network") received a PANDA recommendation from the condition call's free
preference alone: its only quote was the generic request and its rationale
said the user already had PANDA's inputs, but PANDA also needs a motif and a
PPI prior. That preference also pre-empted the content check of the named
folder, whose discovery note the case requires. A preference whose workflow
needs inputs the request has not established now yields to a named folder,
and otherwise states the missing inputs.

The same log restores, at the user's request, the note that names a
registered method sharing a required philosophy but estimating another result.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts.outcomes import OutcomeHypothesis, RequestedOutcome  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from test_condition_recommender import _decision  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
NAMED = "All I have is this expression matrix, data/blind-tests/case-1/expression.tsv. Build me a network."
UNNAMED = "All I have is an expression matrix. Build me a network."
TIE = ["run_panda", "run_puma", "run_otter", "run_giraffe"]


def _network_decision():
    outcome = RequestedOutcome(operation="infer", input_artifacts=["expression_matrix"],
                               artifact_type="regulatory_network", granularity="aggregate")
    return _decision(requested_outcome=outcome, hypothesis_actions=list(TIE),
                     outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=.9)])


def _panda_preference(task_quote):
    return {"claims": [], "preference": {
        "action": "run_panda", "selection_tags": ["message_passing"], "text_spans": [task_quote],
        "rationale": "PANDA needs only the expression file, which you have.", "assumptions": [],
    }}


def _events(store, run_id):
    return [event.event_type for event in store.read_events(run_id)]


