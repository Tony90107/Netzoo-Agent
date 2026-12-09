"""A request that names two methods and no result is answered by comparing those two (2026-11-16).

"What is the difference between PANDA and LIONESS-PANDA?" was read purpose_only. The choice rule only knew a choice
written with "or", so the turn fell back to listing all fourteen workflows and asking which result was wanted. The
core decision spec, section 5, already said such a request "may compare the named options, but must end by asking
the goal"; these tests hold the reply to that.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.core_decision import ClarifyNeed, CoreDecision  # noqa: E402
from netzoo_agent_core.interpretation.clarify_goal import clarify_reply, named_comparison  # noqa: E402

COMPARE = "What is the difference between PANDA and LIONESS-PANDA? I only need a simple comparison."


def _clarify(candidates, quote, question="Should the result be aggregate or sample-specific?"):
    return CoreDecision(kind="CLARIFY", basis="goal_unclear", clarify=ClarifyNeed(
        missing="result", candidates=candidates, question=question, goal_quote=quote))


def test_the_reply_compares_only_the_named_methods_then_asks():
    reply = clarify_reply(_clarify(["PANDA", "LIONESS-PANDA"], COMPARE.split("?")[0] + "?"),
                          COMPARE + " We have 40 tumour samples.")
    assert reply.startswith("How PANDA and LIONESS-PANDA differ:")
    assert "- PANDA: One weighted TF-to-gene regulatory network across all the samples given." in reply
    assert "- LIONESS-PANDA: One TF-gene network per sample, plus the aggregate network." in reply
    assert reply.count("Needs expression matrix, motif/prior and PPI network.") == 2
    assert "41 PANDA runs" in reply, "the cost note uses the request's own sample count"
    assert reply.index("differ:") < reply.index("To pick one for your study: Should the result be aggregate")
    for absent in ("I can't tell yet", "PUMA", "OTTER", "CONDOR"):
        assert absent not in reply


def test_a_broad_request_still_lists_what_the_workflows_give():
    need = _clarify(["PANDA", "PUMA", "CONDOR"], "I want to understand regulation in my tumours.",
                    question="Which of these results do you want?")
    assert named_comparison(need.clarify) == []
    assert clarify_reply(need).startswith("I can't tell yet which result you want")


def test_the_card_headline_names_the_comparison():
    from netzoo_agent_core.reply_cards.builder import _core_card

    quote = COMPARE.split("?")[0] + "?"
    core = _clarify(["PANDA", "LIONESS-PANDA"], quote)
    decision = TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="read",
                            clarification_question=core.clarify.question, core=core)
    card = _core_card("clarify_goal", decision, None, COMPARE)
    assert card.headline == "How PANDA and LIONESS-PANDA differ, and the question that picks one."


# -- methods that give the same result: told apart by how they fit it (2026-11-16) ---------------------------------


# -- the thesis packages: a bare LIONESS, and single cells against bulk (2026-11-16) -------------------------------


def test_lioness_is_left_out_when_no_single_version_fits():
    from netzoo_agent_core.interpretation.goal_evidence import compared_workflows

    assert compared_workflows("What does LIONESS do?") == []
    # miRNAs named: LIONESS-PANDA and LIONESS-PUMA both give a regulatory network like SCORPION's -- no guess.
    assert compared_workflows("SCORPION or LIONESS, with miRNAs in the prior?") == ["SCORPION"]


