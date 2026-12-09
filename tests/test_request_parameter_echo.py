from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.interpretation.request_parameters import extract_explicit_request_parameters  # noqa: E402

_DATASET = "tests/fixtures/manual_tests/gene_existence/dataset_a"
_FILES = (
    f"{_DATASET}/expression.tsv {_DATASET}/motif.tsv {_DATASET}/ppi.tsv"
)


def test_an_output_file_is_not_captured_as_a_directory():
    """"輸出到 X" and "output to X" must not disagree about what X is."""
    chinese = extract_explicit_request_parameters(
        f"用 {_FILES} 跑 PANDA，輸出到 outputs/result.tsv"
    )
    english = extract_explicit_request_parameters(
        f"Run PANDA with {_FILES}, output to outputs/result.tsv"
    )

    assert chinese.get("output_file") == "outputs/result.tsv"
    assert english.get("output_file") == "outputs/result.tsv"
    assert "output_dir" not in chinese
    assert "output_dir" not in english


def test_a_real_directory_is_still_a_directory():
    parameters = extract_explicit_request_parameters(
        "跑 BONOBO，expression_file=data/bonobo-toy/expression.tsv，輸出資料夾 outputs/bonobo"
    )

    assert parameters["output_dir"] == "outputs/bonobo"
    assert "output_file" not in parameters


def test_gpu_preference_is_extracted_as_a_typed_workflow_control():
    assert extract_explicit_request_parameters(
        "Prefer GPU acceleration if the selected workflow supports it."
    )["computing"] == "gpu"
    assert extract_explicit_request_parameters(
        "Run OTTER with computing=cpu and precision=single."
    ) == {"computing": "cpu", "precision": "single"}


def test_a_word_after_to_or_is_is_not_bound_as_an_input_file():
    """2026-12-06: "a Hallmark GMT to find heterogeneous pathways" bound pathway_file to "find" (live MCP), and "the
    expression to build networks" expression_file to "build". After at/as/is/to only a path-like value counts."""
    from netzoo_agent_core.interpretation.request_parameters import extract_explicit_request_parameters as read

    assert "pathway_file" not in read("Run PORCUPINE with a Hallmark GMT to find heterogeneous pathways.")
    assert "expression_file" not in read("Use the expression to build LIONESS networks for 40 tumours.")
    assert read("the GMT is data/h.gmt")["pathway_file"] == "data/h.gmt"
    assert read("pathway_file = data/h.gmt")["pathway_file"] == "data/h.gmt"
    assert read("GMT: hallmark")["pathway_file"] == "hallmark"  # an assignment still binds a bare name
    assert read("write the output to results/run1")["output_dir"] == "results/run1"
