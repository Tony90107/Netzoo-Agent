"""Logs 405, 409: when the confirmed check credited one workflow for every result a workflow gives and routing
made no claim or claimed only other workflows, that workflow is the match, so the understanding lines, the body
and the card say the same thing.

heldout12 b12 KP2 (6 of 6 sessions): "available from DRAGON" above "Fallback recommendation: BONOBO";
BP1: "available from CONDOR" above "Semantic routing output failed validation, so no workflow was
selected". Replayed from the stored decisions; nothing calls a model.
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
RECORDED = json.loads((ROOT / "tests" / "log405_decisions.json").read_text())["decisions"]


def _replay(task: str, decision: TaskDecision):
    plan = WorkflowPlan(workflow="NO-TOOL", objective=task, decision=decision.model_dump(), status="respond_only")
    state = {"decision": decision.model_dump(), "plan": plan.model_dump(), "messages": [HumanMessage(content=task)],
             "tool_results": [], "evaluation": None}
    out = respond(SimpleNamespace(project_policy=POLICY), state)
    result = {**state, "messages": [HumanMessage(content=task), out["messages"][-1]], "reply_kind": out["reply_kind"]}
    return str(out["messages"][-1].content), build_reply_card(result, build_next_turn_prompt(result), POLICY, task=task)


def _check(*results, **extra) -> CapabilityCheck:
    return CapabilityCheck(requirements=[CheckedRequirement(quote=quote, kind="result", status=status,
                                                            delivered_by=list(keys)) for quote, status, keys in results],
                           **extra)


def _decision(check, **extra) -> TaskDecision:
    return TaskDecision.model_validate({"action": "no_tool", "in_scope": True, "should_execute": False,
                                        "confidence": 0.5, "reason": "r", "capability_match_status": "fallback",
                                        "match_basis": "partial_evidence", "matched_actions": ["run_bonobo"],
                                        "capability_check": check.model_dump(), **extra})


DRAGON_BOTH = (("a network linking the layers", "available", ["dragon.two_layer_network"]),
               ("a p-value for each edge", "available", ["dragon.edge_pvalues"]))


PANDA_ONLY = _check(("one TF-gene network", "available", ["panda.tf_gene_network"]))


