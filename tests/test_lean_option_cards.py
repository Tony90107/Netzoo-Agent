"""Option cards for the lean decider's answers (2026-11-30, user: offering choices to pick from matters).

A lean explanation or question about workflows offers "Plan <workflow>"; picking one continues as the user's own
choice (a typed WorkflowContinuation, planned by code, never run unasked). No model calls.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core import session as session_module  # noqa: E402
from netzoo_agent_core import settings  # noqa: E402
from netzoo_agent_core.contracts import HumanMessage, LLMUsage, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.contracts.core_decision import CoreDecision, FactQuestion  # noqa: E402
from netzoo_agent_core.engine import ConversationMachine, Turn  # noqa: E402
from netzoo_agent_core.graph import response as response_module  # noqa: E402
from netzoo_agent_core.runtime import configure_runtime  # noqa: E402

from test_cli_lifecycle import _fake_cli_runtime  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
TASK = "I have bulk RNA-seq for 40 tumours with a motif prior and a PPI file. Which network method fits?"


@pytest.fixture(autouse=True)
def _planning_mode():
    previous = {name: getattr(settings, name) for name in ("EXECUTE_TOOLS", "TEST_DATA_MODE", "PRESENTATION_MODE")}
    configure_runtime(EXECUTE_TOOLS=False, TEST_DATA_MODE=False, PRESENTATION_MODE="state_machine")
    yield
    configure_runtime(**previous)


def _lean_result(kind: str, workflows: list[str]) -> dict:
    core = CoreDecision(kind=kind, basis="lean", workflows=workflows,
                        evidence={"lean": {"reply": "PANDA builds one network; LIONESS-PANDA one per sample.",
                                           "question": "One network for the cohort, or one per tumour?"}},
                        facts=[FactQuestion(question="One network for the cohort, or one per tumour?",
                                            workflows=workflows)] if kind == "ASK" else [])
    decision = TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=1.0,
                            intent_type="answer_question", reason="Lean.", core=core,
                            # as classify_lean writes an ASK (smoke S4: the older prompt kind turned the pick into text)
                            clarification_question="One network for the cohort, or one per tumour?" if kind == "ASK"
                            else None)
    plan = WorkflowPlan(workflow="NO-TOOL", objective=TASK, decision=decision.model_dump(), status="respond_only")
    state = {"decision": decision.model_dump(), "plan": plan.model_dump(), "messages": [HumanMessage(content=TASK)],
             "tool_results": [], "evaluation": None}
    out = response_module.respond(SimpleNamespace(project_policy=POLICY), state)
    return {**state, "messages": [HumanMessage(content=TASK), out["messages"][-1]], "reply_kind": out["reply_kind"],
            "token_usage": LLMUsage().model_dump()}


def _after(result, tmp_path, monkeypatch):
    monkeypatch.setattr(session_module, "SESSION_ROOT", tmp_path / "sessions")
    runtime = _fake_cli_runtime(invoke_error=[result, RuntimeError("captured")])
    runtime.project_policy = POLICY
    machine = ConversationMachine(SimpleNamespace(task=None, keep_session=False), runtime)
    machine.next_action()
    machine.submit(TASK)
    while isinstance(action := machine.next_action(), Turn):
        machine.run_turn()
    return machine


@pytest.mark.parametrize("kind", ["EXPLAIN", "ASK"])
def test_picking_a_workflow_from_a_lean_answer_continues_it_as_the_users_choice(tmp_path, monkeypatch, kind):
    machine = _after(_lean_result(kind, ["PANDA", "LIONESS-PANDA"]), tmp_path, monkeypatch)
    options = machine.state.reply_card["choices"]["options"]
    assert [option["label"] for option in options][:2] == ["Plan PANDA", "Plan LIONESS-PANDA"]
    assert all("nothing runs until you approve" in option["description"] for option in options[:2])
    machine.submit("2")
    continuation = machine.state.pending_continuation
    assert continuation is not None and continuation.action == "run_lioness_panda"  # typed: no model reads the pick
    assert machine.state.pending_task


def test_a_question_about_a_chain_offers_no_workflow_choice(tmp_path, monkeypatch):
    machine = _after(_lean_result("ASK", ["LIONESS-PANDA", "PORCUPINE"]), tmp_path, monkeypatch)
    card = machine.state.reply_card or {}
    assert not ((card.get("choices") or {}).get("options"))


def test_a_question_between_workflows_offers_to_compare_them(tmp_path, monkeypatch):
    machine = _after(_lean_result("ASK", ["PANDA", "LIONESS-PANDA"]), tmp_path, monkeypatch)
    differ = machine.state.reply_card["choices"]["options"][-1]
    assert differ["label"] == "How do they differ?" and differ["resolution"] == "follow_up"
    assert "PANDA and LIONESS-PANDA" in differ["answer"]
