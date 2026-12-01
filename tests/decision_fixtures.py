"""Decisions for SPONGE and the normalizations built the way the lean decider builds them (graph/lean_call.py
`_do_decision`), for tests of what comes after the decision. They replace the old routing path's prior_decision and
normalization_decision (removed with it, architecture repair stage 2, 2026-11-30); the steps after the first come
from the request's words here, where the lean decider takes them from its form."""

from __future__ import annotations


def prior_decision(task: str, interpretation=None):
    """build_priors for this request, or None when it is not one."""
    from netzoo_agent_core.prior_request import build_prior_decision, chained_action, prior_requested

    return build_prior_decision(task, chained_action(task)) if prior_requested(task, interpretation) else None


def normalization_decision(task: str):
    """normalize_expression with the method the request names, or SNAIL by default."""
    from netzoo_agent_core.contracts.normalization import NormalizationChoice
    from netzoo_agent_core.normalization_request import build_normalization_decision, method_named

    method = method_named(task)
    return build_normalization_decision(task, method or "snail", NormalizationChoice(source="named" if method else "default"))
