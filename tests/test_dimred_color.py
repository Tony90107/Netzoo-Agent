"""Colour PCA, t-SNE and UMAP points by metadata columns (2026-12-06, user: "tSNE、PCA、Umap 選不同欄位標記（Discrete、
Continuous -> z score）"): the column contract, the words read by code, the plan and the runner's plots and record."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from dimred_core import (  # noqa: E402
    color_columns,
    color_plot_path,
    input_report,
    load_table,
    parse_color_type,
    split_color_by,
)
from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.dimred_request import (  # noqa: E402
    build_dimred_decision,
    color_line,
    color_request,
    read_settings,
    request_paths,
)

LIONESS = ROOT / "data" / "porcupine-toy" / "lioness_panda_network.txt"
POINTS = [f"TCGA-S{i:02d}" for i in range(1, 13)]  # the samples of LIONESS


def _metadata(path: Path, skip: tuple[str, ...] = ("TCGA-S12",), no_age: tuple[str, ...] = ("TCGA-S05",)) -> Path:
    rows = ["sample\tstage\tage\ttissue\tbmi"]
    for index, point in enumerate(POINTS, start=1):
        if point in skip:
            continue
        age = "" if point in no_age else f"{40 + index * 2.5:.1f}"
        rows.append(f"{point}\t{index % 3 + 1}\t{age}\t{'lung' if index <= 6 else 'liver'}\t{18 + index}")
    rows.append("OTHER\t1\t50\tlung\t20")  # a row naming no point
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


# --- column contract --------------------------------------------------------------------------------------------------

def test_types_are_detected_from_the_values(tmp_path):
    columns, lines, problems = color_columns(str(_metadata(tmp_path / "m.tsv")), POINTS, "stage,age,tissue,bmi")
    assert problems == []
    kinds = {column.name: (column.kind, column.kind_source) for column in columns}
    assert kinds == {"stage": ("discrete", "auto"), "age": ("continuous", "auto"), "tissue": ("discrete", "auto"),
                     "bmi": ("continuous", "auto")}  # bmi: whole numbers, but 11 distinct and none repeated
    stage = columns[0]
    assert stage.categories == {"1": 3, "2": 4, "3": 4}  # numeric order, with counts
    assert "whole numbers with 3 distinct values, some repeated" in stage.why
    assert columns[2].categories == {"liver": 5, "lung": 6} and "text values" in columns[2].why


def test_continuous_columns_are_z_scored_over_the_points_with_a_value(tmp_path):
    columns, lines, _ = color_columns(str(_metadata(tmp_path / "m.tsv")), POINTS, "age")
    age = columns[0]
    present = age.z[np.isfinite(age.z)]
    assert len(present) == 10  # 12 points, one not in the table, one without a value
    assert abs(present.mean()) < 1e-9 and abs(present.std(ddof=1) - 1) < 1e-9
    assert np.isnan(age.z[POINTS.index("TCGA-S05")]) and np.isnan(age.z[POINTS.index("TCGA-S12")])
    assert any("drawn as a z-score" in line and "colour bar" in line for line in lines)


def test_missing_values_and_unmatched_ids_are_named_not_dropped(tmp_path):
    columns, lines, _ = color_columns(str(_metadata(tmp_path / "m.tsv")), POINTS, "age")
    report = "\n".join(lines)
    assert "11 of 12 points found" in report and "1 metadata row names no point of the table" in report
    assert "not in the metadata table: 1 point (TCGA-S12); drawn grey" in report
    assert "1 point with no value (TCGA-S05), drawn grey as 'missing value'" in report
    assert columns[0].absent == ["TCGA-S12"] and columns[0].no_value == ["TCGA-S05"]
    assert len(columns[0].values) == 12  # every point keeps its place


def test_the_type_can_be_overridden_and_impossible_types_are_refused(tmp_path):
    meta = str(_metadata(tmp_path / "m.tsv"))
    columns, _, problems = color_columns(meta, POINTS, "stage,bmi", "stage=continuous,bmi=discrete")
    assert problems == [] and [(c.kind, c.kind_source) for c in columns] == [("continuous", "requested"),
                                                                             ("discrete", "requested")]
    assert columns[0].why == "as requested (detected: discrete)"
    _, _, problems = color_columns(meta, POINTS, "tissue", "continuous")
    assert problems == ["column 'tissue' cannot be continuous: it has text values (e.g. 'lung')"]


def test_unknown_columns_no_match_and_no_table_are_refused_with_the_reason(tmp_path):
    meta = str(_metadata(tmp_path / "m.tsv"))
    _, _, problems = color_columns(meta, POINTS, "grade")
    assert problems == ["column 'grade' is not in m.tsv; its columns are stage, age, tissue, bmi"]
    _, _, problems = color_columns(meta, ["X1", "X2", "X3"], "stage")
    assert problems and problems[0].startswith("no point id of the table (e.g. X1, X2, X3) is in any column")
    _, _, problems = color_columns("", POINTS, "stage")
    assert problems and "needs a metadata table (metadata_file)" in problems[0]


def test_a_metadata_table_with_the_samples_as_columns_is_read_too(tmp_path):
    path = tmp_path / "wide.csv"
    path.write_text("field," + ",".join(POINTS) + "\n" + "stage," + ",".join("AB"[i % 2] for i in range(12)) + "\n",
                    encoding="utf-8")
    columns, lines, problems = color_columns(str(path), POINTS, "stage")
    assert problems == [] and columns[0].categories == {"A": 6, "B": 6} and "12 of 12 points found" in lines[0]


def test_color_settings_parse_and_plot_names():
    assert split_color_by(" stage, age ,stage") == ["stage", "age"] and split_color_by(["a", ""]) == ["a"]
    assert parse_color_type("discrete", ["a", "b"]) == ({"a": "discrete", "b": "discrete"}, [])
    assert parse_color_type("b=continuous", ["a", "b"]) == ({"a": "auto", "b": "continuous"}, [])
    assert parse_color_type("c=discrete", ["a"])[1] == ["color_type names 'c', which is not a colour-by column (a)"]
    assert color_plot_path("out/u.tsv", "tumor stage").name == "u.color-tumor_stage.png"


def test_the_input_check_reports_the_colouring_and_refuses_a_bad_column(tmp_path):
    meta = str(_metadata(tmp_path / "m.tsv"))
    report, ok, _ = input_report(str(LIONESS), "o.tsv", "pca", metadata_file=meta, color_by="stage,age")
    assert ok and "- colour by stage: discrete" in report and "- colour by age: continuous" in report
    report, ok, _ = input_report(str(LIONESS), "o.tsv", "pca", metadata_file=meta, color_by="grade")
    assert not ok and "- error: column 'grade' is not in m.tsv" in report


# --- words ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("task, expected", [
    ("Run UMAP on data/x.tsv, colour by stage and age using metadata data/m.tsv; treat stage as discrete.",
     {"color_by": "stage,age", "color_type": "stage=discrete"}),
    ("PCA of data/x.tsv coloured by tissue, age (continuous) from data/m.tsv",
     {"color_by": "tissue,age", "color_type": "age=continuous"}),
    ("Run PCA on data/x.tsv and colour by age as a z-score, metadata in data/m.tsv",
     {"color_by": "age", "color_type": "age=continuous"}),
    ('t-SNE of data/x.tsv, color the points by the column "tumor stage" with annotation data/a.csv',
     {"color_by": "tumor stage"}),
    ("Run PCA on data/x.tsv and colour by age.", {"color_by": "age"}),
    ("對 data/x.tsv 做 UMAP，依 stage 和 age 欄位標記，stage 為離散，metadata 在 data/m.tsv",
     {"color_by": "stage,age", "color_type": "stage=discrete"}),
    ("UMAP of data/net.txt coloured by groups data/g.tsv, save it to out/u.tsv", {}),
    ("tSNE、PCA、Umap 選不同欄位標記（Discrete、Continuous -> z score）", {}),  # no column named: none guessed
])
def test_colour_columns_and_types_are_read_from_the_words(task, expected):
    assert color_request(task) == expected


def test_the_file_the_colouring_names_is_the_metadata_table_and_a_groups_file_stays_one():
    assert request_paths("PCA of data/x.tsv coloured by tissue from data/m.tsv") == {
        "metadata_file": "data/m.tsv", "table_file": "data/x.tsv"}
    assert request_paths("UMAP of data/net.txt coloured by groups data/g.tsv") == {
        "groups_file": "data/g.tsv", "table_file": "data/net.txt"}


def test_a_z_score_for_the_colour_does_not_scale_the_features():
    assert read_settings("Run PCA on data/x.tsv and colour by age as a z-score, metadata data/m.tsv") == {}
    assert read_settings("Run PCA on data/x.tsv with z-scores") == {"scale_data": True}


def test_the_decision_and_the_note_carry_the_colouring():
    decision = build_dimred_decision("Run UMAP on data/x.tsv, colour by stage and age using metadata data/m.tsv; "
                                     "treat stage as discrete.")
    assert (decision.metadata_file, decision.color_by, decision.color_type) == ("data/m.tsv", "stage,age",
                                                                                "stage=discrete")
    line = color_line("Run PCA on data/x.tsv and colour by stage (discrete), metadata data/m.tsv")
    assert line.startswith("colour by stage (discrete, a colour per category with a legend, from your request)")
    assert "metadata table data/m.tsv (from your request)" in line
    assert "names no column" in color_line("tSNE、PCA、Umap 選不同欄位標記（Discrete、Continuous -> z score）")


# --- plan -------------------------------------------------------------------------------------------------------------

def _plan(task: str):
    import netzoo_agent as agent
    from test_lean_graph import form, run

    result, _ = run(task, form(steps=["DIMENSION-REDUCTION"]))
    decision = TaskDecision.model_validate(result["decision"])
    return decision, agent.build_workflow_plan(decision, task, profile=agent.UserProfile(profile_id="t"),
                                               retrieved_episodes=[])


def test_the_plan_shows_the_columns_their_types_and_one_plot_each(tmp_path):
    from netzoo_agent_core.contracts import ToolExecutionResult
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    meta = _metadata(tmp_path / "m.tsv")
    decision, plan = _plan(f"Run UMAP on {LIONESS.relative_to(ROOT)}, colour by stage and age using metadata {meta}; "
                           "treat stage as discrete.")
    assert plan.status == "ready" and plan.missing_inputs == []
    assert any(note.startswith("DIMENSION-REDUCTION: UMAP") and "colour by stage (discrete" in note
               for note in decision.core.evidence["lean"]["notes"])
    assert next(item for item in plan.evidence if item.field == "metadata_file").status == "provided"
    result = ToolExecutionResult(action="reduce_dimensions", status="dry_run", summary="dry run", raw_output="x")
    text = render_compact_execution_response(plan, [result], None)
    assert "Colouring\n- Colour by: stage (discrete, a colour per category with a legend, from your request), age " \
           "(type read from the values" in text
    assert "- Scatter plot coloured by stage: " in text and text.count(".color-") == 2


def test_colouring_without_a_metadata_table_asks_for_it():
    _, plan = _plan(f"Run PCA on {LIONESS.relative_to(ROOT)} and colour by age.")
    assert plan.status == "needs_input" and plan.missing_inputs == ["metadata_file"]
    assert "Colouring by age needs a metadata table" in next(
        item.reason for item in plan.evidence if item.field == "metadata_file")


def test_a_later_step_carries_the_colouring():
    from netzoo_agent_core.graph.lean_call import _prep_options

    held = _prep_options("Normalize data/c.tsv with SNAIL, then UMAP coloured by stage, metadata data/m.tsv",
                         ["DIMENSION-REDUCTION"])
    assert held["DIMENSION-REDUCTION.color_by"] == "stage"
    assert held["DIMENSION-REDUCTION.metadata_file"] == "data/m.tsv"


def test_the_expected_outputs_include_each_coloured_plot():
    from netzoo_agent_core.routing.results import _expected_artifacts

    decision = TaskDecision(action="reduce_dimensions", in_scope=True, should_execute=True, confidence=1.0, reason="x",
                            output_file="out/u.tsv", color_by="stage,age")
    assert _expected_artifacts(decision, "reduce_dimensions") == [
        "out/u.tsv", "out/u.png", "out/u.color-stage.png", "out/u.color-age.png", "out/u.tsv.dimred.json"]


# --- runner -----------------------------------------------------------------------------------------------------------

def test_the_runner_draws_one_plot_per_column_and_records_types(tmp_path):
    from test_dimension_reduction import _runner_python

    python = _runner_python("sklearn")
    meta = _metadata(tmp_path / "m.tsv")
    output = tmp_path / "pca.tsv"
    done = subprocess.run([python, str(ROOT / "scripts" / "run_dimension_reduction.py"), "-i", str(LIONESS),
                           "-o", str(output), "-m", "pca", "--metadata", str(meta), "--color-by", "stage,age",
                           "--color-by", "tissue"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    for column in ("stage", "age", "tissue"):
        assert color_plot_path(output, column).stat().st_size > 0
    import pandas as pd

    coords = pd.read_csv(output, sep="\t")
    assert list(coords.columns) == ["point", "PC1", "PC2", "stage", "age", "age_zscore", "tissue"]
    assert coords["age"].isna().sum() == 2 and coords["tissue"].isna().sum() == 1
    record = json.loads(output.with_name(output.name + ".dimred.json").read_text())
    by = {item["column"]: item for item in record["color_by"]}
    assert by["stage"]["type"] == "discrete" and by["stage"]["categories"] == {"1": 3, "2": 4, "3": 4}
    assert by["age"]["type"] == "continuous" and by["age"]["scale"].startswith("z-score")
    assert by["age"]["points_without_value"] == ["TCGA-S05"] and by["age"]["points_not_in_metadata"] == ["TCGA-S12"]


def test_the_table_points_match_the_metadata_ids():
    assert load_table(str(LIONESS)).point_ids == POINTS
