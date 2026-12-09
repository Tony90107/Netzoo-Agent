"""The terminal's live view: one entry per action completed in place, a status line, a closing line and a step log;
and the activity events (file read, command, live output) that feed it."""

import io
import sys

from netzoo_agent_core import command as command_module
from netzoo_agent_core.activity import activity_scope
from netzoo_agent_core.live_report import LiveReporter


def _event(sequence, node, kind, payload=None, run="run-1"):
    return {"run_id": run, "node": node, "event_type": kind, "payload": payload or {}, "sequence": sequence}


class _Tty(io.StringIO):
    def isatty(self):
        return True


def _turn():
    return [
        _event(1, "cli", "run.started"),
        _event(2, "classify", "node.started"),
        _event(3, "llm", "llm.started", {"role": "semantic_interpreter", "label": "reading the request"}),
        _event(4, "llm", "llm.completed", {"role": "semantic_interpreter", "model": "x/m", "total_tokens": 10}),
        _event(5, "classify", "routing.semantic_interpretation_accepted", {"reading": [
            {"artifact_type": "regulatory_network", "granularity": "aggregate",
             "stated": [{"quote": "a network", "dimension": "artifact_type", "value": "regulatory_network"}]}]}),
        _event(6, "classify", "core.decision", {"kind": "DO", "basis": "run", "workflows": ["PANDA"]}),
        _event(7, "classify", "node.finished", {"duration_ms": 1200}),
        _event(8, "execute_tool", "node.started"),
        _event(9, "execute_tool", "tool.started", {"action": "run_panda"}),
        _event(10, "execute_tool", "file.read", {"label": "expression", "path": "data/expr.tsv", "rows": 1000, "columns": 50}),
        _event(11, "execute_tool", "tool.command", {"command": "python -m panda --e data/expr.tsv", "cwd": "/w", "dry_run": False}),
        _event(12, "execute_tool", "tool.output", {"line": "iteration 3 hamming 0.02", "stream": "stdout"}),
        _event(13, "execute_tool", "tool.completed", {"action": "run_panda", "status": "success", "summary": "network built",
                                                      "artifacts": ["outputs/panda.tsv"]}),
        _event(14, "execute_tool", "node.finished", {"duration_ms": 3000}),
        _event(15, "cli", "run.finished", {"status": "completed"}),
    ]


def test_each_action_is_one_entry_completed_in_place_and_the_turn_ends_with_a_summary(tmp_path):
    out = io.StringIO()  # not a terminal: only finished entries, printed once, in order
    reporter = LiveReporter(stream=out, log_root=tmp_path / "logs", project_root=tmp_path)
    for event in _turn():
        reporter(event)
    text = out.getvalue()
    assert "⏺ Reading the request\n  ⎿  10 tokens\n" in text
    assert "⏺ Understood: a regulatory network, one for all samples" in text
    assert "⏺ Decision: prepare a run of PANDA" in text
    assert ("⏺ Run PANDA\n"
            "  ⎿  Read data/expr.tsv (1,000 rows × 50 columns)\n"
            "     $ python -m panda --e data/expr.tsv   (in /w)\n"
            "     ✓ network built\n"
            "     Output: outputs/panda.tsv\n") in text
    assert "iteration 3" not in text  # a command's output is only ever shown while it runs
    summary = text[text.index("── "):]
    assert summary == ("── Worked 4.2 s · 2 steps · 1 model call · every step: logs/run-1.log\n"
                       "   Outputs: outputs/panda.tsv\n")
    log = (tmp_path / "logs" / "run-1.log").read_text()
    assert "✓ Read your request" in log and "── Worked" in log


def test_many_files_read_in_a_row_become_one_entry():
    out = io.StringIO()
    reporter = LiveReporter(stream=out)
    reporter(_event(1, "cli", "run.started"))
    reporter(_event(2, "classify", "node.started"))
    for index in range(120):
        reporter(_event(3 + index, "classify", "file.read",
                        {"label": "expression", "path": f"data/set-{index % 22}/file-{index % 66}.tsv", "rows": 5, "columns": 2}))
    reporter(_event(200, "classify", "node.finished", {"duration_ms": 10}))
    reporter(_event(201, "cli", "run.finished", {"status": "completed"}))
    text = out.getvalue()
    assert text.count("⏺ Read") == 1
    assert "⏺ Read 66 files in 22 folders\n  ⎿  66 files in data/set-0, data/set-1, data/set-2 and 19 more" in text


