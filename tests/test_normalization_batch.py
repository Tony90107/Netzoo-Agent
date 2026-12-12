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
        "Normalize data/combat-demo/counts.tsv with TMM.",  # a folder name, not a request (2026-12-10)
        "Normalize the counts in ./combat_runs/x.tsv with RLE.",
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
    assert plan.status == "needs_input"  # the batch file first; the condition once it is known (live L4, 2026-12-11)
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


# 2026-12-10 (user: the system should judge when ComBat-seq is worth raising, not only the request's words; ask for the
# condition before running without one; show what the batches explain).

def _sheet_files(tmp_path, batches="AAAABBBB", groups="xyxyxyxy", shift=3.0, extra_columns=("age",)):
    """Counts with a batch shift on half the genes, and a sample sheet: sample, run, condition, <extra columns>."""
    rng = np.random.default_rng(1)
    base = rng.gamma(2.0, 100.0, size=200)
    counts = pd.DataFrame({s: rng.poisson(base * (shift if b == "B" else 1.0) ** (np.arange(200) % 2))
                           for s, b in zip(SAMPLES, batches)}, index=[f"G{i}" for i in range(200)])
    matrix = tmp_path / "counts.tsv"
    counts.to_csv(matrix, sep="\t")
    sheet = tmp_path / "samples.tsv"
    header = ["sample", "run", "condition", *extra_columns]
    rows = ["\t".join(header)] + ["\t".join([s, b, g, *("1" for _ in extra_columns)])
                                  for s, b, g in zip(SAMPLES, batches, groups)]
    sheet.write_text("\n".join(rows) + "\n")
    return str(matrix), str(sheet)


def test_samples_from_several_batches_are_read_from_a_description():
    from netzoo_agent_core.normalization_request import batch_described

    for task, quote in (
        ("Normalize data/x.tsv with TMM; the samples were sequenced in two batches.", "sequenced in two batches"),
        ("Normalize data/x.tsv, merged from GSE1234 and GSE5678, with TMM.", "merged from GSE1234"),
        ("Normalize data/x.tsv with RLE; tumours from three hospitals.", "from three hospitals"),
        ("Normalize data/x.tsv with RLE; samples come from three centers.", "from three centers"),
        ("Normalize data/x.tsv with RLE; 2 sequencing runs.", "2 sequencing runs"),
    ):
        found = batch_described(task)
        assert (found == quote) if quote else found is None, (task, found)
    for task in (
        "Normalize data/x.tsv with TMM.",
        "Normalize data/x.tsv with TMM; all sequenced in one batch.",
        "Correct batch effects, then normalize data/x.tsv with TMM; two sequencing batches.",  # asked: not offered
        "Normalize data/x.tsv with TMM; two sequencing batches, but no batch correction.",
        "Run PANDA with 2 runs of the motif step.",
    ):
        assert batch_described(task) is None, task


def test_a_sample_sheet_gives_the_batch_and_condition_columns(tmp_path):
    counts, sheet = _sheet_files(tmp_path)
    out = str(tmp_path / "out.tsv")
    inputs = load_normalization_inputs(counts, out, sheet, method="tmm", batch_file=sheet)
    assert inputs.errors == [] and (inputs.batch_column, inputs.group_column) == ("run", "condition")
    assert list(inputs.batches) == list("AAAABBBB") and list(inputs.groups) == list("xyxyxyxy")
    assert any(note.startswith("before correction: batch explains ") for note in inputs.notes)
    assert inputs.batch_variance["batch_share"] > 0.5 > inputs.batch_variance["group_share"]
    named = load_normalization_inputs(counts, out, method="tmm", batch_file=sheet, batch_column="condition")
    assert named.errors == [] and list(named.batches) == list("xyxyxyxy")
    missing = load_normalization_inputs(counts, out, method="tmm", batch_file=sheet, batch_column="plate")
    assert missing.errors == ["batchs from samples.tsv: the sample sheet has no column 'plate' "
                              "(columns: run, condition, age)."]
    _, two = _sheet_files(tmp_path, extra_columns=("plate",))
    several = load_normalization_inputs(counts, out, method="tmm", batch_file=two)
    assert len(several.errors) == 1 and "several batch columns (run, plate)" in several.errors[0]
    assert "batch_column=<column>" in several.errors[0]


