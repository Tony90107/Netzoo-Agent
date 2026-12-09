"""The terminal's view of a turn, the way Claude Code and Codex show their work.

Each thing the agent does is one entry, shown when it starts and completed in place:

    ⏺ Deciding which workflow fits
      ⎿  5.1 s · 2,310 tokens
    ⏺ Read 66 files in 22 folders
      ⎿  66 files in data/auto-check-valid, data/official-toy, data/porcupine-demo-ov and 19 more
    ⏺ Decision: prepare a run of PANDA
    ⏺ Run PANDA
      ⎿  Read data/official-toy/expression.tsv (1,000 rows × 50 columns)
         $ python -m netZooPy.panda --e …   (in /workspace)
         ✓ PANDA network written
         Output: outputs/panda.tsv
    ✻ Running a tool… (42 s · Ctrl-C to interrupt)

* An entry that is still running sits in a live area at the bottom, with a running command's newest
  output line; once it and every entry before it are done it is printed for good, in order.
* Many files read in a row become one entry ("Read 66 files in 22 folders"), never 66 lines.
* The last line says which step is running and for how long.
* When the turn ends, a short summary closes it, with the path of the full step log
  (`.netzoo/step-logs/<run>.log`, written by `step_report.StepReporter`).

The desktop window builds the same entries from the same events (desktop TurnActivity.tsx). Every
line is read from the run's trace, never from a model's prose. Quotes are the user's words.
"""

from __future__ import annotations

import io
import shutil
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .model_call_labels import role_label
from .step_report import (
    DOING_LABELS,
    QUIET_NODES,
    StepReporter,
    _action_label,
    _decision_lines,
    _reading_lines,
    _seconds,
    _short,
    _spelled,
    _text,
)

__all__ = ["Entry", "LiveReporter", "TurnView"]

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MANY_FILES = 3  # more files than this in one entry are summarised by folder


def _folder(path: str) -> str:
    path = path.rstrip("/")
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _shape(payload: dict) -> str:
    rows, columns = payload.get("rows"), payload.get("columns")
    if isinstance(rows, int) and isinstance(columns, int):
        return f"{rows:,} rows × {columns:,} columns"
    return ""


def _read_line(payload: dict) -> str:
    path = _text(payload.get("path")) or "a file"
    if _text(payload.get("error")):
        return f"✗ Could not read {path}: {_short(payload['error'], 160)}"
    if payload.get("preview"):
        return f"Looked at {path}"
    shape = _shape(payload)
    return f"Read {path}" + (f" ({shape})" if shape else "")


def _unique(reads: list[dict]) -> list[dict]:
    return list({_text(r.get("path")): r for r in reads}.values())


def files_lines(reads: list[dict]) -> list[str]:
    """A few files are listed one per line; many are summarised by folder, with any that failed."""
    unique = _unique(reads)
    if len(unique) <= MANY_FILES:
        return [_read_line(r) for r in unique]
    folders = list(dict.fromkeys(_folder(_text(r.get("path"))) for r in unique))
    more = f" and {len(folders) - 3} more" if len(folders) > 3 else ""
    lines = [f"{len(unique)} files in {', '.join(folders[:3])}{more}"]
    lines.extend(_read_line(r) for r in [r for r in unique if _text(r.get("error"))][:2])
    return lines


def files_title(reads: list[dict]) -> str:
    unique = _unique(reads)
    verb = "Looked at" if all(r.get("preview") for r in unique) else "Read"
    if len(unique) == 1:
        return f"{verb} {_text(unique[0].get('path')) or 'a file'}"
    folders = {_folder(_text(r.get("path"))) for r in unique}
    return f"{verb} {len(unique)} files" + (f" in {len(folders)} folders" if len(folders) > 1 else "")


@dataclass
class Entry:
    kind: str  # model | files | tool | note
    title: str
    node: str = ""
    status: str = "running"  # running | done | failed
    details: list[str] = field(default_factory=list)
    live: str = ""  # a running command's newest output line; never kept
    reads: list[dict] = field(default_factory=list)
    label: str = ""  # a model call's label, to match its return

    def lines(self) -> list[str]:
        details = [*(files_lines(self.reads) if self.reads and self.kind == "tool" else []), *self.details]
        if self.kind == "files":
            details = files_lines(self.reads) if len(_unique(self.reads)) > 1 else (
                [_shape(self.reads[0])] if _shape(self.reads[0]) else [])
        if self.status == "running" and self.live:
            details.append(f"› {self.live}")
        return [d for d in details if d]


