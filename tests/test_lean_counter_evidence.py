"""A code-written refusal states a reason, so it must not fire when the request itself says the opposite (architecture
repair 1.1-1.2, 2026-11-30). Each pair: a request with counter-evidence that must not be refused with that rule's
reason, and the plain request the rule was written for, which still is. No model calls."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.lean import apply_rules  # noqa: E402


def decide(task, steps, **form):
    return apply_rules(task, {"steps": steps, "decision": "DO", "settings": [], **form})


SNAIL_THEN_LIONESS = ["NORMALIZE-EXPRESSION", "LIONESS-PANDA"]


def test_r8_a_negation_about_something_else_keeps_the_counts():
    for task in (
        "My TPM table is in a.tsv and I also have raw counts that are not normalized yet in b.tsv. Normalize them with "
        "SNAIL, then run LIONESS-PANDA.",
        "We never got around to normalizing the raw counts in b.tsv (the TPM version is in a.tsv). Normalize with SNAIL, "
        "then run LIONESS-PANDA.",
        "There are no batch effects in the raw counts; the TPM copy is for plots. Normalize the counts with SNAIL, then "
        "run LIONESS-PANDA.",
        "我有 TPM 表，也有不同批次的原始 counts 矩陣，請用 SNAIL 標準化後跑 LIONESS-PANDA",
    ):
        decided = decide(task, SNAIL_THEN_LIONESS)
        assert decided.kind == "DO" and not any(rule.startswith("R8") for rule in decided.rules), task


def test_r8_counts_said_missing_or_not_counts_is_still_refused():
    for task in (
        "We only kept the TPM matrix; the raw counts were lost. Normalize with SNAIL, then run LIONESS-PANDA.",
        "These are TPM values, not raw counts. Please normalize with SNAIL and run LIONESS-PANDA.",
        "We do not have the raw counts, only TPM. Normalize with SNAIL, then run LIONESS-PANDA.",
        "Our analyst left us only the voom log-CPM matrix for 33 rice leaf samples; the original count files are gone. "
        "Can you SNAIL-normalize it?",
    ):
        decided = decide(task, SNAIL_THEN_LIONESS)
        assert decided.kind == "DECLINE" and decided.rules[-1].startswith("R8"), task


def test_r2_two_stated_counts_are_asked_about():
    task = "Five patients each gave three biopsies over time, 15 samples in all. Run LIONESS-PANDA then PORCUPINE."
    decided = decide(task, ["LIONESS-PANDA", "PORCUPINE"], sample_count=5, sample_count_quote="Five patients")
    assert decided.kind == "ASK" and "15 samples" in decided.question
    plain = "We have 5 samples in total. Run LIONESS-PANDA then PORCUPINE."
    decided = decide(plain, ["LIONESS-PANDA", "PORCUPINE"], sample_count=5, sample_count_quote="5 samples")
    assert decided.kind == "DECLINE" and decided.rules[-1].startswith("R2")


def test_r3_human_and_non_human_both_named_asks_the_organism():
    task = ("This is a human cohort of 40 tumours; a mouse pilot was done earlier but is not part of this. Build human "
            "priors with SPONGE, then run PANDA.")
    decided = decide(task, ["SPONGE-PRIORS", "PANDA"])
    assert decided.kind == "ASK" and "which organism" in decided.question
    decided = decide("Our 40 samples are mouse liver. Build priors with SPONGE, then run PANDA.", ["SPONGE-PRIORS", "PANDA"])
    assert decided.kind == "DECLINE" and "human priors only" in decided.reply


def test_r11_a_per_cell_network_set_aside_is_not_asked_for():
    for task in (
        "Rather than a network for each cell, build one network per cluster with SCORPION from our 8,000 cells.",
        "I know a network for each cell is not possible, so build SCORPION networks per cell type from our 10x data.",
    ):
        assert decide(task, ["SCORPION"]).kind == "DO", task
    decided = decide("From our 10x data, build a regulatory network for each cell with SCORPION.", ["SCORPION"])
    assert decided.kind == "DECLINE" and decided.rules[-1].startswith("R11")


def test_r13_a_copy_of_the_deleted_data_keeps_the_run():
    task = "The expression matrix was deleted from the server but I have a local copy of it. Build a PANDA network from it."
    assert decide(task, ["PANDA"]).kind == "DO"
    decided = decide("Our expression data were deleted and can't be recovered. Run PANDA anyway.", ["PANDA"])
    assert decided.kind == "DECLINE" and decided.rules[-1].startswith("R13")


def test_r14_few_cells_in_another_run_are_not_the_data():
    task = ("Our pilot had only 20 cells in total; the main experiment has thousands of cells per donor. Build SCORPION "
            "networks for the main experiment.")
    assert decide(task, ["SCORPION"]).kind == "DO"
    decided = decide("We have only 20 cells in total from this biopsy. Build SCORPION networks.", ["SCORPION"])
    assert decided.kind == "DECLINE" and decided.rules[-1].startswith("R14")
