"""Observed failure patterns, replayed offline; not live-model accuracy claims."""


from netzoo_agent_core.contracts import RequestedOutcome


def test_generation_schema_constrains_output_dependent_fields():
    schema = RequestedOutcome.model_json_schema()
    variants = {v["properties"]["artifact_type"]["const"]: v["properties"] for v in schema["anyOf"]}
    for artifact in ("sample_cluster_assignment", "sample_distance_matrix"):
        assert variants[artifact]["granularity"]["enum"] == ["aggregate", "unknown"]
        assert variants[artifact]["entity_types"]["items"]["enum"] == ["sample", "unknown"]
        assert variants[artifact]["regulator_types"]["maxItems"] == 0
        assert variants[artifact]["target_types"]["maxItems"] == 0
    assert "regulator_types" not in variants["regulatory_network"]


# The operation case runs as an execute request (Log 146): a guidance
# request's operation is erased before matching, so only a request whose
# operation is read still owes it a quote and an actionable repair for it.


# Two hypotheses (Log 215): root-level assumptions of a one-hypothesis draft are
# now nested into it before validation, the equivalent nesting the review
# contract already accepts; with two it is unknown which one they belong to.




