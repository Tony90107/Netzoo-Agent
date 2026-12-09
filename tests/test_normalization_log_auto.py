"""2026-12-06 (user: "don't make me type set words"): the log step is read from plain wording, added on its own before
PCA / t-SNE / UMAP, offered as one click otherwise, and a request for log output is never read as log input (R8)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from netzoo_agent_core.contracts import AIMessage, InputEvidence, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.contracts.state import NextTurnPrompt  # noqa: E402
from netzoo_agent_core.lean.request_facts import non_count_scale  # noqa: E402
from netzoo_agent_core.log_request import log_request  # noqa: E402
from netzoo_agent_core.normalization_request import log_option_request, with_log_choice  # noqa: E402
from decision_fixtures import normalization_decision  # noqa: E402


def test_plain_wording_asks_for_log2():
    for task in (
        "Normalize data/x.tsv with TMM and put the result on a log scale.",
        "Normalize data/x.tsv with TMM; I want log2 values for the next step.",
        "Normalize data/x.tsv with RLE, then log2.",
        "請用 TMM 正規化 data/x.tsv，結果轉成 log2",
        "Normalize data/x.tsv with SNAIL and give me log values.",
    ):
        assert log_request(task).value == "log2p1", task


def test_natural_log_only_when_named():
    assert log_request("Normalize data/x.tsv with TMM and give me natural log values.").value == "log1p"
    assert log_request("Normalize data/x.tsv with TMM, then ln(x+1).").value == "log1p"


def test_words_about_the_data_or_a_path_ask_for_nothing():
    for task in (
        "Normalize data/x.tsv with TMM.",
        "My data are log2 values; normalize them with TMM.",
        "Normalize data/log/x.tsv with TMM, then run PANDA.",
        "My matrix is log2(TPM+1); normalize it with TMM.",
    ):
        assert not log_request(task).stated, task


def test_declined_and_unsupported():
    assert log_request("Normalize data/x.tsv with SNAIL, no log, then run PCA.").declined
    assert log_request("Normalize data/x.tsv with SNAIL, then run PCA; 不要取 log").declined
    assert log_request("Normalize data/x.tsv with TMM, then log10(x+1).").unsupported


def test_r8_does_not_read_a_log_request_or_the_fpkm_method_as_the_input():
    for task in (
        "Normalize data/x.tsv with TMM and put the result on a log scale.",
        "Normalize data/x.tsv with TMM; I want log2 values for the next step.",
        "Normalize data/x.tsv with FPKM using lengths data/l.tsv.",
        "請用 FPKM 正規化 data/x.tsv",
    ):
        assert non_count_scale(task) == "", task
    for task, scale in (("My data are log2 values; normalize them with TMM.", "log2 values"),
                        ("My matrix is TPM; normalize it with TMM.", "TPM")):
        assert non_count_scale(task) == scale, task


def _normalization(**fields) -> TaskDecision:
    return TaskDecision(action="normalize_expression", in_scope=True, should_execute=True, confidence=1.0,
                        reason="t", **{"normalization_method": "snail", **fields})


def test_auto_log2_before_dimension_reduction_panda_and_lioness():
    auto = with_log_choice(_normalization(then_action="reduce_dimensions"), "Normalize data/x.tsv, then run PCA.")
    assert (auto.log_transform, auto.log_choice) == ("log2p1", "auto")
    for action in ("run_panda", "run_lioness_panda"):  # advisor, 2026-12-06: log first before PANDA too
        chained = with_log_choice(_normalization(then_action=action), "Normalize data/x.tsv, then run PANDA.")
        assert (chained.log_transform, chained.log_choice) == ("log2p1", "auto"), action
    other = with_log_choice(_normalization(then_action="run_puma"), "Normalize data/x.tsv, then run PUMA.")
    assert other.log_transform is None  # outside the six packages: unchanged, the option only
    alone = with_log_choice(_normalization(), "Normalize data/x.tsv.")
    assert alone.log_transform is None
    declined = with_log_choice(_normalization(then_action="reduce_dimensions"),
                               "Normalize data/x.tsv without log, then run PCA.")
    assert declined.log_transform is None
    asked = with_log_choice(_normalization(then_action="run_panda"), "Normalize data/x.tsv, then log2, then run PANDA.")
    assert (asked.log_transform, asked.log_choice) == ("log2p1", "asked")
    no = with_log_choice(_normalization(then_action="run_panda"), "Normalize data/x.tsv with no log, then run PANDA.")
    assert (no.log_transform, no.log_choice) == (None, "declined")


def test_lean_plan_adds_log2_before_pca(tmp_path):
    from test_lean_graph import form, run

    counts = tmp_path / "counts.tsv"
    pd.DataFrame(np.random.default_rng(0).poisson(200, size=(40, 6)),
                 index=[f"G{i}" for i in range(40)], columns=[f"S{j}" for j in range(6)]).to_csv(counts, sep="\t")
    result, _ = run(f"Normalize the raw counts in {counts} with SNAIL, then run PCA on them.",
                    form(steps=["NORMALIZE-EXPRESSION", "DIMENSION-REDUCTION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert (decision.then_action, decision.log_transform, decision.log_choice) == ("reduce_dimensions", "log2p1", "auto")


def _plan(decision: TaskDecision) -> WorkflowPlan:
    evidence = [InputEvidence(field="expression_file", status="provided", value="/data/counts.tsv", reason="stated"),
                InputEvidence(field="output_file", status="defaulted", value="outputs/counts-tmm.tsv", reason="d")]
    return WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="ready", decision=decision.model_dump(),
                        evidence=evidence)


def test_the_option_request_changes_only_the_log_step():
    plain = _normalization(normalization_method="tmm", then_action="run_lioness_panda",
                           later_actions=["run_porcupine"], chain_settings={"PORCUPINE.max_pathway_size": "200"})
    label, _, request = log_option_request(_plan(plain))
    assert label == "Add log2(x+1)"
    assert request == ("Normalize the expression matrix expression_file=/data/counts.tsv normalization_method=tmm "
                       "log_transform=log2p1, then run LIONESS-PANDA, then run PORCUPINE. "
                       "PORCUPINE.max_pathway_size=200;")
    read = normalization_decision(request)
    assert (read.expression_file, read.normalization_method, read.log_transform) == ("/data/counts.tsv", "tmm", "log2p1")
    logged = plain.model_copy(update={"log_transform": "log2p1", "log_choice": "auto"})
    label, _, request = log_option_request(_plan(logged))
    assert label == "Leave out log2(x+1)"
    assert normalization_decision(request).log_transform is None


def test_the_plan_card_offers_it_after_execute():
    from netzoo_agent_core.policy import ProjectPolicyLoader
    from netzoo_agent_core.reply_cards import build_reply_card
    policy = ProjectPolicyLoader(Path(__file__).resolve().parents[1]).load()
    plan = _plan(_normalization(normalization_method="tmm", expression_file="/data/counts.tsv"))
    result = {"plan": plan.model_dump(), "messages": [AIMessage(content="ready")], "reply_kind": "execution",
              "tool_results": [{"action": "normalize_expression", "status": "dry_run", "summary": "preview"}],
              "evaluation": {"status": "completed"}}
    card = build_reply_card(result, NextTurnPrompt(kind="dry_run", question="ready"), policy, task="normalize")
    keys = [step.key for step in card.next_steps]
    assert "log-step" in keys and keys.index("log-step") == (1 if keys[0] == "execute" else 0)
    assert card.next_steps[keys.index("log-step")].resolution == "new_request"


def test_the_plan_says_why_it_was_added():
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    decision = _normalization(expression_file="/data/counts.tsv", then_action="reduce_dimensions",
                              log_transform="log2p1", log_choice="auto")
    text = render_compact_execution_response(_plan(decision), [], None)
    assert "- Then: log2(x+1) of the normalized values -- added because PCA, t-SNE or UMAP comes next" in text


def test_the_plan_says_why_before_panda():
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    decision = _normalization(expression_file="/data/counts.tsv", then_action="run_panda",
                              log_transform="log2p1", log_choice="auto")
    text = render_compact_execution_response(_plan(decision), [], None)
    assert ("- Then: log2(x+1) of the normalized values -- added before PANDA: PANDA starts from the Pearson "
            "co-expression of this matrix, and on the count scale a few very high values can drive a Pearson "
            "correlation; log2(x+1) damps them; say 'no log' to leave it out") in text


def test_normalize_first_says_the_log_step_where_it_follows():
    from netzoo_agent_core.contracts.planning import RawCountSignal
    from netzoo_agent_core.data.normalization import raw_counts_line

    signal = RawCountSignal(expression_file="/d/c.tsv", samples=6, max_value=2400, total_min=10_000, total_max=60_000)
    assert ", takes log2(x+1), then plans PANDA" in raw_counts_line(signal, "PANDA")
    assert ", takes log2(x+1)" not in raw_counts_line(signal, "PUMA")


def test_a_later_normalization_carries_only_an_asked_log():
    from netzoo_agent_core.graph.lean_call import _prep_options

    steps = ["NORMALIZE-EXPRESSION", "LIONESS-PANDA"]
    assert "NORMALIZE-EXPRESSION.log_transform" not in _prep_options(
        "Build priors with SPONGE, normalize my counts with TMM, then build LIONESS networks.", steps)
    assert _prep_options("Build priors with SPONGE, normalize my counts with TMM and log2 the result, then build "
                         "LIONESS networks.", steps)["NORMALIZE-EXPRESSION.log_transform"] == "log2p1"



# -- 2026-12-06: the three weak spots ------------------------------------------------------------------------------

def _normalized(tmp_path, **record) -> Path:
    import json

    matrix = tmp_path / "counts-tmm.tsv"
    matrix.write_text("gene\tS1\tS2\nG1\t1.5\t2.5\n")
    base = {"method": "tmm", "expression_file": str(tmp_path / "counts.tsv"), "log_transform": None}
    (tmp_path / "counts-tmm.tsv.normalization.json").write_text(json.dumps({**base, **record}))
    return matrix


def _panda_plan(matrix: Path, workflow: str = "PANDA", action: str = "run_panda") -> WorkflowPlan:
    made = TaskDecision(action=action, in_scope=True, should_execute=True, confidence=1.0, reason="t",
                        matched_actions=[action])
    evidence = [InputEvidence(field=field, status="provided", value=value, reason="stated")
                for field, value in (("expression_file", str(matrix)), ("motif_file", "/data/motif.tsv"),
                                     ("ppi_file", "/data/ppi.tsv"), ("output_file", "/data/panda.tsv"))]
    return WorkflowPlan(workflow=workflow, objective="run", decision=made.model_dump(), status="ready", evidence=evidence)


def test_a_separate_panda_request_on_an_unlogged_matrix_is_told_and_offered_the_redo(tmp_path):
    from netzoo_agent_core.normalization_request import redo_with_log_request, unlogged_input_line

    plan = _panda_plan(_normalized(tmp_path))
    line = unlogged_input_line(plan)
    assert line.startswith("- Not log-transformed: this matrix was normalized with TMM (edgeR) without log2(x+1).")
    assert "Pearson co-expression" in line
    request = redo_with_log_request(plan)
    assert request == (f"Normalize the expression matrix expression_file={tmp_path / 'counts.tsv'} normalization_method=tmm "
                       "log_transform=log2p1, then run PANDA with motif_file=/data/motif.tsv ppi_file=/data/ppi.tsv.")
    read = normalization_decision(request)
    assert (read.normalization_method, read.log_transform, read.then_action) == ("tmm", "log2p1", "run_panda")


def test_no_note_when_logged_declined_or_another_workflow(tmp_path):
    from netzoo_agent_core.normalization_request import unlogged_input_line

    for record in ({"log_transform": "log2p1"}, {"log_choice": "declined"}):
        folder = tmp_path / str(len(record) + len(str(record)))
        folder.mkdir()
        assert unlogged_input_line(_panda_plan(_normalized(folder, **record))) == ""
    other = tmp_path / "puma"
    other.mkdir()
    assert unlogged_input_line(_panda_plan(_normalized(other), "PUMA", "run_puma")) == ""


def test_the_card_offers_the_redo(tmp_path):
    from netzoo_agent_core.policy import ProjectPolicyLoader
    from netzoo_agent_core.reply_cards import build_reply_card

    plan = _panda_plan(_normalized(tmp_path))
    result = {"plan": plan.model_dump(), "messages": [AIMessage(content="ready")], "reply_kind": "execution",
              "tool_results": [{"action": "run_panda", "status": "dry_run", "summary": "preview"}],
              "evaluation": {"status": "completed"}}
    card = build_reply_card(result, NextTurnPrompt(kind="dry_run", question="ready"),
                            ProjectPolicyLoader(Path(__file__).resolve().parents[1]).load(), task="run PANDA")
    assert [step.key for step in card.next_steps][:2] == ["execute", "redo-with-log"]


def test_the_record_keeps_a_declined_log(tmp_path):
    import json

    from netzoo_agent_core.execution_normalization import _note_log_choice

    record = tmp_path / "o.tsv.normalization.json"
    record.write_text(json.dumps({"method": "tmm", "log_transform": None}))
    _note_log_choice(record, "declined")
    assert json.loads(record.read_text())["log_choice"] == "declined"
    _note_log_choice(tmp_path / "missing.json", "declined")  # no record (dry run): nothing written
    assert not (tmp_path / "missing.json").exists()


def test_fpkm_with_log_says_what_the_pseudocount_does():
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    decision = _normalization(normalization_method="fpkm", expression_file="/data/counts.tsv",
                              log_transform="log2p1", log_choice="asked")
    text = render_compact_execution_response(_plan(decision), [], None)
    assert "- Note: FPKM values below 1, common for lowly expressed genes, all end between 0 and 1" in text
    plain = decision.model_copy(update={"normalization_method": "tmm"})
    assert "FPKM values below 1" not in render_compact_execution_response(_plan(plain), [], None)
