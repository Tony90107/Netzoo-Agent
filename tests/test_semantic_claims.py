"""Offline semantic contract and production routing checks; no model-quality claims."""

from copy import deepcopy
from pathlib import Path
import json
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from pydantic import ValidationError
from workflow_registry import OUTPUT_CAPABILITIES
from netzoo_agent_core.contracts.semantic_claims import (
    Support,
    SemanticClaims,
    SemanticClaimRepair,
)
from netzoo_agent_core.contracts.outcomes import SemanticInterpretation

TASK = (
    "if i want to get sample specific mi-rna regulator network ,what tools do i need?"
)


def claim(value, quote=None):
    return {
        "value": value,
        "support": {
            "source": "explicit" if quote else "inferred",
            "text_span": quote,
            "rationale": "The requested network requires inference.",
        },
    }


def payload():
    return {
        "request_mode": "guidance",
        "semantic_goal": "Individual miRNA regulatory networks",
        "outcome_hypotheses": [
            {
                "confidence": 0.9,
                "outcome": {
                    "operation": claim("infer"),
                    "artifact_type": claim("regulatory_network", "regulator network"),
                    "granularity": claim("sample_specific", "sample specific"),
                    "entity_types": [],
                    "regulator_types": [claim("mirna", "mi-RNA")],
                },
            }
        ],
    }


class Adapter:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def invoke(self, messages):
        self.calls.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return deepcopy(self.reply)


class Recorder:
    def __init__(self):
        self.events = []

    def append(self, run_id, event, node, data):
        self.events.append((event, data))


def context(first, second):
    return SimpleNamespace(
        semantic_claims=True,
        semantic_interpreter=Adapter(first),
        semantic_reviewer=Adapter(second),
        semantic_patcher=Adapter(second),
        recorder=Recorder(),
        project_policy=SimpleNamespace(
            workflows={
                k: SimpleNamespace(output_capability=v)
                for k, v in OUTPUT_CAPABILITIES.items()
            }
        ),
        semantic_model_name="offline",
        task_token_budget=100000,
        router_max_tokens=2000,
        price_catalog=None,
    )


def test_provider_cannot_write_a_second_evidence_value():
    data = payload()
    data["outcome_hypotheses"][0]["outcome"]["granularity"]["support"]["value"] = (
        "aggregate"
    )
    with pytest.raises(ValidationError):
        SemanticClaims.model_validate(data)


def test_explicit_quote_is_required_at_schema_boundary():
    data = payload()
    data["outcome_hypotheses"][0]["outcome"]["granularity"]["support"]["text_span"] = (
        None
    )
    with pytest.raises(ValidationError):
        SemanticClaims.model_validate(data)


@pytest.mark.parametrize("missing", [True, False])
def test_every_claim_requires_support_at_provider_boundary(missing):
    data = payload()
    operation = data["outcome_hypotheses"][0]["outcome"]["operation"]
    if missing:
        operation.pop("support")
    else:
        operation["support"] = None

    with pytest.raises(ValidationError):
        SemanticClaims.model_validate(data)


def test_explicit_quote_requirement_is_visible_in_provider_json_schema():
    schema = Support.model_json_schema()
    variants = {
        branch["properties"]["source"]["enum"][0]: branch
        for branch in schema["anyOf"]
    }

    assert "text_span" in variants["explicit"]["required"]
    assert variants["explicit"]["properties"]["text_span"]["type"] == "string"
    assert "text_span" not in variants["inferred"]["required"]


def test_strict_provider_schema_keeps_inferred_support_satisfiable():
    from jsonschema import Draft202012Validator
    from langchain_core.utils.function_calling import convert_to_openai_tool

    schema = convert_to_openai_tool(SemanticClaims, strict=True)["function"][
        "parameters"
    ]
    support = schema["properties"]["outcome_hypotheses"]["items"]["properties"][
        "outcome"
    ]["properties"]["operation"]["properties"]["support"]

    validator = Draft202012Validator(support)
    validator.validate(
        {
            "source": "inferred",
            "rationale": "Network inference is entailed by the requested artifact.",
        }
    )
    validator.validate(
        {
            "source": "explicit",
            "text_span": "sample specific",
            "rationale": "The request states this granularity.",
        }
    )


def test_unknown_and_not_applicable_support_do_not_become_scientific_evidence():
    data = payload()
    outcome = data["outcome_hypotheses"][0]["outcome"]
    outcome.update(
        operation=claim("unknown"),
        artifact_type=claim("unknown"),
        granularity=claim("not_applicable"),
        input_artifacts=[],
        entity_types=[],
        regulator_types=[],
        target_types=[],
        unresolved_dimensions=[],
    )

    hypothesis = SemanticClaims.model_validate(data).to_internal().outcome_hypotheses[0]

    assert hypothesis.evidence == []


