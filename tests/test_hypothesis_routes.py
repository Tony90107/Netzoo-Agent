"""Log 248: readings that would collapse into one workflow are answered one by one."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.contracts import TaskDecision  # noqa: E402

ROOT = Path(__file__).parents[1]
POLICY = ProjectPolicyLoader(ROOT).load()

TASK = (
    "We have expression data from drug-resistant and sensitive cell lines. One hypothesis is "
    "that transcription factors rewire their target genes; the other is that microRNAs "
    "silence the genes. For each hypothesis, what workflow should we build?"
)


def evidence(dimension, value, span=None):
    return {"dimension": dimension, "value": value, "source": "explicit" if span else "inferred",
            "text_span": span, "rationale": "Scripted."}


def reading(artifact, inputs, regulators=(), granularity="sample_specific", quote=None, entities=None):
    items = [evidence("artifact_type", artifact, quote)] if quote else []
    return {
        "outcome": {"operation": "infer", "input_artifacts": list(inputs), "artifact_type": artifact,
                    "entity_types": entities or [*regulators, "gene"],
                    "regulator_types": list(regulators),
                    "target_types": ["gene"] if regulators else [], "granularity": granularity},
        "confidence": 0.8, "evidence": items,
    }


def decision(hypotheses, *, status="exact", matched=(), tied=(), action="no_tool"):
    return TaskDecision.model_validate({
        "action": action, "in_scope": True, "should_execute": False, "confidence": 0.9, "reason": "Scripted.",
        "capability_match_status": status, "matched_actions": list(matched),
        "hypothesis_actions": list(tied), "outcome_hypotheses": hypotheses,
    })


TF = reading("regulatory_network", ["expression_matrix"], ["tf"],
             quote="transcription factors rewire their target genes")
MIRNA = reading("regulatory_network", [], ["mirna"], quote="microRNAs silence the genes")


# Log 250: one reading whose inputs no workflow takes together is split by input.
SUBTYPE_TASK = ("This time we have whole-exome somatic mutation profiles and transcript expression. "
                "How should we subtype tumours?")


def subtype_reading(inputs):
    item = reading("sample_cluster_assignment", inputs, granularity="aggregate", entities=["sample"])
    item["outcome"]["operation"] = "analyze"
    item["evidence"] = [evidence("input_artifact", "mutation_matrix", "whole-exome somatic mutation"),
                        evidence("input_artifact", "expression_matrix", "transcript expression")]
    item["evidence"] = [e for e in item["evidence"] if e["value"] in inputs]
    return item


def test_compositions_name_only_registered_workflows_and_are_never_capabilities():
    from workflow_registry import GUIDANCE_COMPOSITIONS, OUTPUT_CAPABILITIES
    from netzoo_agent_core.contracts.artifact_semantics import ARTIFACT_SEMANTICS
    for (artifact, source), composition in GUIDANCE_COMPOSITIONS.items():
        assert artifact in ARTIFACT_SEMANTICS and source in ARTIFACT_SEMANTICS
        # A composition exists only where no registered workflow reaches the result.
        assert not any(
            artifact in {*c.produced_artifacts, c.artifact_type} and source in c.input_artifacts
            and source not in c.incompatible_input_artifacts
            for c in OUTPUT_CAPABILITIES.values()
        )
        for action, _ in composition.sources:
            assert action in OUTPUT_CAPABILITIES
            assert source in OUTPUT_CAPABILITIES[action].input_artifacts


MODULE_TASK = (
    "We have transcriptomic data, TF motifs and protein interactions. One camp wants the most "
    "accurate TF-gene regulatory network; the other wants to split the network into functional "
    "modules of TFs that co-regulate drug-resistance genes. Which tools fit each?"
)


