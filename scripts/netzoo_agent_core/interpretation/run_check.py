"""Verdict layer step 1 (2026-10-12): what the capability check says about a run routing selected.

Feasibility eval 2026-10-12: the check reads only guidance turns, so all 8 run-path turns went unchecked,
and F32 ("only gene expression ... use SAMBAR for expression-based subtypes") was planned as an exact
SAMBAR run. Of 6,295 recorded sessions only 29 took the run path, so no held-out set measured it. Now
the check reads a run request too, and this verdict is recorded beside the run; a confirmed `gap` is answered
as a full gap instead of a planned run (`graph.router_invocation._with_run_check`).

Items 1-2 (2026-10-14): every other verdict that is not an approval holds the run too, and the verdict travels with
the decision as a `RunVerdict`, which the Plan Evaluator and the executor gate require (`run_approval_failures`).
"""

from __future__ import annotations

import hashlib

from workflow_registry import RUN_ACTIONS


__all__ = ["request_sha256", "run_approval_failures"]


def request_sha256(message: str) -> str:
    """The hash `RequestRequirements.source_sha256` binds a turn's requirements with."""
    return hashlib.sha256(message.encode("utf-8")).hexdigest()


def run_approval_failures(decision, user_message: str) -> list[str]:
    """Why a plan of `decision` may not run for `user_message`; [] when its capability verdict approves it.

    Only the analysis workflows (`RUN_ACTIONS`) are gated here; inspecting files, reading documents and the STRING
    download keep their own rules.
    """
    if decision.action not in RUN_ACTIONS:
        return []
    if decision.run_verdict is None:
        return ["no capability verdict was given for this run"]
    failures = decision.run_verdict.run_failures(decision.action, request_sha256(user_message))
    core = getattr(decision, "core", None)
    if core is not None and not core.run_allowed:  # core decision phase 3: the gates read the turn's call too
        failures.append(f"the turn's call ({core.kind}, {core.basis}) does not allow a run")
    return failures
