"""Harness repair P3 (ROUND-P3.md, spec A11-A15): a task's questions, answers and rounds across turns and resumes.

Each test drives the real `ConversationMachine` through `save_session` and `cli.bootstrap.resumed_session`, as a
one-shot `--task` and a later `--resume S --task ...` do. The graph turn is a script of results (no model runs); what
the graph does with the task state is covered in test_clarification_budget.py.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core import session as session_module  # noqa: E402
from netzoo_agent_core.cli.reply_resolution import ReplyResolutionResult  # noqa: E402
from netzoo_agent_core.contracts import (  # noqa: E402
    ContextualReplyResolution, LLMUsage,
)
from netzoo_agent_core.contracts.core_decision import FactQuestion  # noqa: E402
from netzoo_agent_core.engine.machine import ConversationMachine, Turn  # noqa: E402

GOAL = ("Run SAMBAR on brca_variant_matrix.csv for our 80 tumours. I can't tell whether those are somatic calls or "
        "germline variants.")
UNSURE = "I can't tell whether those are somatic calls or germline variants"
SID = "0a1b2c3d"  # an auto-generated id: a one-shot run deletes it unless it waits on its user


@pytest.fixture(autouse=True)
def sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(session_module, "SESSION_ROOT", tmp_path / "sessions")
    return tmp_path / "sessions"


def _origin(**extra) -> FactQuestion:
    return FactQuestion(question="Are these acquired somatic mutations, or inherited germline variants?",
                        user_quote=UNSURE, depends_on="mutation_origin", workflows=["SAMBAR"],
                        outcomes={"somatic": ["SAMBAR"], "germline": []}, **extra)


def _agent(question: str, quote: str) -> FactQuestion:
    return FactQuestion(question=question, user_quote=quote, workflows=["SAMBAR"],
                        contract_quote="SAMBAR consumes a samples-by-genes somatic mutation CSV")


class Graph:
    """The graph turn as a script: each call returns the next result and keeps the invocation it got."""

    def __init__(self, *steps):
        self.steps, self.invocations = list(steps), []

    def __call__(self, _app, invocation):
        self.invocations.append(invocation)
        return self.steps.pop(0)(invocation)


def _resolver(kind="follow_up"):
    resolver = Mock()
    resolver.resolve.side_effect = lambda context, answer, *_rest: ReplyResolutionResult(
        ContextualReplyResolution(kind=kind, reason="r", resolved_task=(
            f"Previous NetZoo goal: {context.prior_user_goal}\nUser follow-up: {answer}"
            if kind in ("follow_up", "new_goal") else None)), LLMUsage(budget_tokens=1000))
    return resolver


def _runtime(graph, *, resume=False, resolver=None):
    bootstrap = importlib.import_module("netzoo_agent_core.cli.bootstrap")
    saved = bootstrap.resumed_session(SID) if resume else None
    recorder = Mock()
    recorder.start_run.return_value = "run"
    return bootstrap.CliRuntime(
        memory=SimpleNamespace(profile_id="p", profile_store=Mock(), episode_store=Mock()),
        project_policy=Mock(), session_id=SID, resume_id=SID if resume else None,
        conversation=saved.conversation if saved else [], pending_plan=saved.pending_plan if saved else None,
        active_usage=None, run_id=None, recorder=recorder, trace_store=Mock(),
        ensure_trace_sync=lambda _run_id: None, app=object(), input_func=Mock(), invoke_graph_turn_func=graph,
        reply_resolver=resolver or _resolver(), resumed_turn=saved.resumed_turn if saved else None,
        task_state=saved.task_state if saved else None)


def _turn(task: str, graph, *, resume=False, resolver=None):
    """One CLI invocation: `--task` (one-shot), or `--resume S --task` -- its first action, run to the end."""
    machine = ConversationMachine(SimpleNamespace(task=task, keep_session=False),
                                  _runtime(graph, resume=resume, resolver=resolver))
    action = machine.next_action()
    if isinstance(action, Turn):
        machine.run_turn()
    return machine, action


def _payload(sessions) -> dict:
    return json.loads((sessions / f"{SID}.json").read_text())