def test_the_variance_diagnostic_sees_a_batch_shift(tmp_path):
    from netzoo_agent_core.data.batch_correction import batch_variance, variance_line

    counts, _ = _sheet_files(tmp_path)
    frame = pd.read_csv(counts, sep="\t", index_col=0)
    batches, groups = _series(list("AAAABBBB")), _series(list("xyxyxyxy"))
    shifted = batch_variance(frame, batches, groups)
    counts, _ = _sheet_files(tmp_path, shift=1.0)
    flat = batch_variance(pd.read_csv(counts, sep="\t", index_col=0), batches, groups)
    assert shifted["batch_share"] > 0.5 and flat["batch_share"] < shifted["batch_share"] / 3
    assert shifted["pcs"] == 5 and shifted["batch_r2_pc1"] > 0.9
    line = variance_line(shifted, flat)
    assert line.startswith(f"batch explains {shifted['batch_share']:.0%} of the variance before ComBat-seq and ")
    assert "top 5 principal components of log2(CPM+1)" in line


def test_the_runners_record_the_variance_before_and_after(tmp_path, monkeypatch):
    from netzoo_agent_core.data import batch_correction

    counts, sheet = _sheet_files(tmp_path)
    inputs = load_normalization_inputs(counts, str(tmp_path / "out.tsv"), sheet, method="tmm", batch_file=sheet)
    flat, _ = _sheet_files(tmp_path / "flat" if (tmp_path / "flat").mkdir() is None else tmp_path, shift=1.0)
    adjusted = pd.read_csv(flat, sep="\t", index_col=0)
    monkeypatch.setattr(batch_correction, "run_combat_seq",
                        lambda c, b, g: (adjusted, {"method": "combat_seq"}, "ComBat-seq batch correction: ..."))
    record, summary = batch_correction.correct_batches(inputs, lambda path: "sha")
    assert (record["batch_column"], record["group_column"]) == ("run", "condition")
    assert record["variance_before"]["batch_share"] > record["variance_after"]["batch_share"]
    assert "\nBatch diagnostic: batch explains " in summary and " before ComBat-seq and " in summary


def test_a_sheet_named_in_a_batch_request_is_the_batch_file():
    decision = normalization_decision(
        "Correct batch effects, then normalize data/x.tsv with TMM; sample sheet data/samples.tsv.")
    assert (decision.expression_file, decision.batch_file, decision.batch_correction) == (
        "data/x.tsv", "data/samples.tsv", True)
    typed = normalization_decision("Normalize data/x.tsv with TMM batch_file=data/s.tsv batch_column=plate "
                                   "group_column=status batch_condition=none")
    assert (typed.batch_column, typed.group_column, typed.batch_condition) == ("plate", "status", "none")
    words = normalization_decision("Remove batch effects from data/x.tsv, batches in data/s.tsv, batch column run, "
                                   "without a condition, then normalize with TMM.")
    assert (words.batch_file, words.batch_column, words.batch_condition) == ("data/s.tsv", "run", "none")
    plain = normalization_decision("Normalize data/x.tsv with TMM; sample sheet data/samples.tsv.")
    assert (plain.expression_file, plain.batch_file, plain.batch_correction) == ("data/x.tsv", None, None)


def test_a_batch_correction_with_no_condition_asks_which_to_keep(tmp_path):
    from netzoo_agent_core.normalization_request import groups_choice_evidence

    counts, sheet = _sheet_files(tmp_path)
    [item] = groups_choice_evidence(_decision(batch_file=sheet))
    assert (item.field, item.status, item.candidates) == ("groups_file", "missing", [sheet, "none"])
    assert "candidate 1 is the batch sheet's column 'condition'" in item.reason
    [plain] = groups_choice_evidence(_decision())  # a two-column batch file: a groups file or none
    assert plain.candidates == ["none"]
    assert groups_choice_evidence(_decision(groups_file="/data/g.tsv")) == []
    assert groups_choice_evidence(_decision(batch_condition="none")) == []
    assert groups_choice_evidence(_decision(batch_file=None, batch_correction=None)) == []
    assert groups_choice_evidence(_decision(batch_file=None)) == []  # asked after the batch file


def test_none_answers_the_condition_question():
    from netzoo_agent_core.cli.clarification import input_choice

    decision = _decision()
    plan = WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="needs_input",
                        decision=decision.model_dump(), evidence=[
                            InputEvidence(field="expression_file", status="provided", value="/data/counts.tsv",
                                          reason="stated"),
                            InputEvidence(field="batch_file", status="provided", value="/data/batches.tsv",
                                          reason="stated"),
                            InputEvidence(field="groups_file", status="missing", candidates=["none"], reason="r")])
    chosen = input_choice(plan, {"groups_file": "none"})
    assert chosen.decision["batch_condition"] == "none" and "groups_file" not in chosen.inputs
    kept = input_choice(plan, {"groups_file": "/data/g.tsv"})
    assert kept.inputs["groups_file"] == "/data/g.tsv" and "batch_condition" not in kept.decision


def _ready(decision: TaskDecision, matrix: str, groups: str = "") -> WorkflowPlan:
    evidence = [InputEvidence(field="expression_file", status="provided", value=matrix, reason="stated")]
    if groups:
        evidence.append(InputEvidence(field="groups_file", status="provided", value=groups, reason="stated"))
    return WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="ready", decision=decision.model_dump(),
                        evidence=evidence)


