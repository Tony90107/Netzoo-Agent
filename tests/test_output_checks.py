"""Output content checks and the run manifest (architecture repair phase 6, 2026-12-01), on deliberately broken toy
outputs. No model calls, no workflow runs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.data.artifacts import validate_output_artifacts  # noqa: E402
from netzoo_agent_core.data.output_checks import check_npy, check_table_values, table_ids  # noqa: E402

TOY = {"expression_file": "data/official-toy/ToyExpressionData.txt",
       "motif_file": "data/official-toy/ToyMotifData.txt", "ppi_file": "data/official-toy/ToyPPIData.txt"}


def _panda(tmp_path: Path, rows: list[str]) -> list[str]:
    output = tmp_path / "panda.tsv"
    output.write_text("tf\tgene\tmotif\tforce\n" + "".join(row + "\n" for row in rows))
    decision = TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1, reason="t",
                            output_file=str(output), **TOY)
    return validate_output_artifacts("run_panda", decision).errors


def test_a_panda_network_from_the_inputs_passes(tmp_path):
    assert _panda(tmp_path, ["AHR\tAACSL\t1\t0.5", "AR\tAAK1\t0\t-0.3"]) == []


@pytest.mark.parametrize(("rows", "says"), [
    (["AHR\tAACSL\t1\tnan", "AR\tAAK1\t0\t-0.3"], "non-numeric"),        # NaN is read as not a number
    (["AHR\tAACSL\t1\tinf", "AR\tAAK1\t0\t-0.3"], "NaN, infinite"),
    (["AHR\tAACSL\t1\t1", "AR\tAAK1\t1\t1"], "one constant value"),
    (["NOTATF\tAACSL\t1\t0.5", "AR\tAAK1\t0\t-0.3"], "TFs that no input has"),
    (["AHR\tNOTAGENE\t1\t0.5", "AR\tAAK1\t0\t-0.3"], "genes that no input has"),
])
def test_a_broken_panda_network_fails(tmp_path, rows, says):
    errors = _panda(tmp_path, rows)
    assert any(says in error for error in errors), errors


def test_lioness_npy_with_nan_or_one_value_fails(tmp_path):
    good, nan, flat = tmp_path / "g.npy", tmp_path / "n.npy", tmp_path / "f.npy"
    np.save(good, np.arange(12.0).reshape(3, 4))
    np.save(nan, np.array([[1.0, np.nan], [2.0, 3.0]]))
    np.save(flat, np.ones((3, 3)))
    assert check_npy(good, "L") == []
    assert "NaN or infinite" in check_npy(nan, "L")[0]
    assert "constant" in check_npy(flat, "L")[0]


def test_a_prior_of_ones_is_allowed_but_not_a_nan_weight(tmp_path):
    prior = tmp_path / "motif_prior.tsv"
    prior.write_text("AHR\tAACSL\t1\nAR\tAAK1\t1\n")
    assert check_table_values(prior, "p", first_value_column=2, header=False, constant_ok=True) == []
    prior.write_text("AHR\tAACSL\t1\nAR\tAAK1\tNaN\n")
    assert check_table_values(prior, "p", first_value_column=2, header=False, constant_ok=True)


def test_identifiers_skip_a_header_row(tmp_path):
    table = tmp_path / "e.tsv"
    table.write_text("gene\ts1\ts2\nTP53\t1\t2\nMYC\t3\t4\n")
    assert table_ids(str(table)) == {"TP53", "MYC"}
    table.write_text("TP53\t1\t2\nMYC\t3\t4\n")
    assert table_ids(str(table)) == {"TP53", "MYC"}


def test_a_successful_step_writes_a_manifest_with_hashes_and_versions(tmp_path):
    from netzoo_agent_core.contracts.run_verdict import RunVerdict
    from netzoo_agent_core.run_manifest import write_run_manifest

    output = tmp_path / "panda.tsv"
    output.write_text("tf\tgene\tmotif\tforce\nAHR\tAACSL\t1\t0.5\n")
    decision = TaskDecision(action="run_panda", in_scope=True, should_execute=True, confidence=1, reason="t",
                            output_file=str(output), with_header=False,
                            run_verdict=RunVerdict(action="run_panda", verdict="contract_rules", request_sha256="abc"),
                            **TOY)
    path = write_run_manifest(decision, action="run_panda", raw_output="Command: `run-panda --x`\nExit code: 0",
                              status="success", artifacts=[str(output)], directory=tmp_path)
    record = json.loads(Path(path).read_text())
    assert record["command"] == "run-panda --x" and record["status"] == "success"
    assert set(record["inputs"]) == {"expression_file", "motif_file", "ppi_file"}
    assert all(len(item["sha256"]) == 64 for item in record["inputs"].values())
    assert record["outputs"][0]["sha256"] and record["settings"] == {"with_header": False}
    assert record["settings_defaulted"] == []
    assert record["approved_under"] == {"verdict": "contract_rules", "action": "run_panda", "request_sha256": "abc"}
    assert len(record["agent"]["switches_sha256"]) == 64 and "python" in record["software"]


def test_the_manifest_records_defaults_used_and_hashes_a_10x_folder(tmp_path):
    from netzoo_agent_core.run_manifest import write_run_manifest

    folder = tmp_path / "counts_10x"
    folder.mkdir()
    (folder / "matrix.mtx").write_text("%%MatrixMarket\n")
    (folder / "barcodes.tsv").write_text("AAAC-1\n")
    decision = TaskDecision(action="run_porcupine", in_scope=True, should_execute=True, confidence=1, reason="t",
                            sample_network_file=str(folder / "matrix.mtx"), n_permutations=500)
    record = json.loads(Path(write_run_manifest(decision, action="run_porcupine", raw_output="", status="success",
                                                artifacts=[], directory=tmp_path)).read_text())
    assert record["settings"]["n_permutations"] == 500 and "n_permutations" not in record["settings_defaulted"]
    assert "min_pathway_size" in record["settings_defaulted"]
    decision = TaskDecision(action="run_scorpion", in_scope=True, should_execute=True, confidence=1, reason="t",
                            cell_expression_file=str(folder))
    record = json.loads(Path(write_run_manifest(decision, action="run_scorpion", raw_output="", status="success",
                                                artifacts=[], directory=tmp_path)).read_text())
    cells = record["inputs"]["cell_expression_file"]
    assert cells["directory"] and set(cells["files"]) == {"matrix.mtx", "barcodes.tsv"} and len(cells["sha256"]) == 64
