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
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

__all__ = ["SWITCHES", "Switch", "check_environment", "code_version", "on", "warm_code_version", "snapshot", "snapshot_sha256", "value"]

_ON_OFF = ("on", "off")
LEAN_RULE_IDS = ("R6b", "R20", "R0", "R12", "R4", "R1", "R11", "R13", "R14", "R2", "R3", "R5", "R8", "R19", "R9", "R10", "R1b", "R6",
                 "R17", "R15")
"""The lean decider's rules in the order they run (`lean.rules.RULES`, then R17 and R15 in `lean.decide`), for
NETZOO_LEAN_RULES_OFF; kept here so reading a switch imports no decider code (tests check the two agree)."""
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
    Switch("NETZOO_LEAN_SCOPE", "six", ("six", "all"), "the workflows the lean decider sees"),
    Switch("NETZOO_LEAN_RESULT_CHECK", "on", _ON_OFF, "R6: the blind reading of the results asked for"),
    Switch("NETZOO_LEAN_EXPLAIN_SCOPE", "on", _ON_OFF, "EXPLAIN reads the six-package card and KNOWN_LIMITATIONS"),
    Switch("NETZOO_LEAN_CONDITION_CHECK", "on", _ON_OFF, "R15: contract conditions the request leaves unstated are asked"),
    Switch("NETZOO_CONVERSATION_BRIEF", "on", _ON_OFF, "a follow-up's lean call reads the task's brief (phase 7.1)"),
    Switch("NETZOO_MEMORY", "on", _ON_OFF, "long-term memory: episodes read and written, profile preferences applied"),
    Switch("NETZOO_LEAN_RULES_OFF", "", (), "lean rules left out, comma-separated ids (ablation only; none in use)"),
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
    if not switch.values:  # a list of rule ids: each must be a registered rule (phase 5)
        canonical = {rule_id.upper(): rule_id for rule_id in LEAN_RULE_IDS}  # "r1b" is R1b
        ids = [item.strip().upper() for item in raw.split(",") if item.strip()]
        if unknown := [item for item in ids if item not in canonical]:
            raise ValueError(f"{name} names unknown rules: {', '.join(unknown)}")
        return ",".join(canonical[item] for item in ids)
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


_CODE_VERSION_LOCK = threading.Lock()


def code_version() -> dict[str, object]:
    """The git commit of the code this process loaded, and whether tracked files differed from it ("unknown" where
    git is not available, as in an image without it). Read once per process; a second caller waits for the first."""
    with _CODE_VERSION_LOCK:
        return _read_code_version()


def warm_code_version() -> None:
    """Read the code version in the background as the process starts.

    `git status` stats every tracked file (43k in this repository): about 1 s in the container on a cold file cache
    (5 s before the stat-check change below). Read at the first `run.started`, it held up every new session's first
    turn by that long, with nothing to show for it (2026-12-07). Read as the process starts, it also describes the
    code the process loaded, which is what it claims to.
    """
    threading.Thread(target=code_version, name="netzoo-code-version", daemon=True).start()


@lru_cache(maxsize=1)
def _read_code_version() -> dict[str, object]:
    root = Path(__file__).resolve().parents[2]
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                                timeout=5, check=True).stdout.strip()
        # Read-only, comparing only mtime and size: in the container the index's inode/device/owner data never
        # matches the mounted files, so a plain `git status` re-hashed all 43k tracked files (4-5 s) and rewrote the
        # index, which then made the host's own `git status` re-hash them in turn (2026-12-07: 5.2 s -> 1.1 s cold,
        # 0.03 s warm; the host's back to 0.1 s). A same-size edit within the same second would read as clean.
        dirty = bool(subprocess.run(["git", "--no-optional-locks", "-c", "core.checkStat=minimal",
                                     "-c", "core.trustctime=false", "-C", str(root),
                                     "status", "--porcelain", "--untracked-files=no"],
                                    capture_output=True, text=True, timeout=10, check=True).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return {"commit": "unknown", "dirty": None}
    return {"commit": commit, "dirty": dirty}
