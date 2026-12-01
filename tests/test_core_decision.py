"""Core decision spec, phase 0: `decide_core` names the turn's four-way call from its final decision (shadow).

Offline check before wiring: on m3's 150 labelled sessions the shadow call matched the labelled takeaway in 115;
most of the rest are replies that asked a question from a path the decision does not record (research log).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.capability_check import (  # noqa: E402
    CapabilityCheck, CheckedRequirement,
)


def _row(status, delivered=(), kind="result", **extra):
    return CheckedRequirement(quote="a network", kind=kind, status=status, delivered_by=list(delivered), **extra)


def _decision(action="no_tool", rows=None, **extra):
    check = None if rows is None else CapabilityCheck(requirements=rows, **{
        k: extra.pop(k) for k in ("full_gap", "provisional", "unavailable") if k in extra})
    fields = {"confidence": 0.9, **extra}
    return TaskDecision(action=action, in_scope=True, should_execute=action != "no_tool", reason="r",
                        capability_check=check, **fields)


# Phase 1 (spec section 5): a request that names no result is CLARIFY, asked before any workflow is chosen.

def _goal_check(goal, quote, rows=None, **extra):
    return CapabilityCheck(requirements=rows if rows is not None else [_row("not_available")], goal=goal,
                           goal_quote=quote, **extra)


def _with_check(check, **extra):
    fields = {"confidence": 0.9, **extra}
    return TaskDecision(action=fields.pop("action", "no_tool"), in_scope=True, should_execute=False, reason="r",
                        capability_check=check, **fields)


# Phase 3 (sections 4.3, 7): a call that is not DO is answered by its one view; the gates read the call.


def test_the_view_record_marks_a_reply_that_is_not_its_calls():
    from types import SimpleNamespace
    from netzoo_agent_core.graph.context import record_core_view

    events = []
    context = SimpleNamespace(recorder=SimpleNamespace(append=lambda run, kind, node, payload: events.append((kind, payload))))
    state = {"decision": {"core": {"kind": "DO", "basis": "routed"}}}
    record_core_view(context, state, {"reply_kind": "capability_check_gap"})
    record_core_view(context, state, {"reply_kind": "verified_guidance"})
    assert [payload["mismatch"] for kind, payload in events if kind == "core.view"] == [True, False]
    # Each reply is also described in plain English for the desktop Description view.
    assert [kind for kind, _ in events].count("operation.summary") == 2


# Rounds p4b and p4c: the calls both rounds got wrong (research log RESULTS-BOTH-WRONG.md).


def test_only_the_registered_spelling_names_a_method():
    from netzoo_agent_core.method_names import workflows_in

    assert workflows_in("Should I be using COBRA or CONDOR on our cohort?") == ["COBRA", "CONDOR"]
    assert workflows_in("PANDA or LIONESS or something; LIONESS-PUMA per sample") == ["PANDA", "LIONESS", "LIONESS-PUMA"]
    assert workflows_in("the panda cohort, LIONESS-OTTER networks") == []


# Phase 5a (spec 13.2): routing that found no research choice does not hide a confirmed unclear goal.

def _failed(check):
    return _with_check(check, confidence=0.0, match_basis="provider_unavailable", capability_match_status="ambiguous")


