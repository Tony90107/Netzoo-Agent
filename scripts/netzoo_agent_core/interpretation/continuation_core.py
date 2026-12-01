"""The core call for a turn that continues a workflow the user picked (architecture repair stage 2, 2026-11-30).

The lean decider makes every other turn's call (`graph.lean_call`). A continuation's decision is planned by code from
the user's own choice (`graph.continuation_invocation`), so its call reads only that decision: no capability check,
fact agent or routing reading exists for it. This replaces `interpretation.core_decision.decide_core`, whose other
rules read those older readings, and its held-run rules a verdict no producer holds any more (the lean decider writes
`contract_rules`, a continuation `user_selected`). Its outcomes, in order:

1. DO -- a preparation or download step (`tool`).
2. DECLINE -- the request states a method combination no workflow implements (the two text boundaries), or nothing
   runs and the decision is unsupported (`routing_unsupported`).
3. CLARIFY -- nothing runs and nothing was routed (a stale or invalid continuation): the goal is asked.
4. DO -- otherwise: the workflow it runs, `run_allowed` only for a run the verdict approves.
"""

from __future__ import annotations

from workflow_registry import OUTPUT_CAPABILITIES, workflow_name

from ..capability_sheet import produced_text
from ..contracts.capability_check import APPROVING_RUN_VERDICTS
from ..contracts.core_decision import ClarifyNeed, CoreDecision, DeclinedPart

__all__ = ["boundary", "continuation_core", "with_core"]

_TOOL_ACTIONS = frozenset({"download_string", "normalize_expression", "build_priors", "reduce_dimensions", "web_search",
                           "query_context7"})


def _routed(decision) -> list[str]:
    actions = [*decision.matched_actions, *decision.hypothesis_actions, *decision.recommended_actions]
    if decision.action not in ("no_tool", "", None):
        actions.insert(0, decision.action)
    return list(dict.fromkeys(workflow_name(action) for action in actions if action and action != "no_tool"))


def boundary(decision, task: str) -> tuple[str, str] | None:
    """The two text boundaries (a method combination no workflow implements), as DECLINE evidence."""
    from .concept_answers import render_cobra_expression_boundary, render_unsupported_algorithm_boundary

    if not task:
        return None
    if (text := render_unsupported_algorithm_boundary(task)) is not None:
        return "algorithm_boundary", text
    if (text := render_cobra_expression_boundary(task)) is not None:
        return "cobra_boundary", text
    return None


def _open_goal() -> ClarifyNeed:
    actions = [action for action in OUTPUT_CAPABILITIES if produced_text(action)] or list(OUTPUT_CAPABILITIES)
    return ClarifyNeed(missing="both", candidates=[workflow_name(action) for action in actions], question=(
        "Which of these results do you want, or what question should the analysis answer? And what data do you have "
        "(for example expression, motif and PPI priors, miRNAs, mutations, or a second omics layer)?"))


def continuation_core(decision, task: str = "", *, reason_code: str = "") -> CoreDecision:
    """The continued turn's call, read from its decision."""
    verdict = decision.run_verdict
    outcome = decision.requested_outcome
    evidence = {
        "action": decision.action, "match_status": decision.capability_match_status,
        "artifact_type": getattr(outcome, "artifact_type", None), "reason_code": reason_code,
        "run_verdict": None if verdict is None else {"verdict": verdict.verdict, "held": verdict.held},
    }

    def call(kind, basis, **fields) -> CoreDecision:
        return CoreDecision(kind=kind, basis=basis, evidence=evidence, **fields)

    if decision.action in _TOOL_ACTIONS:
        return call("DO", "tool", workflows=[workflow_name(decision.action)])
    running = decision.action.startswith("run_")
    if (found := boundary(decision, task)) is not None:
        return call("DECLINE", found[0], declined=[DeclinedPart(quote="", line=found[1])])
    if not running and decision.capability_match_status == "unsupported":
        return call("DECLINE", "routing_unsupported")
    if not running and not _routed(decision):
        return call("CLARIFY", "no_result_read", clarify=_open_goal())
    approved = running and verdict is not None and not verdict.held and verdict.verdict in APPROVING_RUN_VERDICTS
    return call("DO", "run" if running else "routed",
                workflows=[workflow_name(decision.action)] if running else _routed(decision), run_allowed=approved)


def with_core(decision, core: CoreDecision):
    """The decision a call leaves: a CLARIFY selects, refuses and runs nothing; the other kinds change nothing."""
    if core.kind != "CLARIFY":
        return decision.model_copy(update={"core": core})
    return decision.model_copy(update={
        "core": core, "action": "no_tool", "should_execute": False, "execution_requested": False,
        "intent_type": "answer_question", "matched_actions": [], "recommended_actions": [],
        "hypothesis_actions": [], "alternative_actions": [], "capability_match_status": "ambiguous",
        "clarification_question": core.clarify.question if core.clarify else None,
        "reason": "The request names no result yet; the goal is asked before any workflow is chosen."})
