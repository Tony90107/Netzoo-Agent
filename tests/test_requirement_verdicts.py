"""Log 403: every part of a reply reads the capability check's verdict on that part, and a turn the
check confirmed nothing for never presents a workflow as the answer.

heldout10 SC1 ("a network for each patient and a test of which edges differ with
the time point"): the check said the test is LIONESS-PANDA's output plus a step
outside NetZoo, while the per-reading reply and its card said no registered
workflow produces it. The three recorded decisions are replayed here as they were
stored; nothing calls a model.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.cli.follow_up import build_next_turn_prompt  # noqa: E402
from netzoo_agent_core.contracts import HumanMessage, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement  # noqa: E402
from netzoo_agent_core.graph.response import respond  # noqa: E402
from netzoo_agent_core.reply_cards import build_reply_card  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
SC1 = json.loads((ROOT / "tests" / "log403_sc1_decisions.json").read_text())
LIVE_C10 = json.loads((ROOT / "tests" / "partial_tie_c10_decision.json").read_text())


def _replay(task: str, decision: TaskDecision):
    plan = WorkflowPlan(workflow="NO-TOOL", objective=task, decision=decision.model_dump(), status="respond_only")
    state = {"decision": decision.model_dump(), "plan": plan.model_dump(), "messages": [HumanMessage(content=task)],
             "tool_results": [], "evaluation": None}
    out = respond(SimpleNamespace(project_policy=POLICY), state)
    result = {**state, "messages": [HumanMessage(content=task), out["messages"][-1]], "reply_kind": out["reply_kind"]}
    card = build_reply_card(result, build_next_turn_prompt(result), POLICY, task=task)
    return str(out["messages"][-1].content), out["reply_kind"], card








TASK = "We want a network for each patient and a test of which edges differ with the time point."


def _check(status: str, delivered=("lioness_panda.association_tests",), **extra) -> CapabilityCheck:
    return CapabilityCheck(requirements=[
        CheckedRequirement(quote="a test of which edges differ with the time point", kind="result", status=status,
                           delivered_by=list(delivered) if status != "not_available" else []),
    ], **extra)


# -- Log 403, plan item 6: a turn whose check confirmed nothing --------------------------------

SPLICING = ("We have isoform-level quantifications from 80 brain samples. We want to find which splicing "
            "factors control inclusion of each alternative exon.")


def _exact_panda():
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="r",
                        capability_match_status="exact", matched_actions=["run_panda"])


def _next_prompt_and_selected_task(task, decision, card):
    from netzoo_agent_core.cli.follow_up import build_follow_up_context
    from netzoo_agent_core.engine.machine import ConversationMachine

    plan = WorkflowPlan(workflow="NO-TOOL", objective=task, decision=decision.model_dump(), status="respond_only")
    result = {"plan": plan.model_dump(), "tool_results": [], "evaluation": None}
    prompt = build_next_turn_prompt(result)
    context = build_follow_up_context(result, prompt, task)
    state = SimpleNamespace(reply_card=card.model_dump(), next_prompt=prompt, follow_up_context=context)
    machine = SimpleNamespace(state=state, _accept_task=lambda value: value)
    selected = ConversationMachine._submit_option(machine, card.choices.options[0].model_dump())
    return prompt, selected




# -- Log 403, plan items 2, 3 and 5: what a question asks for, result forms, part answers --------

PLAIN = {"scale": "unstated", "omics_layers": 0, "data_unit": "not_stated", "regulator_kinds": [],
         "needs_sign": False, "input_network": "none", "group_membership": "not_about_groups",
         "time_model": "not_dynamic", "spatial": "not_spatial", "asked_as": "request"}


SPOTS = "Is there a method that builds a regulatory network for each spot, smoothed over its neighbouring spots?"


# -- Log 403, part D: a reading routing left `unknown` is not a tie of every workflow -------------

FUSIONS = "We have RNA-seq from 60 sarcomas. We want to detect gene fusions and report which fusions recur."


def _unknown_tie(check=None, **fields):
    reading = {"outcome": {"operation": "unknown", "input_artifacts": ["expression_matrix"], "artifact_type": "unknown",
                           "entity_types": [], "regulator_types": [], "target_types": [], "granularity": "unknown"},
               "confidence": 0.5, "evidence": []}
    every = [action for action in POLICY.workflows if action.startswith("run_")]
    return TaskDecision.model_validate({
        "action": "no_tool", "in_scope": True, "should_execute": False, "confidence": 0.5, "reason": "r",
        "capability_match_status": "ambiguous", "hypothesis_actions": every, "outcome_hypotheses": [reading],
        "requested_outcome": reading["outcome"], "capability_check": check, **fields})


def _fusion_check(**extra):
    return CapabilityCheck(requirements=[CheckedRequirement(
        quote="detect gene fusions and report which fusions recur", kind="result", status="not_available")],
        unchecked=["one more sentence"], **extra)