def test_atomic_repair_preserves_other_fields_and_hypotheses():
    original = payload()
    original["outcome_hypotheses"].append(deepcopy(original["outcome_hypotheses"][0]))
    base = SemanticClaims.model_validate(original)
    repair = SemanticClaimRepair.model_validate(
        {
            "hypothesis_index": 1,
            "outcome": {"granularity": claim("aggregate", "network")},
        }
    )
    updated = repair.apply(base)
    assert updated.outcome_hypotheses[0] == base.outcome_hypotheses[0]
    assert base.model_dump() == SemanticClaims.model_validate(original).model_dump()
    internal = updated.to_internal().outcome_hypotheses[1]
    assert internal.outcome.granularity == "aggregate"
    assert [e.value for e in internal.evidence if e.dimension == "granularity"] == [
        "aggregate"
    ]


def test_repair_rejects_unknown_index():
    repair = SemanticClaimRepair.model_validate(
        {"hypothesis_index": 1, "outcome": {}}
    )
    with pytest.raises(ValueError):
        repair.apply(SemanticClaims.model_validate(payload()))


def test_repair_cannot_express_a_repeated_hypothesis_index():
    """The live failure: one outcome restated under index 0 two or three times."""
    repeated = {"repairs": [
        {"hypothesis_index": 0, "outcome": {}},
        {"hypothesis_index": 0, "outcome": {}},
    ]}
    with pytest.raises(ValidationError):
        SemanticClaimRepair.model_validate(repeated)
    schema = json.dumps(SemanticClaimRepair.model_json_schema())
    assert '"repairs"' not in schema
    assert SemanticClaimRepair.model_json_schema()["properties"]["hypothesis_index"]["type"] == "integer"


def legacy_context(first, second, *, policy="when_needed"):
    from netzoo_agent_core.llm import build_semantic_interpreter_prompt

    ctx = context(first, second)
    ctx.semantic_claims = False
    ctx.review_policy = policy
    ctx.semantic_prompt = build_semantic_interpreter_prompt()
    return ctx


def legacy_payload():
    return SemanticClaims.model_validate(payload()).to_internal().model_dump()


def test_default_schema_and_experimental_schema_remain_separate_in_factory(monkeypatch):
    import netzoo_agent_core.graph.factory as factory
    from netzoo_agent_core.contracts.outcomes import (
        SemanticPatch,
        SemanticReview,
    )

    bindings = []

    class Provider:
        def with_structured_output(self, schema, **kwargs):
            bindings.append((schema, kwargs))
            return schema

    monkeypatch.setenv("NETZOO_ROUTER_MODEL_ALLOWLIST", "offline")
    monkeypatch.setenv("NETZOO_RESPONSE_MODEL_ALLOWLIST", "offline")
    monkeypatch.setattr(factory, "build_llm", lambda *a, **kw: Provider())
    monkeypatch.setattr(factory, "compile_graph", lambda ctx, **kwargs: ctx)
    ctx = factory.build_graph("offline", 0, router_model_name="offline")
    assert not ctx.semantic_claims and ctx.review_policy == "when_needed"
    assert (ctx.semantic_interpreter, ctx.semantic_reviewer, ctx.semantic_patcher) == (
        SemanticInterpretation,
        SemanticReview,
        SemanticPatch,
    )
    experimental = factory.build_graph(
        "offline", 0, router_model_name="offline", semantic_contract="claims"
    )
    assert (
        experimental.semantic_claims
        and experimental.semantic_interpreter is SemanticClaims
    )
    claims_bindings = [kwargs for schema, kwargs in bindings if schema is SemanticClaims]
    assert claims_bindings and all(kwargs.get("strict") is True for kwargs in claims_bindings)


# --- structured repair feedback for ontology rejections -------------------

SUBTYPE_TASK = (
    "Previously I ran PANDA on an expression matrix. This time I want to cluster "
    "patients into subtypes from somatic mutation data. Which workflow? Advice only."
)


def _mutation_as_result():
    """The traced claims shape: the input artifact written as the result."""
    return {
        "request_mode": "guidance",
        "semantic_goal": "Subtype patients from mutations",
        "outcome_hypotheses": [{
            "confidence": 0.9,
            "outcome": {
                "operation": claim("analyze", "cluster patients"),
                "artifact_type": claim("mutation_matrix", "somatic mutation data"),
                "granularity": claim("sample_specific", "cluster patients into subtypes"),
                "input_artifacts": [claim("mutation_matrix", "somatic mutation data")],
                "entity_types": [claim("sample", "patients")],
            },
        }],
    }


def _diagnostics(messages):
    return json.loads(messages[-1].content.split("\n", 1)[1])


