"""Behaviour switches are declared once (netzoo_agent_core.switches, architecture repair phase 2, 2026-11-30): one parser,
one default each -- the shipped configuration -- and no other place that reads or restates them."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core import switches  # noqa: E402
from netzoo_agent_core.switches import SWITCHES, check_environment, on, snapshot, snapshot_sha256, value  # noqa: E402


def test_one_parser_for_every_switch(monkeypatch):
    for word in ("on", "1", "TRUE", "yes", " On "):
        monkeypatch.setenv("NETZOO_LEAN_DECIDER", word)
        assert value("NETZOO_LEAN_DECIDER") == "on"
    for word in ("off", "0", "false", "No"):
        monkeypatch.setenv("NETZOO_JEV_GUARD", word)  # a mode switch takes the same words (before, "1" left it off)
        assert value("NETZOO_JEV_GUARD") == "off"
    monkeypatch.setenv("NETZOO_JEV_GUARD", "shadow")
    assert value("NETZOO_JEV_GUARD") == "shadow" and not on("NETZOO_JEV_GUARD")
    monkeypatch.setenv("NETZOO_LEAN_SCOPE", "")
    assert value("NETZOO_LEAN_SCOPE") == "six"  # empty, as docker-compose passes an unset one, is the default
    monkeypatch.setenv("NETZOO_GENE_ONLINE_LOOKUP", "disabled")
    assert value("NETZOO_GENE_ONLINE_LOOKUP") == "off"


def test_a_value_a_switch_does_not_allow_stops_the_start(monkeypatch):
    monkeypatch.setenv("NETZOO_LEAN_SCOPE", "everything")
    with pytest.raises(ValueError, match="NETZOO_LEAN_SCOPE"):
        value("NETZOO_LEAN_SCOPE")
    with pytest.raises(ValueError, match="Invalid NetZoo switch settings"):
        check_environment()
    monkeypatch.setenv("NETZOO_LEAN_SCOPE", "all")
    check_environment()


def test_defaults_are_the_shipped_configuration():
    assert all(switch.default in switch.values for switch in SWITCHES.values())
    shipped_on = ("NETZOO_LEAN_DECIDER", "NETZOO_LEAN_CONDITION_CHECK", "NETZOO_JEV_GUARD", "NETZOO_SETTING_RETYPE",
                  "NETZOO_GENERAL_BACKGROUND", "NETZOO_NO_REASK", "NETZOO_ANSWER_BUTTONS")
    assert all(SWITCHES[name].default == "on" for name in shipped_on)
    assert SWITCHES["NETZOO_MCP_EXECUTE"].default == "off"  # authority to run stays off unless the user turns it on
    # Tests start from the defaults (conftest), except the two that would reach the network.
    network = {"NETZOO_GENE_ONLINE_LOOKUP": "off", "NETZOO_AUTO_TITLE": "off"}
    assert snapshot() == {name: network.get(name, switch.default) for name, switch in sorted(SWITCHES.items())}


def test_compose_and_env_example_never_restate_a_default():
    compose = (ROOT / "docker-compose.yml").read_text()
    example = (ROOT / ".env.example").read_text()
    for name, switch in SWITCHES.items():
        assert re.search(rf"^\s+{name}: \$\{{{name}:-\}}$", compose, re.M), f"{name}: pass it as ${{{name}:-}}"
        assert not re.search(rf"^{name}=", example, re.M), f"{name} is set in .env.example; comment it out"
        assert re.search(rf"^# {name}={re.escape(switch.default)}\b", example, re.M), f"{name}: document its default"


def test_no_switch_is_read_from_the_environment_anywhere_else():
    names = "|".join(SWITCHES)
    pattern = re.compile(rf"(?:environ\.get|getenv|environ\[)\(?\s*[\"'](?:{names})[\"']")
    found = [f"{path.relative_to(ROOT)}:{number}" for path in (ROOT / "scripts").rglob("*.py")
             if path.name != "switches.py"
             for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1) if pattern.search(line)]
    assert found == []


def test_each_run_records_the_switches_and_the_code_it_ran():
    from netzoo_agent_core.tracing import TraceRecorder

    class Store:
        events = []

        def start_run(self, manifest):
            return "run-1"

        def append(self, run_id, event_type, node, payload, **options):
            self.events.append((event_type, payload))

    store = Store()
    TraceRecorder(store).start_run(session_id="s", profile_id="p")
    event, payload = store.events[0]
    assert event == "run.started" and payload["switches"] == snapshot()
    assert payload["switches_sha256"] == snapshot_sha256() and set(payload["code"]) == {"commit", "dirty"}
    assert switches.code_version()["commit"] != ""