def test_correcting_batches_is_offered_from_a_description_or_a_sheet(tmp_path):
    from netzoo_agent_core.normalization_request import BATCH_OFFER_LABEL, batch_offer

    counts, sheet = _sheet_files(tmp_path)
    plain = _decision(expression_file=counts, batch_file=None, batch_correction=None)
    said = f"Normalize {counts} with TMM; the samples were sequenced in two batches."
    label, description, request = batch_offer(_ready(plain, counts), said)
    assert label == BATCH_OFFER_LABEL and description.startswith('You said "sequenced in two batches". ')
    assert "asking for each sample's batch; nothing runs until you approve it." in description
    read = normalization_decision(request)
    assert (read.batch_correction, read.batch_file, read.normalization_method) == (True, None, "tmm")
    sheet_task = f"Normalize {counts} with TMM; sample sheet {sheet}."
    label, description, request = batch_offer(_ready(plain, counts), sheet_task)
    assert "samples.tsv column 'run': A 4, B 4; batch explains " in description and len(description) <= 260
    read = normalization_decision(request)
    assert (read.batch_correction, read.batch_file, read.batch_column) == (True, sheet, "run")
    assert batch_offer(_ready(plain, counts), f"Normalize {counts} with TMM.") is None
    assert batch_offer(_ready(plain, counts), said + " No batch correction.") is None
    asked = _decision(expression_file=counts, batch_file=sheet)
    assert batch_offer(_ready(asked, counts), sheet_task) is None
    _, confounded = _sheet_files(tmp_path, groups="xxxxyyyy")
    assert batch_offer(_ready(plain, counts, confounded), f"Normalize {counts} with TMM; groups {confounded}.") is None


def test_correcting_batches_before_a_workflow_on_raw_counts(tmp_path):
    from netzoo_agent_core.normalization_request import batch_first_request

    counts, _ = _sheet_files(tmp_path)
    plan = WorkflowPlan(workflow="PANDA", objective="o", status="ready", raw_counts=None,
                        decision=TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1.0,
                                              reason="t", expression_file=counts).model_dump(),
                        evidence=[InputEvidence(field="expression_file", status="provided", value=counts,
                                                reason="stated")])
    from netzoo_agent_core.normalization_request import with_raw_count_note

    plan = with_raw_count_note(plan, "run_panda")
    description, request = batch_first_request(plan, f"Run PANDA on {counts}; sequenced in two batches.")
    assert request.startswith(f"Correct batch effects with ComBat-seq, then normalize the expression matrix "
                              f"expression_file={counts} first, then run PANDA")
    assert len(description) <= 260
    assert batch_first_request(plan, f"Run PANDA on {counts}.") is None


def test_the_executor_passes_the_sheet_columns(tmp_path, monkeypatch):
    from netzoo_agent_core import execution_normalization as executor

    seen = []
    monkeypatch.setattr(executor, "_run_command", lambda command, *a, **k: seen.append(command) or "ok")
    counts, sheet = _sheet_files(tmp_path)
    executor.normalize_expression.func(counts, str(tmp_path / "out.tsv"), sheet, "median", "tmm", "", "", "", sheet,
                                       "run", "condition")
    [command] = seen
    assert command[command.index("--batch-column") + 1] == "run"
    assert command[command.index("--group-column") + 1] == "condition"


def test_the_lean_plan_for_a_described_batch_is_offered_correction(tmp_path):
    """A request that describes two sequencing batches is planned as asked (no ComBat-seq unasked), and the plan
    card offers to correct them first."""
    from netzoo_agent_core.normalization_request import batch_offer
    from netzoo_agent_core.planning.builder import build_workflow_plan
    from test_lean_graph import form, run

    counts, _ = _sheet_files(tmp_path)
    task = f"Normalize the raw counts in {counts} with TMM; the samples were sequenced in two batches."
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]))
    decision = TaskDecision.model_validate(result["decision"])
    plan = build_workflow_plan(decision, task, requirements=result.get("request_requirements"))
    assert decision.batch_correction is None and plan.status != "needs_input"
    assert batch_offer(plan, task)[2].startswith("Correct batch effects with ComBat-seq, then normalize")


def test_the_lean_plan_reads_the_sheet_and_asks_for_the_condition(tmp_path):
    from netzoo_agent_core.planning.builder import build_workflow_plan
    from test_lean_graph import form, run

    counts, sheet = _sheet_files(tmp_path)
    task = f"Correct batch effects with ComBat-seq, then normalize the raw counts in {counts} with TMM; sample sheet {sheet}."
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]))
    decision = TaskDecision.model_validate(result["decision"])
    plan = build_workflow_plan(decision, task, requirements=result.get("request_requirements"))
    assert decision.batch_file == sheet and plan.status == "needs_input"
    [asked] = [item for item in plan.evidence if item.status == "missing"]
    assert (asked.field, asked.candidates) == ("groups_file", [sheet, "none"])
    assert "Which condition should it keep?" in plan.question


