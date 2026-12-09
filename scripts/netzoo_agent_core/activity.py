"""What the agent is doing right now, below the level of a graph step: a file it read, a command it
started, the last line that command printed.

Graph nodes are traced by `TraceRecorder.instrument_node`, which opens an activity scope for the
node it runs; code deep inside a node (the table reader, the command runner) calls `report` without
knowing about the recorder. Outside a scope `report` does nothing, so tests and library use are
unchanged. Reporting is observability: an error in the sink never reaches the caller.

Event types (all in the node that was running):
  llm.started    {role, model, label}  -- a model call began (lean path; the graph path records its own)
  llm.returned   {label, duration_ms, tokens?, error?}
  file.read      {label, path, rows?, columns?, error?, preview?}  -- preview: only its first bytes were looked at
  tool.command   {command, cwd, dry_run}
  tool.output    {line, stream}        -- the latest line a running command printed, throttled
  tool.exited    {exit_code, duration_ms, output, errors, timed_out}  -- output/errors: the last lines
                 it printed (40 / 20 lines, at most 4,000 characters each); exit_code is None on a timeout
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock

__all__ = ["activity_scope", "report", "shown_path"]

_LOCK = Lock()  # model calls run two at a time (lean.decide); the trace chain takes one event at a time
_SINK: ContextVar[Callable[[str, dict], None] | None] = ContextVar("netzoo_activity_sink", default=None)


@contextmanager
def activity_scope(sink: Callable[[str, dict], None]) -> Iterator[None]:
    token = _SINK.set(sink)
    try:
        yield
    finally:
        _SINK.reset(token)


def report(event_type: str, payload: dict) -> None:
    sink = _SINK.get()
    if sink is None:
        return
    try:
        with _LOCK:
            sink(event_type, payload)
    except Exception:  # noqa: BLE001 - a view must never break a turn
        return


def shown_path(path: str) -> str:
    """A path as the person can find it: relative to the project folder when it is inside it (the
    container mounts the project at /work, which means nothing on the person's own computer)."""
    from pathlib import Path

    from .settings import PROJECT_ROOT

    text = str(path or "")
    try:
        candidate = Path(text)
        if candidate.is_absolute():
            return str(candidate.resolve().relative_to(PROJECT_ROOT.resolve()))
    except (ValueError, OSError):
        pass
    return text
