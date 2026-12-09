"""The word readers the lean rules rest on (`lean.request_facts`), each with a positive case, a negative case, a
paraphrase and a negation (architecture repair phase 5, 2026-12-01). No model calls.

A case marked xfail is a known gap of a word reader, kept visible rather than patched with more phrases (lexicon
tuning is not a fix; the lean decider's own reading still sees the request). A gap that would give a wrong reason is
fixed instead (`expression_gone` and `normalization_asked` under a negation, this phase).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.lean import request_facts as rf  # noqa: E402

GAP = pytest.mark.xfail(strict=True, reason="known reader gap: the phrasing is not in the reader's words")


@pytest.mark.parametrize(("text", "found"), [
    ("Normalize my TPM matrix with SNAIL.", "TPM"),                               # positive
    ("Normalize my raw counts with SNAIL.", ""),                                  # negative
    pytest.param("My values are transcripts per million; please normalize them.", "transcripts per million",
                 marks=GAP),                                                      # paraphrase
    ("These are raw counts, not TPM; normalize them.", ""),                       # negation
])
def test_non_count_scale(text, found):
    assert rf.non_count_scale(text) == found


@pytest.mark.parametrize(("text", "asked"), [
    ("Normalize my counts with SNAIL.", True),
    ("Run PANDA on my counts.", False),
    ("Please make my samples comparable with quantile normalization.", True),
    ("Don't normalize; just run PANDA.", False),
])
def test_normalization_asked(text, asked):
    assert rf.normalization_asked(text) is asked


@pytest.mark.parametrize(("text", "doubt"), [
    ("I'm not sure whether I want one network or one per sample.", True),
    ("Build one PANDA network.", False),
    pytest.param("I can't tell which my PI meant.", True, marks=GAP),
    ("I am sure I want one network.", False),
])
def test_stated_doubt(text, doubt):
    assert bool(rf.stated_doubt(text)) is doubt


@pytest.mark.parametrize(("text", "doubt"), [
    ("Run PANDA, but I'm not sure the motif file is the right one.", True),
    ("Run PANDA on my data.", False),
    pytest.param("Run PANDA; unclear to me if the PPI is human.", True, marks=GAP),
    ("Run PANDA; I have no doubt the files are right.", False),
])
def test_doubt_before_run(text, doubt):
    assert bool(rf.doubt_before_run(text)) is doubt


@pytest.mark.parametrize(("text", "per_cell"), [
    ("Build a network for each individual cell with SCORPION.", True),
    ("Build a network for each cell type with SCORPION.", False),
    pytest.param("I want a separate regulatory network per single cell.", True, marks=GAP),
    ("Rather than a network for each cell, build one per cluster.", False),
])
def test_per_cell_networks(text, per_cell):
    assert bool(rf.per_cell_networks(text)) is per_cell


@pytest.mark.parametrize(("text", "gone"), [
    ("The original expression data were deleted and can't be recovered; build PANDA networks.", True),
    ("I have the expression data; build PANDA networks.", False),
    ("We lost the expression matrix in a disk failure; run PANDA.", True),
    ("The expression data were not deleted; run PANDA.", False),
])
def test_expression_gone(text, gone):
    assert bool(rf.expression_gone(text)) is gone


@pytest.mark.parametrize(("text", "has"), [
    ("I already have a motif prior and a PPI file; run PANDA.", True),
    ("Run PANDA.", False),
    pytest.param("Our lab gave me motif and PPI priors; run LIONESS-PANDA.", True, marks=GAP),
    ("I don't have a motif prior or PPI; run PANDA.", False),
])
def test_priors_on_hand(text, has):
    assert rf.priors_on_hand(text) is has


@pytest.mark.parametrize(("text", "single"), [
    ("Compare tumour and normal SCORPION networks from one patient.", True),
    ("Compare tumour and normal SCORPION networks across 12 patients.", False),
    ("Contrast tumour versus normal networks, all cells come from a single donor.", True),
    ("Compare tumour and normal networks; this is not from one patient, we have 8 donors.", False),
])
def test_single_source_comparison(text, single):
    assert bool(rf.single_source_comparison(text)) is single


@pytest.mark.parametrize(("text", "broken"), [
    ("Run SCORPION on only 12 cells in total.", True),
    ("Run SCORPION on my 5,000 cells.", False),
    ("SCORPION please; altogether I have just 20 cells.", True),
    ("Run SCORPION; we filtered out only 15 cells and kept 4,000.", False),
])
def test_scorpion_input_broken(text, broken):
    assert bool(rf.scorpion_input_broken(text)) is broken


@pytest.mark.parametrize(("text", "held"), [
    ("We already computed co-expression networks for each sample; run PORCUPINE.", True),
    ("Run PORCUPINE on my LIONESS networks.", False),
    ("Here are our stored co-expression matrices; which pathways vary? PORCUPINE.", True),
    ("I need co-expression networks built first, then PORCUPINE.", False),
])
def test_held_incompatible_input(text, held):
    assert bool(rf.held_incompatible_input(text, "PORCUPINE")[0]) is held


@pytest.mark.parametrize(("text", "other"), [
    ("five patients with three biopsies each, 15 samples in all", "15 samples"),
    ("five patients", ""),
])
def test_larger_sample_count(text, other):
    assert rf.larger_sample_count(text, 10) == other


@pytest.mark.parametrize(("text", "needs"), [
    ("I have bulk RNA-seq for 40 tumours; which pathways vary across patients?", True),
    ("I have LIONESS networks; which pathways vary?", False),
])
def test_expression_without_networks(text, needs):
    assert rf.expression_without_networks(text) is needs
