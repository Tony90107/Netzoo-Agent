"""Every behaviour switch the agent reads, declared once (architecture repair phase 2, 2026-11-30).

Before, 26 switches were read in 25 places, each with its own parser ("1" turned some on and left others off) and its
own default; the code's defaults (mostly off) differed from docker-compose's (mostly on) and from the app's .env, so a
test, a host run and the app ran different decision paths. Here each switch has one default -- the value the shipped
app runs with -- one parser, and the allowed values. docker-compose passes a switch only when .env sets it (an empty
value is the default), tests start from these defaults (tests/conftest.py), and each run records the values it ran
with (`snapshot`, in the trace's run.started event and in the evaluation manifests).

`value` and `on` read the environment on every call, so a test's monkeypatch and a .env change both apply. A value
outside the allowed ones is an error (`check_environment` refuses to start), never read as "off".
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

__all__ = ["SWITCHES", "Switch", "check_environment", "code_version", "on", "snapshot", "snapshot_sha256", "value"]

_ON_OFF = ("on", "off")
_MODES = ("on", "shadow", "off")  # shadow: read and recorded, never applied
_TRUE = frozenset({"on", "1", "true", "yes", "always"})
_FALSE = frozenset({"off", "0", "false", "no", "disabled"})


@dataclass(frozen=True)
class Switch:
    name: str
    default: str
    values: tuple[str, ...]
    what: str


SWITCHES: dict[str, Switch] = {switch.name: switch for switch in (
    # The decision path.
    Switch("NETZOO_LEAN_DECIDER", "on", _ON_OFF, "the lean decider answers the turn (graph/lean_call.py)"),
    Switch("NETZOO_LEAN_SCOPE", "six", ("six", "all"), "the workflows the lean decider sees"),
    Switch("NETZOO_LEAN_RESULT_CHECK", "on", _ON_OFF, "R6: the blind reading of the results asked for"),
    Switch("NETZOO_LEAN_EXPLAIN_SCOPE", "on", _ON_OFF, "EXPLAIN reads the six-package card and KNOWN_LIMITATIONS"),
    Switch("NETZOO_LEAN_CONDITION_CHECK", "on", _ON_OFF, "R15: contract conditions the request leaves unstated are asked"),
    # Layers of the older routing path (it answers continuations, comparisons and a failed lean call).
    Switch("NETZOO_JEV_GUARD", "on", _MODES, "Jev guard on the core decision"),
    Switch("NETZOO_JEV_OVERLAP", "on", _MODES, "Jev re-read of overlapping memberships"),
    Switch("NETZOO_JEV_FORMS", "on", _MODES, "Jev read of the data forms"),
    Switch("NETZOO_JEV_SETTINGS", "off", _MODES, "closed settings read (experiment, never shipped on)"),
    Switch("NETZOO_SETTING_RETYPE", "on", _ON_OFF, "settings typed as the wrong kind are retyped"),
    Switch("NETZOO_COUNT_ANSWERS", "on", _MODES, "a No to 'at least N samples?' is read"),
    Switch("NETZOO_NO_REASK", "on", _MODES, "a doubt an answer settled is not asked again"),
    Switch("NETZOO_AGENT_ANSWERS", "on", _MODES, "answers to agent questions on code-anchored contract lines"),
    Switch("NETZOO_REREAD_TAILS", "off", _ON_OFF, "re-read tails matching nothing are dropped (experiment)"),
    Switch("NETZOO_REGULATOR_SCOPE", "on", _ON_OFF, "a TF-only request does not tie with the miRNA extension"),
    Switch("NETZOO_NAMED_RUN_SENTENCE", "on", _ON_OFF, "a workflow named in the run sentence is the one run"),
    Switch("NETZOO_GENERAL_BACKGROUND", "on", _ON_OFF, "background and the nearest workflow on unverified refusals"),
    Switch("NETZOO_CHECK_SCHEMA", "1", ("1", "2", "3"), "capability-check schema version"),
    Switch("NETZOO_FACT_MODEL", "router", ("router", "check"), "which model reads the facts"),
    # Replies, the app and the MCP server.
    Switch("NETZOO_ANSWER_BUTTONS", "on", _ON_OFF, "a question's answers as buttons"),
    Switch("NETZOO_AUTO_TITLE", "on", _ON_OFF, "a model names each new session"),
    Switch("NETZOO_GENE_ONLINE_LOOKUP", "auto", ("auto", "on", "off"), "gene identifiers checked online"),
    Switch("NETZOO_MCP_EXECUTE", "off", _ON_OFF, "the MCP server may run a previewed plan (authority: off by default)"),
)}


def value(name: str) -> str:
    """The switch's value: the environment's when set, else its default. A value it does not allow raises."""
    switch = SWITCHES[name]
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return switch.default
    if "on" in switch.values and raw in _TRUE:
        return "on"
    if "off" in switch.values and raw in _FALSE:
        return "off"
    if raw in switch.values:
        return raw
    raise ValueError(f"{name}={raw!r} is not one of: {', '.join(switch.values)}")


def on(name: str) -> bool:
    return value(name) == "on"


def check_environment() -> None:
    """Fail closed at start: every switch the environment sets has an allowed value."""
    problems = []
    for name in SWITCHES:
        try:
            value(name)
        except ValueError as error:
            problems.append(str(error))
    if problems:
        raise ValueError("Invalid NetZoo switch settings: " + "; ".join(problems))


def snapshot() -> dict[str, str]:
    """Every switch's value in this process now, by name."""
    return {name: value(name) for name in sorted(SWITCHES)}


def snapshot_sha256(values: dict[str, str] | None = None) -> str:
    return hashlib.sha256(json.dumps(values or snapshot(), sort_keys=True).encode()).hexdigest()


@lru_cache(maxsize=1)
def code_version() -> dict[str, object]:
    """The git commit of the code this process loaded, and whether tracked files differed from it ("unknown" where
    git is not available, as in an image without it)."""
    root = Path(__file__).resolve().parents[2]
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                                timeout=5, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                                    capture_output=True, text=True, timeout=10, check=True).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return {"commit": "unknown", "dirty": None}
    return {"commit": commit, "dirty": dirty}
