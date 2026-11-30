"""A provider that refuses a strict tool schema is asked again without strict mode (2026-11-27, Particle AI)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.graph import strict_fallback  # noqa: E402
from netzoo_agent_core.graph.strict_fallback import STRICT_REFUSED, structured  # noqa: E402

REFUSAL = ("Error code: 400 - {'error': {'message': 'Provider returned error', 'metadata': {'raw': "
           "'{\"error\":{\"code\":\"unsupported_strict_tool_schema\"}}'}}}")


class FakeLLM:
    def __init__(self, name, refuse_strict=True, error=REFUSAL):
        self.model_name, self.refuse_strict, self.error, self.calls = name, refuse_strict, error, []

    def with_structured_output(self, schema, *, method, include_raw, strict):
        llm = self

        class Adapter:
            def invoke(self, messages):
                llm.calls.append(strict)
                if strict and llm.refuse_strict:
                    raise RuntimeError(llm.error)
                return {"parsed": "ok", "strict": strict}

        return Adapter()


@pytest.fixture(autouse=True)
def clean():
    STRICT_REFUSED.clear()
    yield
    STRICT_REFUSED.clear()


def test_a_refused_strict_schema_is_retried_plain_and_remembered():
    llm = FakeLLM("vendor/model-a")
    assert structured(llm, dict).invoke([]) == {"parsed": "ok", "strict": False}
    assert structured(llm, dict).invoke([]) == {"parsed": "ok", "strict": False}
    assert llm.calls == [True, False, False]  # the second call skips the refused strict attempt


def test_a_model_that_accepts_strict_mode_keeps_it():
    llm = FakeLLM("openai/gpt-4o-mini", refuse_strict=False)
    assert structured(llm, dict).invoke([])["strict"] is True and llm.calls == [True]


def test_other_errors_are_not_retried():
    llm = FakeLLM("vendor/model-b", error="Error code: 429 - rate limited")
    with pytest.raises(RuntimeError, match="429"):
        structured(llm, dict).invoke([])
    assert llm.calls == [True] and not STRICT_REFUSED
    assert strict_fallback.strict_refused(RuntimeError(REFUSAL))


def test_a_refusal_named_only_in_the_error_body_is_recognised():
    """The app container's SDK: str() is "Error code: 400 - Provider returned error"; the code is in the body."""
    class ProviderError(Exception):
        body = {"message": "Provider returned error", "code": 400,
                "metadata": {"provider_name": "Particle AI", "provider_error_code": "unsupported_strict_tool_schema"}}

    error = ProviderError("Error code: 400 - Provider returned error")
    assert strict_fallback.strict_refused(error)
    wrapped = RuntimeError("Error code: 400 - Provider returned error")
    wrapped.__cause__ = error
    assert strict_fallback.strict_refused(wrapped)
    assert not strict_fallback.strict_refused(RuntimeError("Error code: 400 - Provider returned error"))
