"""Log 269 (user decision): a functional description may point to miRNA methods.

"Short non-coding molecules degrade the products post-transcription" never
names miRNA, so the regulator scope stays unresolved and the tie mixes TF-only
and TF/miRNA methods. A registered study condition lets the model claim it with
a verbatim quote; the result is an advisory PUMA recommendation the user must
confirm, never a typed regulator fact.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import OutcomeHypothesis, RequestedOutcome  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
TIE = ["run_panda", "run_puma", "run_lioness_panda", "run_lioness_puma", "run_otter", "run_giraffe"]
TASK = ("Another type of 'short non-coding molecule' directly degraded the products post-transcription. "
        "Do you have a tool specifically for this class of molecules?")
QUOTE = "another type of 'short non-coding molecule' directly degraded the products post-transcription"


# -- Log 271: an offered condition id written as a philosophy --------------

def _tie_decision():
    outcome = RequestedOutcome(operation="explain", artifact_type="regulatory_network", granularity="unknown")
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question", confidence=0.9,
        reason="tie", capability_match_status="ambiguous", hypothesis_actions=list(TIE), requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9)],
    )


def _misplaced(quote, philosophy=("regulator_class:mirna",)):
    # The recorded Log 270 shape: the condition id in requested_philosophy, claims empty.
    return {"requested_philosophy": list(philosophy), "requirement_quote": quote,
            "capability_gap": None, "preference": None, "claims": []}