class TurnView:
    """The entries of one run, built from its trace events in order (the window does the same)."""

    def __init__(self) -> None:
        self.entries: list[Entry] = []
        self.doing = ""
        self._node = ""
        self._has_decision = False

    def _running(self, kind: str) -> Entry | None:
        return next((e for e in reversed(self.entries) if e.kind == kind and e.status == "running"), None)

    def apply(self, node: str, kind: str, payload: dict) -> None:
        if kind != "file.read":  # files read in a row are one entry, open until something else happens
            for entry in self.entries:
                if entry.kind == "files" and entry.status == "running":
                    entry.status = "failed" if all(_text(r.get("error")) for r in _unique(entry.reads)) else "done"
        if kind == "node.started":
            if node not in QUIET_NODES:
                self.doing, self._node = DOING_LABELS.get(node, _spelled(node)), node
            return
        if kind == "node.finished":
            for entry in self.entries:  # a graph-path model call ends with its step at the latest
                if entry.status == "running" and entry.kind == "model" and entry.node == node:
                    entry.status = "done"
            return
        if node in QUIET_NODES and kind != "error.recorded":
            return
        if kind == "llm.started":
            label = _text(payload.get("label")) or role_label(_text(payload.get("role")))
            lean = payload.get("role") == "lean"
            if not lean:  # the graph path records no return: its previous call has ended
                for entry in self.entries:
                    if entry.kind == "model" and entry.status == "running" and entry.node != "lean":
                        entry.status = "done"
            self.entries.append(Entry("model", label[:1].upper() + label[1:],
                                      node="lean" if lean else self._node, label=label))
        elif kind == "llm.returned":
            label = _text(payload.get("label"))
            entry = next((e for e in self.entries if e.kind == "model" and e.status == "running" and e.label == label), None)
            if entry is not None:
                took = _seconds(payload.get("duration_ms"))
                tokens = payload.get("tokens")
                if _text(payload.get("error")):
                    entry.status, entry.details = "failed", [f"Failed after {took}: {payload['error']}"]
                else:
                    entry.status = "done"
                    entry.details = [" · ".join(p for p in (
                        took, f"{tokens:,} tokens" if isinstance(tokens, int) and tokens else "") if p)]
        elif kind == "llm.completed":
            # The graph path records a call as it ends; the lean path records them all at the end (no entry).
            entry = next((e for e in self.entries if e.kind == "model" and e.status == "running" and e.node != "lean"), None)
            if entry is not None:
                entry.status = "failed" if payload.get("status") == "failed" else "done"
                tokens = payload.get("total_tokens")
                entry.details = [" · ".join(p for p in (
                    _seconds(payload.get("duration_ms")) if payload.get("duration_ms") else "",
                    f"{tokens:,} tokens" if isinstance(tokens, int) and tokens else "") if p)]
        elif kind == "file.read":
            tool = self._running("tool")
            if tool is not None:
                tool.reads.append(payload)
                return
            last = self.entries[-1] if self.entries else None
            if (last is None or last.kind != "files" or last.status != "running" or last.node != node
                    or bool(last.reads[0].get("preview")) != bool(payload.get("preview"))):
                last = Entry("files", "", node=node)
                self.entries.append(last)
            last.reads.append(payload)
            last.title = files_title(last.reads)
        elif kind == "tool.started":
            action = _text(payload.get("action"))
            title = "Check the input files" if action == "inspect_inputs" else _action_label(action) if action else "Run a tool"
            entry = Entry("tool", title, node=node)
            lookup = payload.get("lookup") or {}
            if isinstance(lookup, dict) and _text(lookup.get("query")):
                entry.details.append(f"Search: {_short(lookup['query'], 160)}")
            self.entries.append(entry)
        elif kind == "tool.command":
            command = _short(payload.get("command"), 400)
            cwd = f"   (in {_text(payload['cwd'])})" if _text(payload.get("cwd")) else ""
            tool = self._running("tool")
            if tool is None:
                tool = Entry("tool", "Run a command", node=node)
                self.entries.append(tool)
            tool.details.append(f"Prepared, not run: $ {command}" if payload.get("dry_run") else f"$ {command}{cwd}")
        elif kind == "tool.output":
            tool = self._running("tool")
            if tool is not None:
                tool.live = _short(payload.get("line"), 200)
        elif kind == "tool.completed":
            tool = self._running("tool")
            if tool is None:
                tool = Entry("tool", _action_label(_text(payload.get("action")) or "tool"), node=node)
                self.entries.append(tool)
            summary = _short(payload.get("summary"), 200)
            if payload.get("status") == "failed":
                tool.status = "failed"
                tool.details.append(f"✗ {summary or 'Failed'}")
                tool.details.extend(f"Problem: {_short(e, 200)}" for e in (payload.get("errors") or [])[:2] if _text(e))
            else:
                tool.status = "done"
                if summary:
                    tool.details.append(f"✓ {summary}")
            tool.details.extend(f"Output: {_text(f)}" for f in (payload.get("artifacts") or [])[:5] if _text(f))
            tool.live = ""
        elif kind == "tool.refused":
            reason = f"Not started: {_short(payload.get('reason'), 240)}"
            tool = self._running("tool")
            if tool is not None:
                tool.status = "failed"
                tool.details.append(f"✗ {reason}")
            else:
                self.entries.append(Entry("note", reason, node=node, status="failed"))
        else:
            for line in self._note_lines(kind, payload):
                failed = line.startswith("✗ ")
                self.entries.append(Entry("note", line[2:] if failed else line, node=node,
                                          status="failed" if failed else "done"))
            if kind == "core.decision":
                self._has_decision = True

    def _note_lines(self, kind: str, payload: dict) -> list[str]:
        if kind == "routing.semantic_interpretation_accepted":
            return _reading_lines(payload.get("reading"))[:1]
        if kind == "core.decision":
            return _decision_lines(payload)[:1]
        if kind == "decision.recorded" and payload.get("action") == "no_tool" and not self._has_decision:
            return ["Reply in the conversation; no workflow is run"]
        if kind == "plan.created" and payload.get("status") != "respond_only":
            return [f"Plan: {_text(payload.get('workflow')) or 'workflow'} · {_spelled(_text(payload.get('status')) or 'prepared')}"]
        if kind == "evaluation.recorded" and payload.get("status") == "failed":
            return [f"✗ Result failed: {_short(payload.get('reason'), 240)}"]
        if kind == "error.recorded":
            return [f"✗ Error: {_short(payload.get('message'), 240)}" if _text(payload.get("message")) else "✗ Error"]
        return []

    def close(self, failed: bool = False) -> None:
        """The run ended (or the reply is about to print): whatever still runs has ended."""
        for entry in self.entries:
            if entry.status == "running":
                entry.status = "failed" if failed else "done"
                entry.live = ""


