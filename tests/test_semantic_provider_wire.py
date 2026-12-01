"""Real SDK -> intercepted HTTP body; no network or model accuracy claims."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import SemanticInterpretation, SemanticReview  # noqa: E402
from netzoo_agent_core.contracts.artifact_semantics import ARTIFACT_SEMANTICS  # noqa: E402


@pytest.fixture(autouse=True)
def _disable_external_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")


@pytest.mark.parametrize("model", [SemanticInterpretation, SemanticReview])
def test_provider_wire_preserves_required_fields_in_every_artifact_branch(model):
    ChatOpenAI = pytest.importorskip("langchain_openai").ChatOpenAI
    import httpx
    from jsonschema import Draft202012Validator

    captured = []

    def handle(request):
        body = json.loads(request.content)
        captured.append(body)
        return httpx.Response(200, json={
            "id": "offline", "object": "chat.completion", "created": 0, "model": "offline",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "tool_calls": [{
                    "id": "one", "type": "function", "function": {
                        "name": model.__name__, "arguments": "{}",
                    },
                }],
            }}],
        })

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        llm = ChatOpenAI(model="openai/gpt-4o-mini", api_key="offline-test",
                         base_url="https://provider.invalid/v1", http_client=client, max_retries=0)
        result = llm.with_structured_output(model, method="function_calling", include_raw=True).invoke("Offline test")
    assert len(captured) == 1
    assert result["parsed"] is None and result["parsing_error"] is not None
    properties = captured[0]["tools"][0]["function"]["parameters"]["properties"]
    hypothesis = (properties["outcome_hypotheses"]["items"] if model is SemanticInterpretation
                  else properties["outcome_hypothesis"])
    outcome = hypothesis["properties"]["outcome"]
    assert set(outcome["required"]) == {"operation", "artifact_type", "granularity"}
    assert outcome["additionalProperties"] is False
    validator = Draft202012Validator(outcome)
    for branch in outcome["anyOf"]:
        # A model reading an artifact branch must still see all required fields.
        assert branch["type"] == "object"
        assert set(branch["required"]) == set(outcome["required"])
        assert set(branch["required"]) <= branch["properties"].keys()
        artifact = branch["properties"]["artifact_type"]["const"]
        operations = ARTIFACT_SEMANTICS[artifact].operations
        expected_operations = (
            sorted(operations | {"unknown"})
            if operations is not None
            else outcome["properties"]["operation"]["enum"]
        )
        assert branch["properties"]["operation"]["enum"] == expected_operations
        valid_operation = (
            next(value for value in expected_operations if value != "unknown")
            if operations is not None
            else "analyze"
        )
        granularities = ARTIFACT_SEMANTICS[artifact].granularities
        valid_granularity = (
            next(value for value in sorted(granularities) if value != "unknown")
            if granularities is not None
            else "aggregate"
        )
        valid = {
            "operation": valid_operation,
            "artifact_type": artifact,
            "granularity": valid_granularity,
        }
        validator.validate(valid)
        for field in outcome["required"]:
            assert not validator.is_valid({k: v for k, v in valid.items() if k != field})
    assert not validator.is_valid({"operation": "analyze", "artifact_type": "sample_cluster_assignment",
                                   "granularity": "sample_specific"})
    assert not validator.is_valid({"operation": "infer", "artifact_type": "sample_cluster_assignment",
                                   "granularity": "aggregate"})
    assert not validator.is_valid({"operation": "analyze", "artifact_type": "sample_cluster_assignment",
                                   "granularity": "aggregate", "entity_types": ["gene"]})


