"""PCA, t-SNE and UMAP on any numeric table (2026-11-30, user): words read by code, the table contract, the runner, the
lean decision, the plan and the chain after a step whose output is a table."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from dimred_core import input_report, load_table  # noqa: E402
from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.dimred_request import build_dimred_decision, methods_named, read_settings, request_paths  # noqa: E402

LIONESS = ROOT / "data" / "porcupine-toy" / "lioness_panda_network.txt"


def _table(path: Path, rows: int = 40, columns: int = 10, seed: int = 0) -> Path:
    values = np.random.default_rng(seed).normal(size=(rows, columns))
    pd.DataFrame(values, index=[f"G{i}" for i in range(rows)],
                 columns=[f"S{j}" for j in range(columns)]).rename_axis("gene").to_csv(path, sep="\t")
    return path


# --- words ------------------------------------------------------------------------------------------------------------

def test_methods_are_read_from_the_words_and_a_negated_one_is_not():
    assert methods_named("Run UMAP on data/x.tsv") == ["umap"]
    assert methods_named("a principal component analysis of my table") == ["pca"]
    assert methods_named("Show t-SNE and UMAP of x.csv") == ["tsne", "umap"]
    assert methods_named("UMAP, not t-SNE, of data/x.tsv") == ["umap"]


def test_settings_are_read_only_when_stated():
    assert read_settings("Run UMAP with 15 neighbors in 3D, seed 7") == {"n_neighbors": 15, "n_components": 3,
                                                                         "seed": 7}
    assert read_settings("PCA, 3 components, standardize the features; samples are rows") == {
        "n_components": 3, "observations": "rows", "scale_data": True}
    assert read_settings("t-SNE with perplexity 10") == {"perplexity": 10.0}
    assert read_settings("Run PCA on data/x.tsv") == {}


def test_the_table_is_the_one_path_left_after_groups_and_output():
    assert request_paths("UMAP of data/net.txt coloured by groups data/g.tsv, save it to out/u.tsv") == {
        "groups_file": "data/g.tsv", "output_file": "out/u.tsv", "table_file": "data/net.txt"}


def test_no_method_named_is_pca_said_as_the_default():
    decision = build_dimred_decision("Reduce the dimensions of data/x.tsv")
    assert decision.reduction_method == "pca" and "default" in decision.reason


# --- table contract ---------------------------------------------------------------------------------------------------

def test_lioness_networks_are_read_with_samples_as_points():
    table = load_table(str(LIONESS))
    assert table.observations == "columns" and len(table.point_ids) == 12
    assert table.point_ids[0] == "TCGA-S01" and table.text_columns == ["tf", "gene"]


def test_rows_can_be_the_samples(tmp_path):
    table = load_table(str(_table(tmp_path / "t.tsv", rows=40, columns=10)), "rows")
    assert table.observations == "rows" and table.values.shape == (40, 10)


def test_too_few_points_and_bad_settings_are_refused_with_the_reason(tmp_path):
    small = _table(tmp_path / "s.tsv", rows=30, columns=4)
    report, ok, _ = input_report(str(small), "o.tsv", "umap", "columns")
    assert not ok and "UMAP needs at least 5 points; the table has 4" in report
    report, ok, _ = input_report(str(LIONESS), "o.tsv", "tsne", perplexity=20)
    assert not ok and "perplexity must be above 0 and below the 12 points" in report


def test_missing_and_constant_features_are_dropped_and_counted(tmp_path):
    path = _table(tmp_path / "m.tsv", rows=20, columns=6)
    frame = pd.read_csv(path, sep="\t", index_col=0)
    frame.iloc[0, 2] = np.nan
    frame.iloc[1, :] = 5.0
    frame.to_csv(path, sep="\t")
    table = load_table(str(path), "columns")
    assert table.dropped_missing == 1 and table.dropped_constant == 1 and table.values.shape == (6, 18)


# --- runner -----------------------------------------------------------------------------------------------------------

DIMRED_PYTHON = Path("/opt/conda/envs/netzoo-dimred/bin/python")
"""The image runs the runner in its own environment (run-dimred); the netzoo environment has no scikit-learn."""


def _runner_python(module: str) -> str:
    if DIMRED_PYTHON.is_file():
        return str(DIMRED_PYTHON)
    if importlib.util.find_spec(module) is None:
        pytest.skip(f"{module} is not installed here (it is in the image's netzoo-dimred environment)")
    return sys.executable


@pytest.mark.parametrize("method", ["pca", "tsne", "umap"])
def test_the_runner_writes_coordinates_plot_and_record(tmp_path, method):
    python = _runner_python("umap" if method == "umap" else "sklearn")
    groups = tmp_path / "groups.tsv"
    groups.write_text("".join(f"TCGA-S{i:02d}\t{'A' if i <= 6 else 'B'}\n" for i in range(1, 13)), encoding="utf-8")
    output = tmp_path / f"{method}.tsv"
    done = subprocess.run([python, str(ROOT / "scripts" / "run_dimension_reduction.py"), "-i", str(LIONESS),
                           "-o", str(output), "-m", method, "-g", str(groups)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    coords = pd.read_csv(output, sep="\t")
    assert len(coords) == 12 and list(coords.columns[:2]) == ["point", "group"] and coords.shape[1] == 4
    assert output.with_suffix(".png").stat().st_size > 0
    record = json.loads(output.with_name(output.name + ".dimred.json").read_text())
    assert record["settings"]["method"] == method and record["points"] == 12
    assert (record["explained_variance_ratio"] is not None) == (method == "pca")


# --- lean decision, plan, chain ---------------------------------------------------------------------------------------

def test_the_decider_sees_the_step_as_an_analysis_not_a_preparation():
    from netzoo_agent_core.lean import prep_steps, tool_names

    assert "DIMENSION-REDUCTION" in tool_names() and "DIMENSION-REDUCTION" not in prep_steps()


def test_a_umap_request_is_planned_with_its_table_and_settings():
    import netzoo_agent as agent
    from test_lean_graph import form, run

    task = f"Run UMAP with 5 neighbors on {LIONESS.relative_to(ROOT)}."
    result, _ = run(task, form(steps=["DIMENSION-REDUCTION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.action == "reduce_dimensions" and decision.reduction_method == "umap"
    assert decision.n_neighbors == 5 and decision.table_file == str(LIONESS.relative_to(ROOT))
    notes = decision.core.evidence["lean"]["notes"]
    assert any(note.startswith("DIMENSION-REDUCTION: UMAP (from your request)") for note in notes)
    plan = agent.build_workflow_plan(decision, task, profile=agent.UserProfile(profile_id="t"), retrieved_episodes=[])
    assert plan.status == "ready" and plan.missing_inputs == []
    output = next(item for item in plan.evidence if item.field == "output_file")
    assert output.status == "defaulted" and output.value.endswith("umap.tsv")


def test_several_methods_named_are_asked_which_runs_first():
    from test_lean_graph import form, run

    result, _ = run("Show me t-SNE and UMAP of data/x.tsv.", form(steps=["DIMENSION-REDUCTION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.core.kind == "ASK" and "t-SNE or UMAP" in decision.core.facts[0].question


def test_after_lioness_the_networks_are_the_table_and_the_typed_text_carries_them():
    from netzoo_agent_core.cli.chain_steps import next_parameters, produced_input
    from netzoo_agent_core.cli.follow_up import chain_next, chain_next_task
    from netzoo_agent_core.contracts.interaction import ContextualReplyResolution
    from netzoo_agent_core.contracts.state import NextTurnPrompt
    from test_lean_graph import form, run

    lioness = TaskDecision(action="run_lioness_panda", in_scope=True, should_execute=True, confidence=1.0, reason="x",
                           lioness_output="outputs/x/lioness.txt", then_action="reduce_dimensions",
                           chain_settings={"DIMENSION-REDUCTION.reduction_method": "umap"})
    carried = produced_input(lioness, "reduce_dimensions")
    assert carried == {"table_file": "outputs/x/lioness.txt"}
    prompt = NextTurnPrompt(kind="recommended_workflow", question="q", continuation_action="reduce_dimensions",
                            carried_inputs=carried, carried_parameters=next_parameters(lioness, "reduce_dimensions"))
    task = chain_next_task(prompt)
    assert "DIMENSION-REDUCTION.table_file=outputs/x/lioness.txt;" in task
    assert "DIMENSION-REDUCTION.reduction_method=umap;" in task
    chain = chain_next(prompt, ContextualReplyResolution(kind="accept_workflow", reason="continue"), task)
    result, _ = run(task, form(), chain_next=chain.model_dump())  # the step travels typed (stage 2)
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.action == "reduce_dimensions" and decision.reduction_method == "umap"
    assert decision.table_file == "outputs/x/lioness.txt"


def test_dimension_reduction_waits_for_execute_like_a_transform():
    from netzoo_agent_core.routing.authorization import action_operation_kind

    assert action_operation_kind("reduce_dimensions") == "transform"


# --- raw-count reminder (2026-11-30, user) -----------------------------------------------------------------------------

def _counts(path: Path) -> Path:
    rng = np.random.default_rng(3)
    depth = np.linspace(1.0, 4.0, 8)  # sample totals 4-fold apart
    values = rng.poisson(lam=np.outer(rng.uniform(5, 400, 300), depth))
    pd.DataFrame(values, index=[f"ENSG{i:011d}" for i in range(300)],
                 columns=[f"S{j}" for j in range(8)]).rename_axis("gene_id").to_csv(path, sep="\t")
    return path


def _plan(task: str, steps: list[str]):
    import netzoo_agent as agent
    from test_lean_graph import form, run

    result, _ = run(task, form(steps=steps))
    decision = TaskDecision.model_validate(result["decision"])
    return agent.build_workflow_plan(decision, task, profile=agent.UserProfile(profile_id="t"), retrieved_episodes=[])


def test_raw_counts_are_reminded_and_normalize_first_keeps_the_method_and_settings(tmp_path):
    from netzoo_agent_core.data.normalization import raw_counts_line
    from netzoo_agent_core.normalization_request import normalize_first_request
    from test_lean_graph import form, run

    counts = _counts(tmp_path / "counts.tsv")
    plan = _plan(f"Run UMAP with 5 neighbors on {counts}.", ["DIMENSION-REDUCTION"])
    assert plan.raw_counts is not None
    line = raw_counts_line(plan.raw_counts, plan.workflow)
    assert line.startswith("- Table values: look like raw counts") and "by sequencing depth rather than by biology" in line
    request = normalize_first_request(plan)
    assert request == (f"Normalize the expression matrix expression_file={counts} first, then run UMAP "
                       "(DIMENSION-REDUCTION) on the normalized matrix. DIMENSION-REDUCTION.reduction_method=umap; "
                       "DIMENSION-REDUCTION.n_neighbors=5;")
    result, _ = run(request, form(steps=["NORMALIZE-EXPRESSION", "DIMENSION-REDUCTION"]))
    decision = TaskDecision.model_validate(result["decision"])
    assert decision.action == "normalize_expression" and decision.then_action == "reduce_dimensions"
    assert decision.chain_settings == {"DIMENSION-REDUCTION.reduction_method": "umap",
                                       "DIMENSION-REDUCTION.n_neighbors": "5"}


def test_no_reminder_for_networks_normalized_matrices_or_stated_scales(tmp_path):
    assert _plan(f"Run PCA on {LIONESS.relative_to(ROOT)}.", ["DIMENSION-REDUCTION"]).raw_counts is None
    counts = _counts(tmp_path / "counts.tsv")
    (tmp_path / "counts.tsv.normalization.json").write_text("{}", encoding="utf-8")  # a normalization made it
    assert _plan(f"Run PCA on {counts}.", ["DIMENSION-REDUCTION"]).raw_counts is None
    other = _counts(tmp_path / "values.tsv")
    assert _plan(f"Run PCA on the TPM values in {other}.", ["DIMENSION-REDUCTION"]).raw_counts is None


def test_the_then_line_names_the_method_and_asks_for_nothing_more():
    from netzoo_agent_core.contracts import InputEvidence, ToolExecutionResult, WorkflowPlan
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    decision = TaskDecision(action="normalize_expression", in_scope=True, should_execute=True, confidence=1.0,
                            reason="x", expression_file="data/c.tsv", output_file="o/c-snail.tsv",
                            normalization_method="snail", then_action="reduce_dimensions",
                            chain_settings={"DIMENSION-REDUCTION.reduction_method": "umap"})
    plan = WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="ready", decision=decision.model_dump(),
                        evidence=[InputEvidence(field="expression_file", status="provided", value="data/c.tsv",
                                                reason="named"),
                                  InputEvidence(field="output_file", status="defaulted", value="o/c-snail.tsv",
                                                reason="default")])
    result = ToolExecutionResult(action="normalize_expression", status="dry_run", summary="dry run", raw_output="```bash\nrun-pysnail\n```")
    text = render_compact_execution_response(plan, [result], None)
    assert ("- UMAP (DIMENSION-REDUCTION) on the normalized matrix: planned after this step runs, once you confirm "
            "it; it reads the normalized matrix as its table, so no other input is needed.") in text
    assert "its other inputs are asked then" not in text