class _Summary:
    def __init__(self) -> None:
        self.worked_ms = 0.0
        self.steps = 0
        self.calls = 0

    def take(self, node: str, kind: str, payload: dict) -> None:
        if kind == "node.finished" and node not in QUIET_NODES:
            self.steps += 1
            duration = payload.get("duration_ms")
            self.worked_ms += duration if isinstance(duration, (int, float)) else 0
        elif kind == "llm.completed":
            self.calls += 1

    def lines(self, lead: str, view: TurnView, log_path: str) -> list[str]:
        counts = " · ".join(p for p in (
            _seconds(self.worked_ms) if self.worked_ms else "",
            f"{self.steps} {'step' if self.steps == 1 else 'steps'}",
            f"{self.calls} model {'call' if self.calls == 1 else 'calls'}" if self.calls else "") if p)
        # One line, as Claude Code ends a turn; the reply that follows says what came of it. Only what the
        # entries above may have scrolled away is repeated: the files written and the problems.
        lines = [f"── {lead} {counts}" if lead == "Worked" else f"── {lead} · {counts}"]
        outputs = list(dict.fromkeys(d.removeprefix("Output: ") for e in view.entries for d in e.details
                                     if d.startswith("Output: ")))
        if outputs:
            more = f" and {len(outputs) - 5} more" if len(outputs) > 5 else ""
            lines.append(f"   Outputs: {', '.join(outputs[:5])}{more}")
        problems = [e.title if e.kind == "note" else
                    f"{e.title}: {next((d[2:] for d in e.details if d.startswith('✗ ')), 'failed')}"
                    for e in view.entries if e.status == "failed"]
        lines.extend(f"   Problem: {p}" for p in list(dict.fromkeys(problems))[:3])
        if log_path:
            lines[0] += f" · every step: {log_path}"
        return lines


