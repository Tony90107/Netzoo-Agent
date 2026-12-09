"""Phase 7 (2026-12-01): session and long-term memory fixes. No model calls.

- a dry-run preview is saved, so a resumed session can still /execute it;
- --session names a new session and never overwrites one that exists;
- a session resumes only under the profile that saved it;
- the task state is written under the session's lock;
- an episode stores the user's request, never a picked workflow's words;
- NETZOO_MEMORY=off reads and writes no episode.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core import session as session_module  # noqa: E402
from netzoo_agent_core.contracts import AIMessage, HumanMessage  # noqa: E402


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(session_module, "SESSION_ROOT", tmp_path / "sessions")
    return tmp_path / "sessions"


def test_a_saved_preview_comes_back_and_execute_is_accepted_after_a_resume(sessions, monkeypatch):
    from netzoo_agent_core.cli.bootstrap import resumed_session
    from netzoo_agent_core.engine import ConversationMachine
    from netzoo_agent_core.runtime import configure_runtime
    from test_cli_lifecycle import _fake_cli_runtime, _workflow_result

    configure_runtime(TEST_DATA_MODE=True)
    try:
        dry = {**_workflow_result("run it", status="dry_run"), "reply_kind": "execution"}
        runtime = _fake_cli_runtime(invoke_error=[dry])
        machine = ConversationMachine(SimpleNamespace(task=None, keep_session=False), runtime)
        machine.next_action()
        machine.submit("run it")
        machine.run_turn()
        sid = machine.state.session_id
        saved = json.loads(session_module._session_path(sid).read_text())
        assert saved["preview"]["plan"]["workflow"] == "LIONESS-PUMA"

        resumed = resumed_session(sid)
        assert resumed.resumed_turn["preview"]["task"] == "run it"
        again = _fake_cli_runtime(invoke_error=[])
        again.session_id, again.resume_id = sid, sid
        again.conversation, again.pending_plan, again.resumed_turn = resumed.conversation, None, resumed.resumed_turn
        machine = ConversationMachine(SimpleNamespace(task=None, keep_session=False), again)  # restores the preview
        assert machine.state.next_prompt.kind == "dry_run" and machine.state.preview is not None
        machine.next_action()
        machine.submit("/execute")
        assert machine.state.execution_confirmation_task == "run it"  # before phase 7: refused after a resume
    finally:
        configure_runtime(TEST_DATA_MODE=False)


def test_session_never_overwrites_an_existing_one(sessions):
    from netzoo_agent_core.cli.bootstrap import _refuse_existing_session

    _refuse_existing_session("fresh")  # a new name is fine
    session_module.save_session("taken", [HumanMessage(content="hi")], {}, profile_id="default")
    with pytest.raises(SystemExit, match="--resume taken"):
        _refuse_existing_session("taken")


def test_a_session_resumes_only_under_its_own_profile(sessions):
    from netzoo_agent_core.cli.bootstrap import _check_resume_profile

    session_module.save_session("alice1", [HumanMessage(content="hi")], {}, profile_id="alice")
    _check_resume_profile("alice1", "alice")
    with pytest.raises(SystemExit, match="profile 'alice'"):
        _check_resume_profile("alice1", "bob")


def test_the_task_state_is_written_under_the_sessions_lock(sessions, monkeypatch):
    from netzoo_agent_core.memory import storage

    taken = []
    real = storage._exclusive_file_lock

    def spy(path):
        taken.append(Path(path).name)
        return real(path)

    monkeypatch.setattr(storage, "_exclusive_file_lock", spy)
    session_module.save_session("s1", [HumanMessage(content="hi"), AIMessage(content="ok")], {}, profile_id="default")
    session_module.save_task_state("s1", {"task_id": "t"})
    assert taken == ["s1.json.lock", "s1.json.lock"]
    assert json.loads(session_module._session_path("s1").read_text())["task_state"] == {"task_id": "t"}


def test_an_episode_keeps_the_users_request_not_the_continuation_words():
    from netzoo_agent_core.graph.policy_memory import _goal

    state = {"messages": [HumanMessage(content="Build PANDA networks for my 40 tumours."), AIMessage(content="..."),
                          HumanMessage(content="Continue with the PANDA workflow. The user picked it.")]}
    assert _goal(state) == "Build PANDA networks for my 40 tumours."
    wrapped = {"messages": [HumanMessage(content="Previous NetZoo goal: Run PANDA on x.\nUser follow-up: yes")]}
    assert _goal(wrapped) == "Run PANDA on x."


def test_memory_off_reads_and_writes_no_episode(monkeypatch):
    from netzoo_agent_core.graph import policy_memory

    monkeypatch.setenv("NETZOO_MEMORY", "off")

    class Never:
        def __getattr__(self, name):
            raise AssertionError("memory is off")

    context = SimpleNamespace(profile_id="default", episode_store=Never(), profile_store=Never(), recorder=None)
    state = {"messages": [HumanMessage(content="Run PANDA.")], "run_id": "r",
             "evaluation": {"status": "completed", "reason": "done"}, "tool_results": [{"action": "run_panda"}]}
    out = policy_memory.retrieve_memory(context, state)
    assert out["retrieved_episodes"] == [] and out["profile"]["profile_id"] == "default"
    assert policy_memory.consolidate_memory(context, state) == {}
