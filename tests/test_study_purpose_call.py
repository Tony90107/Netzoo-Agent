"""Log 355: the study-purpose call -- a model proposes, deterministic rules verify.

The provider is a fake; the proposals are shaped like Log 354's recorded ones,
including the failure the verification exists for: a request's goal sentence
quoted for a conclusion it does not state.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from langchain_core.messages import AIMessage  # noqa: E402
from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.interpretation.study_purpose_notes import purpose_from_state  # noqa: E402

TASK = ("Twenty-two adults each did two weeks on a high-salt and two weeks on a low-salt diet, in random order, "
        "with whole-blood RNA-seq after each; expression only. We want to find the participants whose "
        "co-expression networks shift most between diets.")


class Adapter:
    def __init__(self, reply):
        self.reply = reply

    def invoke(self, _messages):
        if isinstance(self.reply, BaseException):
            raise self.reply
        return {"parsed": self.reply, "raw": AIMessage(content=""), "parsing_error": None}


class Provider:
    def __init__(self, reply):
        self.reply = reply
        self.options = []

    def with_structured_output(self, schema, **options):
        self.options.append((schema, options))
        return Adapter(self.reply)


def _context(reply):
    events = []
    context = SimpleNamespace(
        study_purpose_llm=Provider(reply), semantic_model_name="offline", router_max_tokens=2000,
        task_token_budget=100000, price_catalog=None,
        recorder=SimpleNamespace(append=lambda run, name, node, data: events.append((name, data))),
    )
    return context, events


# -- verification ----------------------------------------------------------------------


# -- the call ---------------------------------------------------------------------------


def test_a_verified_empty_reading_is_not_replaced_by_the_words():
    # The model is primary: when it states nothing, the words do not add a reading back.
    state = {"study_purpose": {"source": "model", "design": None, "design_quote": "", "claims": []}}
    assert purpose_from_state(state, "We want to show that the drug causes it.").claims == ()
    assert purpose_from_state({}, "We want to show that the drug causes it.").claim == "causal"




# -- b' (Log 357) -------------------------------------------------------------------------


# -- b'' (Log 359) ------------------------------------------------------------------------


# -- Log 361: technical terms veto only what they pair or group ------------------------------


# -- Logs 365-368: workflows with one result for all the samples ------------------------------
# Recorded decisions from earlier live rounds (already read), so only the reply layer is under test.

LIVE = ROOT / "tests" / "fixtures" / "logs" / "purpose-contract-2026-10-04" / "live"
POOLED = ("With one sample per individual (per time point), that says nothing about a single individual; "
          "a result for one individual needs many samples from that individual.")


def _recorded(tag, key, purpose=None):
    from langchain_core.messages import HumanMessage
    from netzoo_agent_core.cli.follow_up import build_next_turn_prompt
    from netzoo_agent_core.contracts import WorkflowPlan
    from netzoo_agent_core.graph import response
    from netzoo_agent_core.reply_cards.builder import build_reply_card
    from test_reply_cards import POLICY
    import ast
    import json

    item = json.loads((LIVE / f"{tag}-decisions.json").read_text())[key]
    traced = item["study_purpose"]
    traced = purpose or (ast.literal_eval(traced) if isinstance(traced, str) else traced)
    decision = TaskDecision.model_validate(item["decision"])
    plan = WorkflowPlan(workflow="NO-TOOL", objective=item["prompt"][:200], decision=decision.model_dump(),
                        status="respond_only")
    state = {"decision": decision.model_dump(), "plan": plan.model_dump(), "tool_results": [], "evaluation": None,
             "messages": [HumanMessage(content=item["prompt"])], "study_purpose": traced}
    out = response.respond(SimpleNamespace(project_policy=POLICY), state)
    result = {**state, "messages": [*state["messages"], out["messages"][-1]], "reply_kind": out["reply_kind"]}
    card = build_reply_card(result, build_next_turn_prompt(result), POLICY, task=item["prompt"])
    return out["messages"][-1].content, card


def _without_one_result(monkeypatch):
    from netzoo_agent_core.interpretation import study_purpose_notes
    from workflow_registry import CLAIM_SUPPORT

    monkeypatch.setattr(study_purpose_notes, "CLAIM_SUPPORT", {
        key: cell for key, cell in CLAIM_SUPPORT.items()
        if cell.level != "one_result" and key[0] not in {"run_dragon", "run_lioness_dragon"}})










def test_a_cohort_question_keeps_the_one_result_workflows_silent():
    text, card = _recorded("s7", "cand-T1-1", purpose={
        "source": "model", "design": "groups", "design_quote": "x",
        "claims": [["group_difference", "we just want to see whose marrow networks stand out most."]]})
    assert POOLED not in text and "one result for all the samples" not in text
    assert not any("one result for all the samples" in point for point in card.points)




