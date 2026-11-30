"""Reasoning models get room before their answer in every reading call (2026-11-27, particle-1 in the app).

The compose default NETZOO_ROUTER_MAX_TOKENS=1200 cut off the capability check (~1.8k reasoning + ~3k reply) when the
check shared the study-purpose model's LLM; the confirmed data turn then read "The LLM router was unavailable".
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.graph import capability_check_call  # noqa: E402
from netzoo_agent_core.graph.lean_call import reading_cap, reasoning_model  # noqa: E402


def test_reasoning_and_free_models_get_at_least_6000():
    assert reading_cap("particle-ai/particle-1", 1200) == 6000
    assert reading_cap("vendor/some-model:free", 800) == 6000
    assert reading_cap("particle-ai/particle-1", 9000) == 9000  # a larger configured cap stands
    assert reading_cap("openai/gpt-4o-mini", 1200) == 1200
    assert reasoning_model("openai/gpt-4o-mini,particle-ai/particle-1")


def test_the_check_gets_its_own_cap_when_it_shares_a_reasoning_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_CAPABILITY_MODEL", "particle-ai/particle-1")
    monkeypatch.delenv("OPENROUTER_CAPABILITY_MAX_TOKENS", raising=False)
    built = []
    monkeypatch.setattr(capability_check_call, "_own_llm", lambda model, cap: built.append((model, cap)) or "own")
    shared = SimpleNamespace(study_purpose_llm="shared", semantic_model_name="particle-ai/particle-1")
    assert capability_check_call._check_model(shared) == ("particle-ai/particle-1", "own")
    assert built == [("particle-ai/particle-1", 16000)]
    monkeypatch.setenv("OPENROUTER_CAPABILITY_MODEL", "openai/gpt-4o-mini")
    same = SimpleNamespace(study_purpose_llm="shared", semantic_model_name="openai/gpt-4o-mini")
    assert capability_check_call._check_model(same) == ("openai/gpt-4o-mini", "shared")  # not a reasoning model