def test_a_sheet_answered_as_the_batch_file_is_offered_for_the_condition(tmp_path):
    """Live L4 (2026-12-11, particle-1): the condition was asked beside the batch file, so a sample sheet given as the
    batch file was not offered for its condition column (candidate 1 was "none"). Now the condition is asked once
    the batch file is known, with the sheet as candidate 1."""
    from netzoo_agent_core.cli.clarification import input_choice
    from netzoo_agent_core.planning.builder import build_workflow_plan
    from test_lean_graph import form, run

    counts, sheet = _sheet_files(tmp_path)
    task = f"Remove batch effects from the raw counts in {counts}, then normalize them with SNAIL."
    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"]))
    plan = build_workflow_plan(TaskDecision.model_validate(result["decision"]), task,
                               requirements=result.get("request_requirements"))
    assert [item.field for item in plan.evidence if item.status == "missing"] == ["batch_file"]
    chosen = input_choice(plan, {"batch_file": sheet})
    again = build_workflow_plan(TaskDecision.model_validate(chosen.decision), task,
                                input_confirmation=chosen.model_dump())
    [asked] = [item for item in again.evidence if item.status == "missing"]
    assert (asked.field, asked.candidates) == ("groups_file", [sheet, "none"])


def test_the_terminal_shows_the_highlighted_steps_description():
    from netzoo_agent_core.cli.terminal_cards import render_options

    card = {"next_steps": [
        {"key": "execute", "label": "Execute this plan", "resolution": "execute"},
        {"key": "batch-first", "label": "Correct batches first (ComBat-seq)", "resolution": "new_request",
         "description": 'You said "sequenced in two runs". Plans ComBat-seq on the raw counts before TMM.'}]}
    plain = render_options(card, color=False)
    assert len(plain) == 1  # nothing highlighted: the labels only
    lines = render_options(card, active=1, color=False)
    assert any('Correct batches first (ComBat-seq): You said "sequenced in two runs".' in line for line in lines)
    assert len(render_options(card, active=0, color=False)) == 1  # "Execute this plan" has no description


def test_redo_with_log_keeps_the_sheet_columns_and_no_condition(tmp_path):
    matrix = tmp_path / "counts-tmm.tsv"
    matrix.write_text("gene\tS0\nG0\t1\n")
    (tmp_path / "counts-tmm.tsv.normalization.json").write_text(
        '{"method": "tmm", "expression_file": "/data/counts.tsv", "log_transform": null, "batch_correction": '
        '{"batch_file": "/data/samples.tsv", "batch_column": "run", "group_column": null, "condition_kept": false}}')
    plan = WorkflowPlan(workflow="PANDA", objective="o", status="ready",
                        decision=TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1.0,
                                              reason="t", expression_file=str(matrix)).model_dump(),
                        evidence=[InputEvidence(field="expression_file", status="provided", value=str(matrix),
                                                reason="stated")])
    redo = redo_with_log_request(plan)
    assert "batch_file=/data/samples.tsv batch_column=run batch_condition=none" in redo
    read = normalization_decision(redo)
    assert (read.batch_column, read.batch_condition) == ("run", "none")


def test_the_completed_plan_shows_the_batch_diagnostic(tmp_path):
    """Live L2 (2026-12-11): the run printed the diagnostic, but the completed reply did not show it."""
    import json

    from netzoo_agent_core.contracts import ToolExecutionResult
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    output = tmp_path / "counts-tmm.tsv"
    output.write_text("gene\tS0\nG0\t1\n")
    before = {"pcs": 5, "pcs_variance": 0.71, "batch_share": 0.382, "group_share": 0.163}
    after = {"pcs": 5, "pcs_variance": 0.62, "batch_share": 0.0001, "group_share": 0.267}
    (tmp_path / "counts-tmm.tsv.normalization.json").write_text(json.dumps(
        {"batch_correction": {"variance_before": before, "variance_after": after}}))
    plan = _plan(_decision(groups_file="/data/g.tsv"), groups=True)
    plan = plan.model_copy(update={"evidence": [item if item.field != "output_file" else
                                                item.model_copy(update={"value": str(output)})
                                                for item in plan.evidence]})
    done = ToolExecutionResult(action="normalize_expression", status="success", raw_output="ok", summary="ok")
    text = render_compact_execution_response(plan, [done], None)
    assert ("- Batch diagnostic: batch explains 38% of the variance before ComBat-seq and 0% after; the groups "
            "explain 16% before and 27% after") in text
