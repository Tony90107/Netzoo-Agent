"""Regression pins for the 2026-09-23 traced live A/B (8 prompts x 3, gpt-4o-mini).

Each group is a failure class found in the raw traces, not in the summary:

* aggregate requests tied PUMA with LIONESS-PUMA although granularity was
  stated, so a correct first pass still ended in a granularity question;
* an inferred or paraphrased granularity quote hid a verbatim witness, so the
  semantic wrapper treated a stated dimension as unstated;
* Chinese negation (不需要) and bare nouns (整體, 單一樣本, 每個樣本) produced
  witnesses the request did not state;
* history/current and role/entity consistency, which the A/B could not isolate,
  are pinned here as matched pairs so a later change cannot move them silently.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
    SemanticInterpretation,
)
from netzoo_agent_core.interpretation.request_integrity import granularity_mentions, input_mentions  # noqa: E402


def _evidence(dimension, value, span=None):
    return OutcomeEvidence(
        dimension=dimension,
        value=value,
        source="explicit" if span else "inferred",
        text_span=span,
        rationale="Recorded shape from the traced live round.",
    )


def _mirna_network(granularity, granularity_span=None, **extra):
    outcome = RequestedOutcome(
        operation="infer",
        artifact_type="regulatory_network",
        granularity=granularity,
        entity_types=["mirna", "gene"],
        regulator_types=["mirna"],
        target_types=["gene"],
        **extra,
    )
    return OutcomeHypothesis(
        outcome=outcome,
        confidence=0.9,
        evidence=[
            _evidence("operation", "infer"),
            _evidence("artifact_type", "regulatory_network", "regulatory network"),
            _evidence("granularity", granularity, granularity_span),
            _evidence("regulator_type", "mirna", "miRNA-to-gene"),
            _evidence("target_type", "gene", "miRNA-to-gene"),
        ],
    )


# --- aggregate vs sample-specific: terminal route, not pipeline ------------

COHORT_EN = (
    "Which method infers one miRNA-to-gene regulatory network shared across the "
    "whole cohort? I do not want a separate network per patient."
)
COHORT_ZH = "我只要整群病患共用的一張 miRNA 對基因調控網路，不需要每位病患各自的網路。請問適合哪個工具？"


# --- granularity witnesses: stated means stated ---------------------------

@pytest.mark.parametrize("prompt,expected", [
    (COHORT_EN, ["aggregate"]),
    (COHORT_ZH, ["aggregate"]),
    ("我想知道每位病患各自的微小核糖核酸對基因的調控關係，請推薦能為每位病患建立一張調控網路的方法，先不用執行。",
     ["sample_specific"]),
    ("Which registered method estimates a separate microRNA-to-gene regulatory network for each person?",
     ["sample_specific"]),
    ("The wiring between transcription factors and their target genes differs from one patient to the next.",
     ["sample_specific"]),
    ("Which workflow infers a miRNA-to-gene regulatory network? I have not decided between one cohort network and separate per-patient networks, so please ask me.",
     ["aggregate", "sample_specific"]),
    # Matched pair, one phrase apart.
    ("我要每位病患各自的 miRNA 對基因調控網路。", ["sample_specific"]),
    ("我要整群病患共用的一張 miRNA 對基因調控網路。", ["aggregate"]),
    # None of these states a network granularity.
    ("不需要每位病患各自的網路。", []),
    ("不同病患的整體突變負荷量差異很大。", []),
    ("Gene expression differs from one patient to the next.", []),
    ("LIONESS 在數學上是怎麼定義「單一樣本網路」的？", []),
    ("另一個是能反映每個樣本狀態的 (TF x n) 轉錄因子活性矩陣。", []),
    # Log 292: the individual/person forms of "-specific networks" (Log 291's
    # missed positive), still bound to a network noun.
    ("We need individual-specific networks connecting metabolite and gene-expression features "
     "for every subject in our cohort.", ["sample_specific"]),
    ("I want person-specific partial-correlation networks linking both layers.", ["sample_specific"]),
    ("I want one cohort network showing how individual genes link across both layers.", ["aggregate"]),
    ("The model has individual-specific random effects.", []),
    ("For the same individuals I have gene expression and methylation tables.", []),
    # Log 298: the communities of each unit's network, still bound to that
    # noun; a partition of one network states no scale. Log 300: modules too,
    # now that a stated module result is a community assignment.
    ("Which tool finds gene communities for each patient? Advice only.", ["sample_specific"]),
    ("I want patient-specific gene communities.", ["sample_specific"]),
    ("Which tool gives per-patient gene communities?", ["sample_specific"]),
    ("Which workflow finds gene modules within each patient? Advice only.", ["sample_specific"]),
    ("I need per-patient gene modules.", ["sample_specific"]),
    ("I have a regulator-gene bipartite network and want to find its communities.", []),
    ("Which tool finds gene communities in my cohort's regulatory network?", []),
])
def test_granularity_witness_reports_only_stated_network_granularity(prompt, expected):
    assert sorted({m.granularity for m in granularity_mentions(prompt)}) == expected


def _chinese_first_pass(granularity_evidence):
    """The legacy mirna-chinese first pass, as recorded, before restoration."""
    return SemanticInterpretation(
        request_mode="guidance",
        semantic_goal="Per-patient miRNA regulatory networks",
        outcome_hypotheses=[OutcomeHypothesis(
            outcome=RequestedOutcome(
                operation="infer", artifact_type="regulatory_network",
                granularity="sample_specific", regulator_types=["mirna"],
                target_types=["gene"],
            ),
            confidence=0.9,
            evidence=[
                _evidence("operation", "infer", "每位病患各自的微小核糖核酸對基因的調控關係"),
                _evidence("artifact_type", "regulatory_network", "建立一張調控網路"),
                granularity_evidence,
            ],
        )],
    )


# --- history vs current inputs --------------------------------------------

@pytest.mark.parametrize("prompt,expected", [
    ("Previously I ran PANDA on an expression matrix. This time I want to subtype "
     "patients from somatic mutations.",
     {("expression_matrix", "historical"), ("mutation_matrix", "current")}),
    ("Last month I used somatic mutations for SAMBAR; this time I have an expression "
     "matrix and want a coexpression network.",
     {("mutation_matrix", "historical"), ("expression_matrix", "current")}),
    ("之前用表現量矩陣跑過 PANDA，這次我要用體細胞突變資料做病患分群。",
     {("expression_matrix", "historical"), ("mutation_matrix", "current")}),
    ("上次用體細胞突變做過分群，本次我有基因表現量矩陣，想建立共表現網路。",
     {("mutation_matrix", "historical"), ("expression_matrix", "current")}),
    # Controls: the same data is still in hand, so it must stay current.
    ("I previously ran PANDA. I still have the same expression matrix and now want "
     "per-patient networks.", {("expression_matrix", "current")}),
    ("If I obtain somatic mutations later, which tool would cluster patients? For now I "
     "only have an expression matrix.",
     {("mutation_matrix", "uncertain"), ("expression_matrix", "current")}),
    ("我沒有表現量矩陣，只有體細胞突變資料。",
     {("expression_matrix", "negated"), ("mutation_matrix", "current")}),
])
def test_input_scope_separates_history_from_current(prompt, expected):
    assert {(m.artifact, m.status) for m in input_mentions(prompt)} == expected


def test_history_granularity_does_not_leak_into_the_current_goal():
    for task in (
        "Previously I built a per-patient network; this time I want one miRNA-to-gene "
        "regulatory network shared across the whole cohort.",
        "之前做過每位病患各自的調控網路，這次只要整群病患共用的一張 miRNA 對基因調控網路。",
    ):
        assert [m.granularity for m in granularity_mentions(task)] == ["aggregate"]


# --- role / entity consistency --------------------------------------------

def _roles(evidence, **outcome):
    body = {
        "operation": "infer", "input_artifacts": [],
        "artifact_type": "regulatory_network", "granularity": "sample_specific",
        **outcome,
    }
    return SemanticInterpretation.model_validate({
        "request_mode": "guidance", "semantic_goal": "Networks",
        "outcome_hypotheses": [{
            "outcome": body, "confidence": 0.9,
            "evidence": [
                {"dimension": d, "value": v, "source": "inferred", "rationale": "r"}
                for d, v in evidence
            ],
        }],
    })


NO_PHRASE = "Which method gives one regulatory network for each patient?"


# --- F7: request-consistency rules found by the traced F6 round ------------


def _main_corpus_prompt(case_id):
    import json
    corpus = Path(__file__).parent / "routing_scenarios.json"
    return next(c["prompt"] for c in json.loads(corpus.read_text()) if c["id"] == case_id)


OPEN_TASK = (
    "Which workflow infers a miRNA-to-gene regulatory network? I have not decided "
    "between one cohort network and separate per-patient networks, so please ask me."
)


@pytest.mark.parametrize("task,expected", [
    # Held out: none of these phrasings is in a routing corpus.
    ("a network describing miRNA regulation of genes in each tumor", ["mirna"]),
    ("transcription factor regulation of genes across the cohort", ["tf"]),
    ("gene regulation of metabolism", []),
    ("TF regulation of pathways", []),
    ("I do not want TF regulation of genes", []),
])
def test_noun_form_regulation_is_a_role_witness(task, expected):
    from netzoo_agent_core.interpretation.request_integrity import regulatory_role_mentions
    assert [m.regulator_type for m in regulatory_role_mentions(task)] == expected


