"""Architecture repair phase 4 (2026-11-30): with the lean decider on, no turn falls to the older routing path.

- 4.1 a lean call that fails is tried once more, then answered as unread (tests/test_lean_graph.py);
- 4.2 a continuation of a workflow the user picked ("/execute", "continue") is planned by code, with no model and no
  older router; one the user changed (recheck) is read by the lean decider;
- 4.3 the registry text the lean decider lists its tools from belongs to no routing path.
No model calls.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.contracts import HumanMessage, TaskDecision  # noqa: E402
from netzoo_agent_core.graph.routing_planning import classify_task  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
POLICY = ProjectPolicyLoader(ROOT).load()


class NoModel:
    def __getattr__(self, name):
        raise AssertionError("no model is called for a continued workflow")


def test_a_picked_workflow_is_planned_by_code_with_no_model():
    task = "PREVIOUS_ACTION=run_panda. Continue the recommended PANDA workflow."
    state = {"messages": [HumanMessage(content=task)], "token_usage": None,
             "workflow_continuation": {"action": "run_panda", "task": task, "parameters": {"taxon": "human"}}}
    context = SimpleNamespace(lean_client=NoModel(), router_model_name="m", project_policy=POLICY)
    result = classify_task(context, state)
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.action == "run_panda" and decision.taxon == "human" and decision.should_execute
    assert result["workflow_continuation"] is None


def test_the_words_of_the_turn_still_forbid_the_run(monkeypatch):
    task = "That is the right workflow, but do not run it."
    state = {"messages": [HumanMessage(content=task)], "token_usage": None,
             "workflow_continuation": {"action": "run_panda", "task": task, "parameters": {}}}
    context = SimpleNamespace(lean_client=NoModel(), router_model_name="m", project_policy=POLICY)
    decision = TaskDecision.model_validate(classify_task(context, state)["decision"])
    assert decision.operation_authorization is not None
    assert decision.operation_authorization.blocked_action == "run_panda"


def test_a_changed_continuation_is_read_by_the_lean_decider():
    from netzoo_agent_core.graph.continued_turns import direct_continuation

    changed = {"workflow_continuation": {"action": "run_panda", "task": "t", "parameters": {}, "recheck": True}}
    assert not direct_continuation(changed)  # classify_task hands it to the lean decider
    assert direct_continuation({"workflow_continuation": {"action": "run_panda", "task": "t", "parameters": {}}})


def test_the_registry_text_belongs_to_no_routing_path():
    from netzoo_agent_core import lean
    from netzoo_agent_core.registry_text import registry_text

    assert all(f"- {name}" in registry_text() for name in lean.tool_names())


def test_execute_carries_the_previewed_files_so_the_run_is_not_asked_again():
    """Smoke S2 (2026-11-30): /execute re-planned without the confirmation, asked for the files again, and the
    one-turn execution authority ran out on that question."""
    from netzoo_agent_core.contracts import InputEvidence, WorkflowPlan
    from netzoo_agent_core.engine import ConversationMachine
    from netzoo_agent_core.engine.state import PreviewState

    from test_cli_lifecycle import _fake_cli_runtime

    decision = TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1.0, reason="r")
    plan = WorkflowPlan(workflow="PANDA", objective="o", status="ready", decision=decision.model_dump(), evidence=[
        InputEvidence(field="expression_file", status="selected", value="data/x/expr.tsv", reason="you chose it"),
        InputEvidence(field="ppi_file", status="provided", value="data/x/ppi.tsv", reason="given"),
        InputEvidence(field="output_file", status="defaulted", value="outputs/s/panda.tsv", reason="default")])
    machine = ConversationMachine(SimpleNamespace(task=None, keep_session=False), _fake_cli_runtime(invoke_error=[]))
    machine.state.preview = PreviewState(task="Run PANDA", workflow="PANDA", plan=plan, plan_evaluation=None)
    machine.state.execution_confirmation_task = "Run PANDA"
    machine._submit_execution_confirmation("y")
    confirmation = machine.state.pending_confirmation
    assert confirmation.approved and confirmation.inputs == {"expression_file": "data/x/expr.tsv", "ppi_file": "data/x/ppi.tsv"}
    assert confirmation.selected == ["expression_file"] and confirmation.defaulted == ["output_file"]
    assert machine.state.pending_execute_once
