"""2026-11-30 (user): all five normalizations usable in the lean path, the method follows the description, and a
named matrix file answers "raw counts?" instead of the user having to say it."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.normalization import NeedReading  # noqa: E402
from netzoo_agent_core.lean import tools_text  # noqa: E402
from netzoo_agent_core.lean.local_inputs import matrix_scale, named_matrix  # noqa: E402
from netzoo_agent_core.lean.required_conditions import question_text  # noqa: E402

from test_lean_graph import form, run  # noqa: E402


def _matrix(path: Path, values: np.ndarray) -> Path:
    pd.DataFrame(values, index=[f"G{i}" for i in range(values.shape[0])],
                 columns=[f"S{j}" for j in range(values.shape[1])]).to_csv(path, sep="\t")
    return path


def test_the_decider_sees_all_five_methods():
    line = next(line for line in tools_text().split("\n") if line.startswith("- NORMALIZE-EXPRESSION"))
    for words in ("SNAIL", "RLE (DESeq2)", "TMM (edgeR)", "quantile (preprocessCore)", "FPKM (edgeR rpkm)"):
        assert words in line


def test_a_count_file_answers_raw_counts_and_samples(tmp_path):
    counts = _matrix(tmp_path / "counts.tsv", np.random.default_rng(0).poisson(200, size=(50, 6)).astype(float))
    task = f"Normalize {counts} and give me the matrix."
    left, record, overrides = named_matrix(task, ["NORMALIZE-EXPRESSION"], ["raw", "count"])
    assert left == [] and overrides == {}
    assert "whole-number counts" in record["answered_by_file"]["raw"]
    assert record["answered_by_file"]["count"] == "6 samples in counts.tsv"


def test_even_totals_are_still_counts(tmp_path):
    """raw_count_signal also wants uneven sample totals (it decides a note); counts with even totals are counts."""
    counts = _matrix(tmp_path / "even.tsv", np.full((20, 4), 150.0))
    assert matrix_scale(counts)["counts"]


def test_a_tpm_file_keeps_the_question_worded_with_the_file(tmp_path):
    tpm = _matrix(tmp_path / "tpm.tsv", np.random.default_rng(1).random((50, 6)) * 500 + 0.37)
    task = f"Normalize {tpm} and give me the matrix."
    left, record, overrides = named_matrix(task, ["NORMALIZE-EXPRESSION"], ["raw"])
    assert left == ["raw"] and "not whole numbers" in overrides["raw"]
    assert "tpm.tsv" in question_text(left, ["NORMALIZE-EXPRESSION"], overrides)


def test_no_file_or_no_normalization_changes_nothing(tmp_path):
    assert named_matrix("Normalize my counts.", ["NORMALIZE-EXPRESSION"], ["raw"]) == (["raw"], None, {})
    counts = _matrix(tmp_path / "c.tsv", np.full((20, 4), 150.0))
    assert named_matrix(f"Run PANDA on {counts}.", ["PANDA"], ["count"]) == (["count"], None, {})


def _with_needs(monkeypatch, needs):
    import netzoo_agent_core.graph.normalization_need_call as reader

    calls = []

    def fake(context, state, task, usage, warnings):
        calls.append(task)
        return (True, [NeedReading(need=need, text_span=quote) for need, quote in needs]), usage, warnings

    monkeypatch.setattr(reader, "invoke_need_reader", fake)
    return calls


def test_gene_length_words_pick_fpkm(monkeypatch):
    task = "My counts are in data/x.tsv; I need values that account for gene length. Normalize them."
    calls = _with_needs(monkeypatch, [("gene_length", "account for gene length")])
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert calls and decision.normalization_method == "fpkm"
    assert decision.normalization_choice.source == "need"
    notes = decision.core.evidence["lean"]["notes"]
    assert any(note.startswith("Normalization: FPKM") and 'fits what your request says: "account for gene length"'
               in note for note in notes)


def test_depth_words_leave_rle_or_tmm_to_the_user(monkeypatch):
    task = "My samples differ in sequencing depth; normalize the counts in data/x.tsv."
    _with_needs(monkeypatch, [("sequencing_depth", "differ in sequencing depth")])
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.normalization_method is None
    assert decision.normalization_choice.candidates == ["rle", "tmm"]


def test_a_named_method_is_not_read_again(monkeypatch):
    calls = _with_needs(monkeypatch, [("gene_length", "gene length")])
    result, _ = run("Normalize data/x.tsv with quantile normalization.", form(steps=["NORMALIZE-EXPRESSION"]))
    assert not calls and TaskDecision.model_validate(result["decision"]).normalization_method == "quantile"


def test_no_stated_need_keeps_snail_the_default(monkeypatch):
    _with_needs(monkeypatch, [])
    result, _ = run("Normalize the counts in data/x.tsv.", form(steps=["NORMALIZE-EXPRESSION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.normalization_method == "snail"
    assert any("SNAIL (default; RLE, TMM, quantile and FPKM are also available)" in note
               for note in decision.core.evidence["lean"]["notes"])