class _LiveStdout(io.TextIOBase):
    """sys.stdout while a turn runs: anything printed by other code first clears the live area."""

    def __init__(self, owner: "LiveReporter", real):
        self._owner = owner
        self._real = real

    def write(self, text: str) -> int:
        with self._owner.lock:
            self._owner.erase_locked()
            return self._real.write(text)

    def flush(self) -> None:
        self._real.flush()

    def isatty(self) -> bool:
        return self._real.isatty()

    def fileno(self) -> int:
        return self._real.fileno()

    @property
    def encoding(self):  # noqa: D102
        return getattr(self._real, "encoding", "utf-8")

    def __getattr__(self, name):
        return getattr(self._real, name)


_COLOR = {"running": "33", "done": "32", "failed": "31"}


class LiveReporter:
    """Receives each trace event (as `broadcast_recorder_factory`'s sink) and draws the turn."""

    def __init__(self, stream=None, log_root: Path | None = None, project_root: Path | None = None,
                 clock: Callable[[], float] = time.monotonic, animate: bool = True):
        self._stream = stream or sys.stdout
        self._tty = bool(getattr(self._stream, "isatty", lambda: False)())
        self._log_root = log_root
        self._project_root = project_root
        self._clock = clock
        self.lock = threading.RLock()
        self._view: TurnView | None = None
        self._summary = _Summary()
        self._committed = 0
        self._drawn_lines = 0
        self._started_at = 0.0
        self._frame = 0
        self._log_file: dict[str, Path] = {}
        self._run = ""
        self._steps = StepReporter(self._write_log)
        self._saved_stdout = None
        self._ticker: threading.Thread | None = None
        self._stop = threading.Event()
        self._animate = animate and self._tty

    # ---- trace events -------------------------------------------------------------------
    def __call__(self, event: dict) -> None:
        try:
            self._receive(event)
        except Exception:  # noqa: BLE001 - the view must never break a turn
            return

    def _receive(self, event: dict) -> None:
        run, node, kind = str(event.get("run_id")), str(event.get("node")), str(event.get("event_type"))
        payload = event.get("payload") or {}
        self._run = run
        self._steps(event)
        with self.lock:
            if self._view is None or kind == "run.started":
                self._begin(run)
            self._summary.take(node, kind, payload)
            if kind in ("run.finished", "run.paused", "run.interrupted"):
                failed = payload.get("status") == "failed" or kind == "run.interrupted"
                lead = {"run.paused": "Waiting for you", "run.interrupted": "Interrupted"}.get(kind) or (
                    "Failed" if failed else "Worked")
                self._view.close(failed=failed)
                self._end(run, lead)
                return
            self._view.apply(node, kind, payload)
            self._commit_locked()
            self._draw_locked()

    # ---- run lifecycle ------------------------------------------------------------------
    def _begin(self, run: str) -> None:
        self._view = TurnView()
        self._summary = _Summary()
        self._committed = 0
        self._started_at = self._clock()
        if self._log_root is not None and run not in self._log_file:
            try:
                self._log_root.mkdir(parents=True, exist_ok=True)
                path = self._log_root / f"{run}.log"
                path.touch()  # a resumed run (after a question) keeps writing to the same log
                self._log_file[run] = path
            except OSError:
                pass
        if self._tty and self._saved_stdout is None and sys.stdout is self._stream:
            self._saved_stdout = sys.stdout
            sys.stdout = _LiveStdout(self, self._stream)
        if self._animate and self._ticker is None:
            self._stop.clear()
            self._ticker = threading.Thread(target=self._tick, name="netzoo-live-area", daemon=True)
            self._ticker.start()

    def _end(self, run: str, lead: str) -> None:
        view, summary = self._view, self._summary
        path = self._log_file.get(run) if lead == "Waiting for you" else self._log_file.pop(run, None)
        shown = ""
        if path is not None:
            try:
                shown = str(path.relative_to(self._project_root)) if self._project_root else str(path)
            except ValueError:
                shown = str(path)
        self._commit_locked()
        self._view = None
        self.close()
        if view is not None and (summary.steps or view.entries):
            with self.lock:
                self._print_locked(summary.lines(lead, view, shown))

    def close(self) -> None:
        """Stop the live area and give stdout back (also before the reply is printed)."""
        self._stop.set()
        ticker, self._ticker = self._ticker, None
        if ticker is not None and ticker is not threading.current_thread():
            ticker.join(timeout=1)
        with self.lock:
            if self._view is not None:
                self._view.close()
                self._commit_locked()
            self.erase_locked()
            if self._saved_stdout is not None:
                sys.stdout = self._saved_stdout
                self._saved_stdout = None

    # ---- drawing ------------------------------------------------------------------------
    def _tick(self) -> None:
        while not self._stop.wait(0.12):
            with self.lock:
                self._frame += 1
                self._draw_locked()

    def _entry_lines(self, entry: Entry, live: bool) -> list[tuple[str | None, str]]:
        """(status for the mark's colour, text) per line; only the first line has a mark."""
        mark = SPINNER[self._frame % len(SPINNER)] if live and entry.status == "running" else "⏺"
        lines: list[tuple[str | None, str]] = [(entry.status, f"{mark} {entry.title}")]
        for index, detail in enumerate(entry.lines()):
            lines.append((None, f"  ⎿  {detail}" if index == 0 else f"     {detail}"))
        return lines

    def _paint(self, status: str | None, text: str) -> str:
        if not self._tty or status is None:
            return text
        return f"\033[{_COLOR[status]}m{text[0]}\033[0m{text[1:]}"

    def _commit_locked(self) -> None:
        """Print, for good, every entry that is done and has no running entry before it."""
        view = self._view
        if view is None:
            return
        ready = []
        while self._committed < len(view.entries) and view.entries[self._committed].status != "running":
            ready.append(view.entries[self._committed])
            self._committed += 1
        if ready:
            self._print_locked([self._paint(s, t) for entry in ready for s, t in self._entry_lines(entry, live=False)])

    def erase_locked(self) -> None:
        if self._drawn_lines:
            self._stream.write("\r\033[2K" + "\033[1A\033[2K" * (self._drawn_lines - 1) + "\r")
            self._stream.flush()
            self._drawn_lines = 0

    def _draw_locked(self) -> None:
        if not self._tty or self._view is None:
            return
        width = max(20, shutil.get_terminal_size(fallback=(100, 24)).columns - 1)
        fit = lambda text: text if len(text) <= width else text[: width - 1] + "…"  # noqa: E731
        lines = [(s, t) for entry in self._view.entries[self._committed:] for s, t in self._entry_lines(entry, live=True)][-12:]
        elapsed = int(self._clock() - self._started_at)
        status = f"✻ {self._view.doing or 'Working'}… ({elapsed} s · Ctrl-C to interrupt)"
        self.erase_locked()
        drawn = [self._paint(s, fit(t)) for s, t in lines] + [f"\033[2m{fit(status)}\033[0m"]
        self._stream.write("\n".join(drawn))
        self._stream.flush()
        self._drawn_lines = len(drawn)

    def _print_locked(self, lines: list[str]) -> None:
        self.erase_locked()
        for line in lines:
            self._stream.write(line + "\n")
        self._stream.flush()

    def _write_log(self, lines: list[str]) -> None:
        path = self._log_file.get(self._run)
        if path is None:
            return
        try:
            with path.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
        except OSError:
            pass
