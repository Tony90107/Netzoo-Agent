"""2026-12-06 (user: bring in ComBat-seq, and check its order against the normalization): ComBat-seq runs first, on
the raw counts, keeping the groups file as the condition; the normalization reads its adjusted counts; an optional
log2(x+1) comes last. A request for batch correction without a batch file asks for one; a design ComBat-seq cannot
fit (one batch, a one-sample batch, groups confounded with batch) is refused before anything runs."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from netzoo_agent_core.contracts import InputEvidence, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.data.batch_correction import batch_design_problems  # noqa: E402
from netzoo_agent_core.data.normalization import load_normalization_inputs, normalization_input_report  # noqa: E402
from netzoo_agent_core.normalization_request import (  # noqa: E402
    batch_file_evidence, batch_requested, log_option_request, redo_with_log_request,
)
from decision_fixtures import normalization_decision  # noqa: E402

SAMPLES = [f"S{j}" for j in range(8)]


def test_batch_correction_is_read_from_plain_wording():
    for task in (
        "Correct batch effects with ComBat-seq, then normalize data/x.tsv with TMM.",
        "Normalize data/x.tsv with TMM after removing the batch effect.",
        "Run combat-seq on data/x.tsv, then RLE.",
        "Adjust for sequencing batch, then normalize data/x.tsv with SNAIL.",
        "先去除批次效應，再用 TMM 正規化 data/x.tsv",
        "請先做批次校正再正規化 data/x.tsv",
    ):
        assert batch_requested(task), task
    for task in (
        "Normalize data/x.tsv with TMM.",
        "Normalize data/x.tsv with TMM; no batch correction.",
        "Normalize data/x.tsv with TMM without ComBat-seq.",
        "用 TMM 正規化 data/x.tsv，不要做批次校正",
        "Normalize data/batch2/x.tsv with TMM.",
    ):
        assert not batch_requested(task), task


def test_the_batch_file_is_read_and_carried():
    decision = normalization_decision("Normalize data/x.tsv with TMM; batches in data/batches.tsv, groups data/g.tsv.")
    assert (decision.batch_file, decision.groups_file, decision.batch_correction) == (
        "data/batches.tsv", "data/g.tsv", True)
    explicit = normalization_decision("Normalize data/x.tsv with TMM batch_file=data/b.tsv")
    assert (explicit.batch_file, explicit.batch_correction) == ("data/b.tsv", True)
    effects = normalization_decision("Remove batch effects in data/x.tsv, then normalize it with TMM.")
    assert (effects.expression_file, effects.batch_file, effects.batch_correction) == ("data/x.tsv", None, True)
    assert normalization_decision("Normalize data/x.tsv with TMM.").batch_correction is None


def test_a_batch_correction_without_a_batch_file_asks_for_it():
    asked = normalization_decision("Correct batch effects, then normalize data/x.tsv with TMM.")
    [item] = batch_file_evidence(asked)
    assert (item.field, item.status) == ("batch_file", "missing")
    assert "sample and batch" in item.reason
    assert batch_file_evidence(normalization_decision("Normalize data/x.tsv with TMM batch_file=data/b.tsv")) == []
    assert batch_file_evidence(normalization_decision("Normalize data/x.tsv with TMM.")) == []


def _series(values) -> pd.Series:
    return pd.Series(values, index=SAMPLES[: len(values)])


def test_design_checks_match_what_combat_seq_refuses():
    crossed_batches = _series(["A", "A", "A", "A", "B", "B", "B", "B"])
    crossed_groups = _series(["x", "y", "x", "y", "x", "y", "x", "y"])
    errors, notes = batch_design_problems(crossed_batches, crossed_groups)
    assert errors == [] and any("condition kept: 2 groups" in note for note in notes)
    errors, notes = batch_design_problems(crossed_batches, None)
    assert errors == [] and any("no groups file" in note for note in notes)
    confounded = _series(["x", "x", "x", "x", "y", "y", "y", "y"])
    errors, _ = batch_design_problems(crossed_batches, confounded)
    assert len(errors) == 1 and "confounded with batch" in errors[0]
    errors, _ = batch_design_problems(_series(["A", "A", "A", "A", "A", "A", "A", "B"]), None)
    assert len(errors) == 1 and "two samples in every batch" in errors[0] and "(B)" in errors[0]
    errors, _ = batch_design_problems(_series(["A"] * 8), None)
    assert errors == ["ComBat-seq needs at least two batches; the batch file names one (A)."]


def _files(tmp_path, batches, groups=None) -> tuple[str, str, str]:
    counts = tmp_path / "counts.tsv"
    pd.DataFrame(np.random.default_rng(0).poisson(100, size=(30, 8)),
                 index=[f"G{i}" for i in range(30)], columns=SAMPLES).to_csv(counts, sep="\t")
    batch = tmp_path / "batches.tsv"
    batch.write_text("".join(f"{s}\t{b}\n" for s, b in zip(SAMPLES, batches)))
    group = ""
    if groups:
        (tmp_path / "groups.tsv").write_text("".join(f"{s}\t{g}\n" for s, g in zip(SAMPLES, groups)))
        group = str(tmp_path / "groups.tsv")
    return str(counts), str(batch), group


def test_the_loader_refuses_a_confounded_design_before_running(tmp_path):
    counts, batch, groups = _files(tmp_path, "AAAABBBB", "xxxxyyyy")
    inputs = load_normalization_inputs(counts, str(tmp_path / "out.tsv"), groups, method="tmm", batch_file=batch)
    assert any("confounded with batch" in error for error in inputs.errors)


def test_the_report_says_combat_seq_runs_first(tmp_path):
    counts, batch, groups = _files(tmp_path, "AAAABBBB", "xyxyxyxy")
    inputs = load_normalization_inputs(counts, str(tmp_path / "out.tsv"), groups, method="tmm", batch_file=batch)
    assert inputs.errors == [] and list(inputs.batches.loc[SAMPLES]) == list("AAAABBBB")
    report, ok, _ = normalization_input_report(counts, str(tmp_path / "out.tsv"), groups, method="tmm", batch_file=batch)
    assert ok
    assert "- first: ComBat-seq batch correction of the raw counts, then the normalization (batch file: " in report
    assert "batches: A 4, B 4" in report and "condition kept: 2 groups" in report


def _plan(decision: TaskDecision, groups: bool = False) -> WorkflowPlan:
    evidence = [InputEvidence(field="expression_file", status="provided", value="/data/counts.tsv", reason="stated"),
                InputEvidence(field="batch_file", status="provided", value="/data/batches.tsv", reason="stated"),
                InputEvidence(field="output_file", status="defaulted", value="outputs/counts-tmm.tsv", reason="d")]
    if groups:
        evidence.insert(1, InputEvidence(field="groups_file", status="provided", value="/data/g.tsv", reason="stated"))
    return WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="ready", decision=decision.model_dump(),
                        evidence=evidence)


def _decision(**fields) -> TaskDecision:
    return TaskDecision(action="normalize_expression", in_scope=True, should_execute=True, confidence=1.0, reason="t",
                        **{"normalization_method": "tmm", "expression_file": "/data/counts.tsv",
                           "batch_file": "/data/batches.tsv", "batch_correction": True, **fields})


def test_the_plan_says_the_order():
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    kept = render_compact_execution_response(_plan(_decision(groups_file="/data/g.tsv"), groups=True), [], None)
    assert ("- First: ComBat-seq (sva) batch correction of the raw counts, keeping the groups file as the biological "
            "condition; TMM then normalizes its adjusted counts.") in kept
    assert "only SNAIL reads it" not in kept  # the groups file is ComBat-seq's condition here
    alone = render_compact_execution_response(_plan(_decision()), [], None)
    assert "with no condition kept: every difference between batches is removed" in alone


def test_the_log_options_keep_the_batch_file(tmp_path):
    _, _, request = log_option_request(_plan(_decision(groups_file="/data/g.tsv"), groups=True))
    read = normalization_decision(request)
    assert (read.batch_file, read.log_transform, read.normalization_method) == ("/data/batches.tsv", "log2p1", "tmm")
    matrix = tmp_path / "counts-tmm.tsv"
    matrix.write_text("gene\tS0\nG0\t1\n")
    (tmp_path / "counts-tmm.tsv.normalization.json").write_text(
        '{"method": "tmm", "expression_file": "/data/counts.tsv", "log_transform": null, '
        '"batch_correction": {"batch_file": "/data/batches.tsv", "groups_file": "/data/g.tsv"}}')
    plan = WorkflowPlan(workflow="PANDA", objective="o", status="ready",
                        decision=TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1.0,
                                              reason="t", expression_file=str(matrix)).model_dump(),
                        evidence=[InputEvidence(field="expression_file", status="provided", value=str(matrix),
                                                reason="stated")])
    redo = redo_with_log_request(plan)  # reads the record next to the matrix; keeps ComBat-seq and its condition
    assert redo and "batch_file=/data/batches.tsv" in redo and "groups_file=/data/g.tsv" in redo


def test_the_lean_plan_asks_for_the_batch_file_and_says_what_it_holds(tmp_path):
    from netzoo_agent_core.planning.builder import build_workflow_plan
    from test_lean_graph import form, run

    counts, _, _ = _files(tmp_path, "AAAABBBB")
    task = f"Correct batch effects with ComBat-seq, then normalize the raw counts in {counts} with TMM."
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]))
    decision = TaskDecision.model_validate(result["decision"])
    plan = build_workflow_plan(decision, task, requirements=result.get("request_requirements"))
    assert plan.status == "needs_input"
    assert [item.field for item in plan.evidence if item.status == "missing"] == ["batch_file"]
    assert "two columns, sample and batch, no header" in plan.question


def test_the_executor_passes_the_batch_file_and_condition(tmp_path, monkeypatch):
    from netzoo_agent_core import execution_normalization as executor

    seen = []
    monkeypatch.setattr(executor, "_run_command", lambda command, *a, **k: seen.append(command) or "ok")
    counts, batch, groups = _files(tmp_path, "AAAABBBB", "xyxyxyxy")
    for method in ("tmm", "snail"):
        executor.normalize_expression.func(counts, str(tmp_path / f"out-{method}.tsv"), groups, "median", method, "",
                                           "log2p1", "", batch)
    tmm, snail = seen
    assert tmm[0] == "run-normalize-r" and tmm[tmm.index("-g") + 1] == groups and tmm[tmm.index("-b") + 1] == batch
    assert snail[0] == "run-pysnail" and snail[snail.index("-b") + 1] == batch and "--log-transform" in snail


def test_a_batch_effect_result_is_given_by_the_normalization():
    """Live B1 (2026-12-06, particle-1:free): the reader tagged "Remove batch effects ... with ComBat-seq" as the
    result "an expression matrix with a named batch effect removed", which the capability sheet still listed as a
    SNAIL near miss, so R6 refused a request the step now runs."""
    from test_lean_graph import form, run

    task = ("Remove batch effects from the raw counts in tmp/live-2026-12-06/combat/counts.tsv with ComBat-seq, "
            "then normalize them with TMM.")
    wanted = [{"kind": "Kb6fca4", "role": "result", "quote": task.split(", then")[0]},
              {"kind": "none", "role": "result", "quote": "then normalize them with TMM"}]
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]), wanted=wanted)
    decision = TaskDecision.model_validate(result["decision"])
    assert (decision.core.kind, decision.normalization_method, decision.batch_correction) == ("DO", "tmm", True)


def test_a_non_integer_matrix_is_refused_for_combat_seq(tmp_path):
    """sva runs ComBat-seq on non-integer values without an error but leaves values <= 1 unadjusted and maps the rest
    to integer quantiles, so a non-integer matrix is refused before it runs (2026-12-06)."""
    counts, batch, _ = _files(tmp_path, "AAAABBBB")
    frame = pd.read_csv(counts, sep="\t", index_col=0) + 0.5
    frame.to_csv(counts, sep="\t")
    inputs = load_normalization_inputs(counts, str(tmp_path / "out.tsv"), method="tmm", batch_file=batch)
    assert len(inputs.errors) == 1 and "not integers" in inputs.errors[0] and "100%" in inputs.errors[0]
    plain = load_normalization_inputs(counts, str(tmp_path / "out.tsv"), method="tmm")
    assert plain.errors == []  # without ComBat-seq, expected counts stay accepted
