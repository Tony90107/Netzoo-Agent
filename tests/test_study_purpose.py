"""Log 342: the comparison design and conclusion a request states, and the replies they add to.

Log 341's minimal pairs fixed the data and changed only the purpose sentence;
the replies did not change with it. The decisions below are the recorded
ones from that round (`docs/research-log/minimal-pairs-2026-10-04`), so only
the reply layer is under test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import get_args

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.interpretation.practical_notes import practical_notes  # noqa: E402
from netzoo_agent_core.routing.study_purpose import Claim, study_purpose, timepoint_count  # noqa: E402
from workflow_registry import CLAIM_SUPPORT, OUTPUT_CAPABILITIES, UNSUPPORTED_CLAIMS  # noqa: E402

MINIMAL_PAIRS = ROOT / "tests" / "fixtures" / "logs" / "minimal-pairs-2026-10-04"
PROMPTS = json.loads((MINIMAL_PAIRS / "prompts.json").read_text())
RECORDED = json.loads((MINIMAL_PAIRS / "out" / "s1-decisions.json").read_text())


# -- witnesses -----------------------------------------------------------------

@pytest.mark.parametrize("key, design, claim", [
    ("A0", "paired", None), ("A1", "paired", "group_difference"), ("A2", "paired", "individual_change"),
    ("A3", "paired", "regulator_change"), ("A4", "paired", "causal"), ("A5", "paired", None),
    ("B1", "groups", "group_difference"), ("B2", "groups", None), ("B3", "groups", "prediction"),
])
def test_the_log_340_prompts_get_their_pre_written_labels(key, design, claim):
    purpose = study_purpose(PROMPTS[key])
    assert (purpose.design, purpose.claim) == (design, claim)


def test_the_users_own_example_stays_open():
    # "Whether the patients' gene regulation changes" may mean the cohort, each
    # patient or the regulators; it is asked, never assumed.
    assert study_purpose(PROMPTS["A5"]).claims == ()


@pytest.mark.parametrize("task", [
    "This is not causal; we only want an association network.",
    "We are not trying to predict outcomes; we want one network for the cohort.",
    # A real session (Chinese negation before an English witness).
    "這是無向的統計關聯網路，不是 causal 或 TF-gene regulatory network。",
    "Our prior includes predicted targets of miRNAs from TargetScan. Build a network.",
    "Explain the difference between PANDA and PUMA.",
    "Which patients belong to which subtype?",
])
def test_negated_or_unrelated_words_are_no_witness(task):
    purpose = study_purpose(task)
    assert purpose.claims == () and purpose.design is None


def test_paired_omics_layers_are_not_a_paired_design():
    # A real session: mRNA and miRNA from the same tumors, not before and after.
    task = "We collected mRNA expression and miRNA expression data for 150 paired tumor samples."
    assert study_purpose(task).design is None


def test_time_points_alone_are_not_pairing():
    # Mice are often sacrificed per time point.
    assert study_purpose("We profiled 12 mice at three time points after infection.").design is None


def test_a_negation_only_covers_its_own_clause():
    task = ("We do not want to claim that the knockout causes anything, just describe which TFs "
            "differ between knockout and wild-type.")
    claims = [claim for claim, _ in study_purpose(task).claims]
    assert "causal" not in claims and claims[0] == "regulator_change"


def test_the_quote_is_the_requests_own_sentence():
    purpose = study_purpose(PROMPTS["A4"])
    assert purpose.claim_quote == "We want to show that the treatment itself causes changes in gene regulation."


def test_timepoints_are_read_from_words():
    assert timepoint_count(PROMPTS["A2"]) == 2
    assert timepoint_count("each sampled at three time points") == 3
    assert timepoint_count(PROMPTS["B1"]) is None


# -- registry --------------------------------------------------------------------

def test_every_declared_cell_names_a_workflow_a_claim_and_a_design():
    claims = set(get_args(Claim))
    for (action, claim, design), cell in CLAIM_SUPPORT.items():
        assert action in OUTPUT_CAPABILITIES, action
        assert claim in claims - set(UNSUPPORTED_CLAIMS), claim
        assert design in {"paired", "groups", "*"}, design
        assert cell.level in {"direct", "with_step", "one_result"} and cell.text
        # Log 368: a "one_result" cell names the per-sample workflows for the same data, and only those.
        assert bool(cell.instead) == (cell.level == "one_result"), (action, claim, design)
        assert all(other in OUTPUT_CAPABILITIES for other in cell.instead)


def test_only_the_global_table_states_a_gap():
    assert set(UNSUPPORTED_CLAIMS) == {"causal", "prediction"}
    # v1 declared no multi-omic or community workflow (proposal, section 3.2); Log 365
    # restores Log 363's reviewed multi-omic cells. Community workflows stay undeclared.
    assert not any(action in {"run_condor", "run_sambar"} for action, _, _ in CLAIM_SUPPORT)


# -- replies (recorded Log 341 decisions) ------------------------------------------


def test_the_paired_count_never_counts_individuals_as_samples_without_a_number_each():
    task = "We followed 15 patients longitudinally; build per-patient networks."
    note = practical_notes("run_lioness_panda", task)[0]
    assert "count samples, not patients: each of your 15 patients gives more than one sample" in note
    unpaired = practical_notes("run_lioness_panda", "We have 40 patients; one network each.")[0]
    assert "(for your 40 patients, 41 PANDA runs)" in unpaired


# -- PN: a negation after a conclusion witness (Log 346) ------------------------------

@pytest.mark.parametrize("task", [
    "Predicting relapse isn't the point; we want to see whose networks changed most between samples.",
    "Prediction is not our goal here.",
    "Causality is not what we are after.",
    "Whether the drug causes these changes is beside the point.",
    "A predictive model is out of scope for this project.",
    "Building a classifier is not needed.",
    "Proving causation isn't really the aim.",
])
def test_a_conclusion_negated_after_it_is_no_witness(task):
    assert study_purpose(task).claims == ()


@pytest.mark.parametrize("task, claim", [
    ("We want to predict relapse, which is not easy.", "prediction"),
    ("We want to predict relapse, not just describe it.", "prediction"),
    ("We want a classifier; the network method is not important.", "prediction"),
    ("Can we predict which patients will relapse? The cost is not a concern.", "prediction"),
    ("Our goal is to predict response, and batch is not the point.", "prediction"),
    ("We want to predict response and it is not obvious how.", "prediction"),
])
def test_a_later_not_about_something_else_keeps_the_conclusion(task, claim):
    assert study_purpose(task).claim == claim


def test_a_negation_after_a_design_witness_keeps_the_design():
    # The data were sampled twice whatever the user wants to conclude.
    task = "Each patient was sampled before and after treatment; comparing them is not the point."
    assert study_purpose(task).design == "paired"


# -- CN: "cause" as a noun (Log 350) ------------------------------------------------

@pytest.mark.parametrize("task", [
    "Bulk RNA-seq of 70 postmortem human hypothalami, with a donor table giving age, sex, RNA integrity and "
    "cause of death. We want to remove the effect of RNA integrity on co-expression before looking for gene modules.",
    "The covariate table lists causes of death and post-mortem interval.",
    "We stratified donors by cause-of-death category before building networks.",
    "Cause-specific mortality is recorded; we want one network.",
    "The main causes of variation are batch and sex.",
])
def test_cause_as_a_noun_is_no_causal_claim(task):
    assert study_purpose(task).claims == ()


@pytest.mark.parametrize("task", [
    "We want to identify the cause of the regulatory rewiring after treatment.",
    "We hope to determine the cause of the interferon shift.",
    "Does the mutation cause the module collapse?",
    "Can we establish that the miR-146a rise causes the dampened interferon response?",
])
def test_asking_for_the_cause_is_still_a_causal_claim(task):
    assert study_purpose(task).claim == "causal"
