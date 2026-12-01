"""The extra token allowance a reading call after the decision may use (moved from graph/capability_check_call.py,
architecture repair stage 2, 2026-11-30: the normalization-needs reader is its only user since the capability check
went with the older routing path)."""

from __future__ import annotations

import os
from dataclasses import is_dataclass, replace
from types import SimpleNamespace

__all__ = ["CHECK_EXTRA_TOKENS", "spent", "with_reading_allowance"]

CHECK_EXTRA_TOKENS = 45_000


def with_reading_allowance(context, usage=None):
    """The context with the reading allowance added to the turn budget (Logs 394, 403). It tops up a turn whose earlier
    calls left too little, and never reopens a turn already spent (`spent`)."""
    if spent(usage):
        return context
    extra = int(os.environ.get("OPENROUTER_CAPABILITY_EXTRA_TOKENS", CHECK_EXTRA_TOKENS))
    budget = context.task_token_budget + extra
    return (replace(context, task_token_budget=budget) if is_dataclass(context)
            else SimpleNamespace(**{**vars(context), "task_token_budget": budget}))


def spent(usage) -> bool:
    """Harness repair A3: whether the turn's recorded calls reached the budget the last of them was given (a call
    refused at preflight also sets `budget_exhausted`, but spends nothing)."""
    return usage is not None and usage.budget_exhausted and usage.total_tokens >= usage.budget_tokens
