"""Reasoning models get room before their answer in every reading call (2026-11-27, particle-1 in the app).

The compose default NETZOO_ROUTER_MAX_TOKENS=1200 cut off the capability check (~1.8k reasoning + ~3k reply) when the
check shared the study-purpose model's LLM; the confirmed data turn then read "The LLM router was unavailable".
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.graph.lean_call import reading_cap, reasoning_model  # noqa: E402


def test_reasoning_and_free_models_get_at_least_6000():
    assert reading_cap("particle-ai/particle-1", 1200) == 6000
    assert reading_cap("vendor/some-model:free", 800) == 6000
    assert reading_cap("particle-ai/particle-1", 9000) == 9000  # a larger configured cap stands
    assert reading_cap("openai/gpt-4o-mini", 1200) == 1200
    assert reasoning_model("openai/gpt-4o-mini,particle-ai/particle-1")