def test_a_lean_model_call_is_shown_while_it_runs_and_completed_when_it_returns(tmp_path):
    out = _Tty()
    saved = sys.stdout
    sys.stdout = out
    try:
        reporter = LiveReporter(stream=out, animate=False)
        reporter(_event(1, "cli", "run.started"))
        reporter(_event(2, "classify", "node.started"))
        reporter(_event(3, "classify", "llm.started", {"role": "lean", "label": "deciding which workflow fits"}))
        reporter(_event(4, "classify", "llm.started", {"role": "lean", "label": "reading what you want to get"}))
        live = out.getvalue()
        assert "Deciding which workflow fits" in live and "Reading what you want to get" in live
        assert "✻ Reading your request… (0 s · Ctrl-C to interrupt)" in live
        print("a question card")  # other code printing mid-turn clears the live area first
        assert "\r\x1b[2K\x1b[1A\x1b[2K\x1b[1A\x1b[2K\ra question card\n" in out.getvalue()
        reporter(_event(5, "classify", "llm.returned", {"label": "reading what you want to get", "duration_ms": 3200, "tokens": 1204}))
        reporter(_event(6, "classify", "llm.returned", {"label": "deciding which workflow fits", "duration_ms": 5100, "tokens": 2310}))
        printed = out.getvalue()
        assert "\x1b[32m⏺\x1b[0m Deciding which workflow fits\n  ⎿  5.1 s · 2,310 tokens\n" in printed
        assert "\x1b[32m⏺\x1b[0m Reading what you want to get\n  ⎿  3.2 s · 1,204 tokens\n" in printed
        # Printed for good in the order the calls started, though the second returned first.
        assert printed.rindex("⏺\x1b[0m Deciding which workflow fits\n  ⎿") < printed.rindex("⏺\x1b[0m Reading what you want to get\n  ⎿")
        reporter(_event(7, "classify", "node.finished", {"duration_ms": 5200}))
        reporter(_event(8, "cli", "run.finished", {"status": "completed"}))
    finally:
        sys.stdout = saved
    assert sys.stdout is saved


def test_a_running_command_reports_its_newest_output_line(monkeypatch):
    monkeypatch.setattr(command_module, "EXECUTE_TOOLS", True)
    monkeypatch.setattr(command_module, "OUTPUT_REPORT_SECONDS", 0.1)
    events = []
    script = "import time\nfor i in range(6):\n    print('step', i)\n    time.sleep(0.25)\n"
    with activity_scope(lambda kind, payload: events.append((kind, payload))):
        result = command_module._run_command([sys.executable, "-c", script])
    assert "Exit code: 0" in result and "step 5" in result  # the output is still captured whole
    assert events[0][0] == "tool.command" and events[0][1]["dry_run"] is False
    lines = [payload["line"] for kind, payload in events if kind == "tool.output"]
    assert lines and all(line.startswith("step ") for line in lines)
    kind, exited = events[-1]  # the end: exit code, time taken and the last lines it printed
    assert kind == "tool.exited" and exited["exit_code"] == 0 and exited["timed_out"] is False
    assert exited["output"] == "\n".join(f"step {i}" for i in range(6)) and exited["errors"] == ""
    assert exited["duration_ms"] >= 1250


def test_a_command_s_output_tail_is_bounded():
    text = "\n".join(f"line {index}" for index in range(500))
    tail = command_module._tail(text)
    assert tail.splitlines()[0] == "line 460" and tail.splitlines()[-1] == "line 499"
    assert len(command_module._tail("x" * 10_000, 1)) == command_module.OUTPUT_TAIL_CHARS


def test_paths_inside_the_project_are_shown_as_the_person_finds_them(monkeypatch, tmp_path):
    from netzoo_agent_core import activity, settings

    monkeypatch.setattr(settings, "PROJECT_ROOT", tmp_path)
    assert activity.shown_path(str(tmp_path / "data" / "x.tsv")) == "data/x.tsv"
    assert activity.shown_path("/elsewhere/x.tsv") == "/elsewhere/x.tsv"
    assert activity.shown_path("data/x.tsv") == "data/x.tsv"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(command_module, "EXECUTE_TOOLS", False)
    events = []
    with activity_scope(lambda kind, payload: events.append(payload)):
        command_module._run_command(["python", str(tmp_path / "run.py"), "--out", str(tmp_path / "out.tsv")])
    assert events == [{"command": "python run.py --out out.tsv", "cwd": "", "dry_run": True}]


def test_files_looked_at_before_a_model_call_are_their_own_entry_and_graph_calls_are_timed():
    out = io.StringIO()
    reporter = LiveReporter(stream=out)
    for event in [
        _event(1, "cli", "run.started"),
        _event(2, "plan", "node.started"),
        *[_event(3 + i, "plan", "file.read", {"label": "preview", "path": f"data/toy/{n}.txt", "preview": True})
          for i, n in enumerate(("expr", "motif", "ppi"))],
        _event(6, "llm", "llm.started", {"role": "input_content_mapper", "label": "matching file contents to inputs"}),
        _event(7, "plan", "llm.completed", {"role": "input_content_mapper", "duration_ms": 3420, "total_tokens": 8173}),
        _event(8, "plan", "file.read", {"label": "expression", "path": "data/toy/expr.txt", "rows": 10, "columns": 3}),
        _event(9, "plan", "node.finished", {"duration_ms": 3600}),
        _event(10, "cli", "run.paused", {}),
    ]:
        reporter(event)
    text = out.getvalue()
    assert ("⏺ Looked at 3 files\n"
            "  ⎿  Looked at data/toy/expr.txt\n"
            "     Looked at data/toy/motif.txt\n"
            "     Looked at data/toy/ppi.txt\n"
            "⏺ Matching file contents to inputs\n"
            "  ⎿  3.4 s · 8,173 tokens\n"
            "⏺ Read data/toy/expr.txt\n"
            "  ⎿  10 rows × 3 columns\n") in text
