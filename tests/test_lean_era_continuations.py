"""End to end, without a model: each kind of continuation the user makes after a lean-era turn reaches the graph as
typed state and is planned by code (architecture repair stage 2, 2026-11-30).

The real ConversationMachine runs every turn; only the graph is faked for the turn the user answers, and the next
turn's invocation -- what the machine hands the graph -- is then run through the real classify node with a lean client
that fails the test if called. Covered: "continue" to the preparation step a chain offers next (ChainNext), a workflow
picked from a lean answer's card with the input files the request named by their words (WorkflowContinuation.carried),
and a complete input bundle picked in the wizard (InputConfirmation). Before stage 2, each of these was marker text
(CHAIN_NEXT, PREVIOUS_ACTION, CARRIED_DISCOVERED_FIELD, SELECTED_FIELD) that code read back from the turn's words.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core import session as session_module  # noqa: E402
from netzoo_agent_core import settings  # noqa: E402
from netzoo_agent_core.cli.reply_resolution import ContextualReplyResolver  # noqa: E402
from netzoo_agent_core.contracts import (  # noqa: E402
    AIMessage, HumanMessage, InputEvidence, LLMUsage, PlanEvaluationResult, TaskDecision, WorkflowPlan,
)
from netzoo_agent_core.contracts.core_decision import CoreDecision  # noqa: E402
from netzoo_agent_core.engine import ConversationMachine, Turn  # noqa: E402
from netzoo_agent_core.graph.routing_planning import classify_task  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.runtime import configure_runtime  # noqa: E402

from test_cli_lifecycle import _fake_cli_runtime  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()


class NoModel:
    def __getattr__(self, name):
        raise AssertionError("a continuation is planned by code; no model reads it")


@pytest.fixture(autouse=True)
def _planning_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(session_module, "SESSION_ROOT", tmp_path / "sessions")
    previous = {name: getattr(settings, name) for name in ("EXECUTE_TOOLS", "TEST_DATA_MODE", "PRESENTATION_MODE")}
    configure_runtime(EXECUTE_TOOLS=False, TEST_DATA_MODE=False, PRESENTATION_MODE="state_machine")
    yield
    configure_runtime(**previous)


def _machine(results, resolver=None):
    runtime = _fake_cli_runtime(invoke_error=[*results, RuntimeError("captured")], reply_resolver=resolver)
    runtime.project_policy = POLICY
    machine = ConversationMachine(SimpleNamespace(task=None, keep_session=False), runtime)
    machine.next_action()
    return runtime, machine


def _run(machine):
    while isinstance(machine.next_action(), Turn):
        machine.run_turn()


def _next_invocation(runtime, machine, answer: str) -> dict:
    """What the machine hands the graph for the turn `answer` starts (the faked graph raises on it)."""
    machine.submit(answer)
    assert isinstance(machine.next_action(), Turn)
    machine.run_turn()
    return runtime.invoke_graph_turn_func.call_args_list[-1].args[1]


def _classified(invocation: dict) -> TaskDecision:
    context = SimpleNamespace(lean_client=NoModel(), router_model_name="m", recorder=None, lean_retry_seconds=0,
                              project_policy=POLICY, task_token_budget=100_000)
    return TaskDecision.model_validate(classify_task(context, dict(invocation))["decision"])


def _finished(decision: TaskDecision, workflow: str, request: str) -> dict:
    plan = WorkflowPlan(workflow=workflow, objective=request, status="ready", decision=decision.model_dump())
    return {"messages": [HumanMessage(content=request), AIMessage(content=f"{workflow} finished.")],
            "plan": plan.model_dump(), "reply_kind": "execution",
            "tool_results": [{"action": decision.action, "status": "success", "summary": "ok"}],
            "evaluation": {"status": "completed", "reason": "done"},
            "plan_evaluation": PlanEvaluationResult(status="approved", score=100, summary="ok").model_dump(),
            "token_usage": LLMUsage().model_dump()}


def test_continue_to_a_chains_preparation_step_plans_it_from_typed_state(tmp_path):
    request = "Normalize data/x/counts.tsv with SNAIL, then build human priors with SPONGE, then LIONESS networks."
    snail = TaskDecision(action="normalize_expression", in_scope=True, should_execute=True, confidence=1.0, reason="r",
                         normalization_method="snail", expression_file="data/x/counts.tsv",
                         output_file=str(tmp_path / "n.tsv"), then_action="build_priors",
                         later_actions=["run_lioness_panda"], chain_step=1)
    resolver = ContextualReplyResolver(NoModel(), model_name="m", task_token_budget=100_000)
    runtime, machine = _machine([_finished(snail, "NORMALIZE-EXPRESSION", request)], resolver)
    machine.submit(request)
    _run(machine)
    invocation = _next_invocation(runtime, machine, "continue")
    words = invocation["messages"][-1].content
    assert "CHAIN_NEXT" not in words and "NEXT_ACTION" not in words and "CHAIN_STEP" not in words
    assert invocation["chain_next"]["action"] == "build_priors"
    assert invocation["chain_next"]["later"] == ["run_lioness_panda"] and invocation["chain_next"]["step"] == 2
    decision = _classified(invocation)
    assert decision.action == "build_priors" and decision.then_action == "run_lioness_panda"
    assert decision.chain_step == 2 and "R18: chain step accepted" in decision.core.evidence["lean"]["rules"]


def test_the_same_words_typed_without_the_chain_state_are_read_by_the_model():
    # Words alone plan nothing by code: the lean decider is asked (here it cannot answer, so nothing is chosen).
    words = "Continue with the SPONGE-PRIORS step of the request. Then LIONESS-PANDA."
    decision = _classified({"messages": [HumanMessage(content=words)], "run_id": "r"})
    assert decision.action == "no_tool" and decision.core.kind == "UNCHECKED"


def test_a_workflow_picked_from_a_lean_answer_carries_the_files_the_request_named(tmp_path):
    request = ("I have LIONESS-PANDA networks in /data/porc/lioness_panda_network.txt. Which pathways in "
               "/data/porc/pathways.gmt vary most across patients?")
    core = CoreDecision(kind="EXPLAIN", basis="lean", workflows=["PORCUPINE"],
                        evidence={"lean": {"reply": "PORCUPINE scores pathway variation across samples."}})
    explain = TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=1.0,
                           intent_type="answer_question", reason="Lean.", core=core)
    plan = WorkflowPlan(workflow="NO-TOOL", objective=request, decision=explain.model_dump(), status="respond_only")
    from netzoo_agent_core.graph import response as response_module

    state = {"decision": explain.model_dump(), "plan": plan.model_dump(), "messages": [HumanMessage(content=request)],
             "tool_results": [], "evaluation": None}
    out = response_module.respond(SimpleNamespace(project_policy=POLICY), state)
    result = {**state, "messages": [HumanMessage(content=request), out["messages"][-1]],
              "reply_kind": out["reply_kind"], "token_usage": LLMUsage().model_dump()}
    runtime, machine = _machine([result])
    machine.submit(request)
    _run(machine)
    assert machine.state.reply_card["choices"]["options"][0]["label"] == "Plan PORCUPINE"
    invocation = _next_invocation(runtime, machine, "1")
    words = invocation["messages"][-1].content
    assert words.startswith("Continue with the PORCUPINE workflow.") and "PREVIOUS_ACTION" not in words
    assert "CARRIED_DISCOVERED_FIELD" not in words
    continuation = invocation["workflow_continuation"]
    assert continuation["action"] == "run_porcupine"
    assert set(continuation["carried"]) == {"network_file", "pathway_file"}  # found by their words: to confirm
    decision = _classified(invocation)
    assert decision.action == "run_porcupine" and decision.core.kind == "DO"


def test_a_complete_bundle_picked_in_the_wizard_reaches_the_graph_as_an_input_choice(tmp_path):
    decision = TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1.0, reason="r")
    first, second = tmp_path / "a", tmp_path / "b"
    evidence = [InputEvidence(field=field, status="missing", reason="two complete bundles",
                              candidates=[str(first / f"{field}.tsv"), str(second / f"{field}.tsv")])
                for field in ("expression_file", "motif_file", "ppi_file")]
    from netzoo_agent_core.contracts.planning import InputBundleOption

    bundles = [InputBundleOption(bundle_id=f"directory:{folder}", directory=str(folder),
                                 inputs={field: str(folder / f"{field}.tsv")
                                         for field in ("expression_file", "motif_file", "ppi_file")})
               for folder in (first, second)]
    plan = WorkflowPlan(workflow="PANDA", objective="Run PANDA on my data", decision=decision.model_dump(),
                        evidence=evidence, missing_inputs=["expression_file", "motif_file", "ppi_file"],
                        status="needs_input", input_bundle_options=bundles, question="Choose a bundle.")
    result = {"messages": [HumanMessage(content="Run PANDA on my data"), AIMessage(content="Choose a bundle.")],
              "plan": plan.model_dump(), "reply_kind": "needs_input", "tool_results": [], "evaluation": None,
              "token_usage": LLMUsage().model_dump()}
    runtime, machine = _machine([result])
    machine.submit("Run PANDA on my data")
    _run(machine)
    invocation = _next_invocation(runtime, machine, "2")
    words = invocation["messages"][-1].content
    assert "SELECTED_FIELD" not in words and "PREVIOUS_ACTION" not in words
    choice = invocation["input_confirmation"]
    assert choice["inputs"] == {field: str(second / f"{field}.tsv") for field in ("expression_file", "motif_file",
                                                                                   "ppi_file")}
    assert _classified(invocation).action == "run_panda"


def test_a_partial_plan_waiting_on_inputs_names_the_part_not_done():
    """Live 2026-12-06 (MCP, C3): R20 planned PORCUPINE and dropped "compute each TF's outdegree", but the turn waited
    on inputs, so only the question was shown and the dropped part was never named."""
    from netzoo_agent_core.contracts.core_decision import DeclinedPart

    line = "\"compute each TF's outdegree per sample\" -- I couldn't match this to a result."
    core = CoreDecision(kind="DO", partial=True, basis="lean", workflows=["PORCUPINE"],
                        declined=[DeclinedPart(quote="compute each TF's outdegree per sample", line=line)])
    decision = TaskDecision(action="run_porcupine", in_scope=True, should_execute=True, confidence=1.0, reason="r",
                            core=core)
    plan = WorkflowPlan(workflow="PORCUPINE", objective="o", decision=decision.model_dump(), status="needs_input",
                        missing_inputs=["network_file"], question="Which network file?")
    result = {"messages": [HumanMessage(content="o"), AIMessage(content="Which network file?")],
              "plan": plan.model_dump(), "decision": decision.model_dump(), "reply_kind": "needs_input",
              "tool_results": [], "evaluation": None, "token_usage": LLMUsage().model_dump()}
    _, machine = _machine([result])
    machine.submit("o")
    assert isinstance(machine.next_action(), Turn)
    notices = [event.text for event in machine.run_turn() if event.kind == "notice"]
    assert any(text.startswith("This plan covers part of your request. Not done:\n- ") and line in text
               for text in notices)
