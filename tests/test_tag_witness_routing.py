"""Log 306: first-pass method tags need a quote stating them (WT1); a miRNA preference needs miRNA words (WT2)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import OutcomeEvidence, OutcomeHypothesis, RequestedOutcome  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

TRIO = {"run_panda", "run_otter", "run_giraffe"}
T1 = ("I need one cohort-wide TF-to-gene regulatory network from my expression matrix, TF motif prior "
      "and PPI data (data/blind-neutral/case-2/). ")
T1_OTTER = T1 + "The real network will be very large, so memory and runtime are a concern."


def reading(task, tag, span):
    """The final reading recorded for t1-otter (Log 305, candidate s1): the review patch added the tag."""
    goal = task.split(". ")[0] + "."
    return OutcomeHypothesis(
        outcome=RequestedOutcome(
            operation="infer", input_artifacts=["expression_matrix"], artifact_type="regulatory_network",
            entity_types=["tf", "gene"], regulator_types=["tf"], target_types=["gene"], granularity="aggregate",
            selection_tags=["tf_gene_regulation", "aggregate_network", tag],
        ),
        confidence=0.9,
        evidence=[
            OutcomeEvidence(dimension="operation", value="infer", source="explicit", text_span=goal,
                            rationale="recorded"),
            OutcomeEvidence(dimension="artifact_type", value="regulatory_network", source="explicit",
                            text_span="one cohort-wide TF-to-gene regulatory network", rationale="recorded"),
            OutcomeEvidence(dimension="regulator_type", value="tf", source="explicit", text_span="TF-to-gene",
                            rationale="recorded"),
            OutcomeEvidence(dimension="target_type", value="gene", source="explicit", text_span="TF-to-gene",
                            rationale="recorded"),
            OutcomeEvidence(dimension="selection_tag", value=tag, source="explicit", text_span=span,
                            rationale="recorded"),
        ],
    )


POLICY = ProjectPolicyLoader(Path(__file__).parents[1]).load()
CONTEXT = SimpleNamespace(project_policy=POLICY)
COMMUNICATION = ("Our tumor RNA-seq comes with TF motif priors and a protein interaction map. We want to capture "
                 "how TFs communicate with their target genes and how TFs cooperate in complexes. Which framework "
                 "builds this network? Advice only.")
SMALL_RNAS = ("My prior regulatory table contains not only transcription factors but also predicted targets of some "
              "small RNAs; those small RNAs are listed in mirna.txt. I want one overall regulatory network.")
DEGRADATION = ("Instead, another type of 'short non-coding molecule' directly degraded the products "
               "post-transcription. Do you have a tool specifically for this class of molecules?")


