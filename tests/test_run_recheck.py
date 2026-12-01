"""M2 B (2026-10-14): a message that changes the run a turn planned or held is that run, checked again.

a24b K02: after "Can you run DRAGON on our liver proteomics and phosphoproteomics tables?" started the input wizard,
"I just checked: the phospho data come from a different set of 25 mice than the proteomics." continued it as a wizard
answer and the run kept its approval. K09: after the GPU run was held, "Never mind the GPU - CPU is fine, just use
single precision." was answered as guidance and no run was planned. K06: the lambdas the check verified never reached
the run's controls.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.cli.reply_resolution import ReplyResolutionResult  # noqa: E402
from netzoo_agent_core.contracts import (  # noqa: E402
    AIMessage, ContextualReplyResolution, HumanMessage, LLMUsage, TaskDecision, WorkflowPlan,
)
from netzoo_agent_core.contracts.capability_check import RunVerdict  # noqa: E402
from netzoo_agent_core.engine.machine import ConversationMachine, Turn  # noqa: E402
from netzoo_agent_core.engine.recheck import _is_question, _wizard_answer, recheck_task  # noqa: E402

K02_GOAL = "Can you run DRAGON on our liver proteomics and phosphoproteomics tables?"
K02_REPLY = "I just checked: the phospho data come from a different set of 25 mice than the proteomics."
K09_GOAL = "Run OTTER on the GPU for our 120 samples; motif prior, PPI and expression are attached."
K09_REPLY = "Never mind the GPU - CPU is fine, just use single precision."


def test_what_answers_an_input_question():
    for text in ("2", "custom", "yes", "data/x/layer1.tsv", "omics_layer_1=a.tsv omics_layer_2=b.tsv", "/proj/x",
                 "expr.tsv", "use /data/my/layer1.tsv please"):
        assert _wizard_answer(text), text
    for text in (K02_REPLY, K09_REPLY, "Actually the samples are single cells from one 10x run."):
        assert not _wizard_answer(text), text
    assert _is_question("Why can OTTER not use the GPU?") and not _is_question(K09_REPLY)


def test_the_rechecked_request_keeps_the_goal_and_every_change():
    conversation = [HumanMessage(content=K02_GOAL), AIMessage(content="Select input 1 of 2"),
                    HumanMessage(content="PREVIOUS_ACTION=run_dragon. Continue ...")]
    first = recheck_task(conversation, K02_REPLY)
    assert first == f"Previous NetZoo goal: {K02_GOAL}\nUser follow-up: {K02_REPLY}"
    second = recheck_task([*conversation, HumanMessage(content=first)], "Use only the 20 matched mice.")
    assert second == f"{first}\nUser follow-up: Use only the 20 matched mice."


def _runtime(*, conversation, pending_plan=None, resumed_turn=None, resolver=None):
    bootstrap = importlib.import_module("netzoo_agent_core.cli.bootstrap")
    recorder = Mock()
    recorder.start_run.return_value = "run-2"
    return bootstrap.CliRuntime(
        memory=SimpleNamespace(profile_id="p", profile_store=Mock(), episode_store=Mock()),
        project_policy=Mock(), session_id="s", resume_id="s", conversation=conversation,
        pending_plan=pending_plan, active_usage=None, run_id="run-2", recorder=recorder, trace_store=Mock(),
        ensure_trace_sync=lambda _run_id: None, app=object(), input_func=Mock(), invoke_graph_turn_func=Mock(),
        reply_resolver=resolver or Mock(), resumed_turn=resumed_turn,
    )


def _wizard_plan() -> WorkflowPlan:
    decision = TaskDecision(action="run_dragon", in_scope=True, should_execute=True, confidence=1.0, reason="r",
                            run_verdict=RunVerdict(action="run_dragon", verdict="no_result"))
    return WorkflowPlan(workflow="DRAGON", objective=K02_GOAL, decision=decision.model_dump(), status="needs_input",
                        missing_inputs=["omics_layer_1", "omics_layer_2"])


def test_k02_a_condition_after_the_wizard_rechecks_the_run():
    machine = ConversationMachine(SimpleNamespace(task=K02_REPLY), _runtime(
        conversation=[HumanMessage(content=K02_GOAL), AIMessage(content="Select input 1 of 2")],
        pending_plan=_wizard_plan()))
    action = machine.next_action()
    assert isinstance(action, Turn) and action.task == f"Previous NetZoo goal: {K02_GOAL}\nUser follow-up: {K02_REPLY}"
    continuation = machine.state.pending_continuation
    assert continuation.action == "run_dragon" and continuation.recheck
    assert machine.state.pending_plan is None


def test_a_mixed_assignment_reply_rechecks_the_run_instead_of_reusing_approval():
    for reply in ("Actually the samples come from different mice; lambda1=0.2.",
                  "sample_count=2", "These are single cells, precision=single",
                  "omics_layer_1=a.tsv; these samples come from different mice"):
        machine = ConversationMachine(SimpleNamespace(task=reply), _runtime(
            conversation=[HumanMessage(content=K02_GOAL)], pending_plan=_wizard_plan()))
        action = machine.next_action()
        assert isinstance(action, Turn)
        assert machine.state.pending_continuation.recheck
        assert K02_GOAL in action.task and reply in action.task
        assert machine.state.pending_plan is None


def test_only_complete_input_assignments_are_wizard_answers():
    for reply in ("omics_layer_1=a.tsv omics_layer_2=b.tsv", 'omics_layer_1="/data/my cohort/a.tsv"',
                  "omics_layer_1=a.tsv; omics_layer_2=b.tsv", "2", "custom", "yes", "/data/layer1.tsv"):
        assert _wizard_answer(reply), reply
    for reply in ("lambda1=0.2", "sample_count=2", "omics_layer_1=a.tsv and they are different mice",
                  "single_cells", "omics_layer_1=a.tsv; lambda1=0.2"):
        assert not _wizard_answer(reply), reply


def test_a_path_after_the_wizard_still_answers_it():
    machine = ConversationMachine(SimpleNamespace(task="data/dragon-toy/layer1.tsv"), _runtime(
        conversation=[HumanMessage(content=K02_GOAL)], pending_plan=_wizard_plan()))
    machine.next_action()
    assert machine.state.pending_continuation is None or not machine.state.pending_continuation.recheck


def _held_turn() -> dict:
    decision = TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="held",
                            execution_requested=True, recommended_actions=["run_otter"],
                            run_verdict=RunVerdict(action="run_otter", verdict="gap", held=True))
    plan = WorkflowPlan(workflow="NO-TOOL", objective=K09_GOAL, decision=decision.model_dump(), status="respond_only")
    return {"plan": plan.model_dump(), "tool_results": [], "evaluation": None}


def _resolver(reply):
    resolver = Mock()
    resolver.resolve.return_value = ReplyResolutionResult(ContextualReplyResolution(
        kind="follow_up", reason="r", resolved_task=f"Previous NetZoo goal: {K09_GOAL}\nUser follow-up: {reply}"),
        LLMUsage(budget_tokens=1000))
    return resolver




def test_a_recheck_continuation_is_not_approved_as_selected():
    from netzoo_agent_core.contracts.interaction import WorkflowContinuation
    from netzoo_agent_core.graph.continuation_invocation import continue_workflow

    task = f"Previous NetZoo goal: {K02_GOAL}\nUser follow-up: {K02_REPLY}"
    context = SimpleNamespace(project_policy=SimpleNamespace(workflows={"run_dragon": object()}), recorder=Mock())
    for recheck, verdict in ((False, "user_selected"), (True, None)):
        state = {"workflow_continuation": WorkflowContinuation(action="run_dragon", task=task, recheck=recheck)
                 .model_dump(), "budget_warnings": []}
        result = continue_workflow(context, state, task, LLMUsage(budget_tokens=1000))
        assert result.decision.action == "run_dragon"
        assert (result.decision.run_verdict.verdict if result.decision.run_verdict else None) == verdict


def test_paths_with_spaces_still_answer_the_wizard():
    # M3 review: the project folder is "LLM AGENT"; a pasted or terminal-dropped path is one answer, not a new request.
    for reply in ("/Users/me/Documents/LLM AGENT/data/expr.tsv", r"/Users/me/Documents/LLM\ AGENT/data/expr.tsv",
                  "~/Desktop/my data/expr.csv",
                  "omics_layer_1=/data/LLM AGENT/a.tsv omics_layer_2=/data/LLM AGENT/b.tsv"):
        assert _wizard_answer(reply), reply
    for reply in ("/data/a.tsv and the samples come from different mice",
                  "omics_layer_1=/data/my cohort/a.tsv; these samples come from different mice"):
        assert not _wizard_answer(reply), reply


