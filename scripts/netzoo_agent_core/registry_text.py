"""The registered workflows and preparation steps as text, one line each, from workflows/*.yaml and the registry
(moved here from graph/jev_guard_call.py, architecture repair 4.3, 2026-11-30): the lean decider's tool list, the Jev
guard's state and the B1 baseline's tool descriptions all read it, so it belongs to none of them."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

__all__ = ["dimension_reduction_line", "registry_text"]

WORKFLOWS = Path(__file__).resolve().parents[2] / "workflows"


@lru_cache(maxsize=1)
def registry_text() -> str:
    lines = []
    for path in sorted(WORKFLOWS.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        cap = spec.get("output_capability") or {}
        controls = []
        for control in spec.get("controls") or []:
            bits = [control["name"], control.get("type", "")]
            if control.get("allowed_values"):
                bits.append("one of " + "/".join(map(str, control["allowed_values"])))
            if control.get("minimum") is not None or control.get("maximum") is not None:
                bits.append(f"range {control.get('minimum')}..{control.get('maximum')}")
            controls.append(" ".join(bit for bit in bits if bit))
        regulators = ("; regulators " + ", ".join(cap["regulator_types"])) if cap.get("regulator_types") else ""
        lines.append(
            f"- {spec['workflow']}: {spec['description'].strip()} Produces {cap.get('artifact_type')} "
            f"({', '.join(cap.get('granularities') or [])}{regulators}). "
            f"Required inputs: {', '.join(spec.get('required_inputs') or [])}. "
            f"Controls: {'; '.join(controls) or 'none'}.")
    return "\n".join(lines + _preparation_lines())


def _defaults(action: str, skip: tuple[str, ...] = ()) -> str:
    from workflow_registry import ACTION_DEFINITIONS

    found = []
    for name, value in ACTION_DEFINITIONS[action].executor_defaults.items():
        if name in skip:
            continue
        found.append(f"{name} default {value}" if value not in ("", [], None) else name)
    return "; ".join(found) or "none"


def _workflow_names(actions) -> str:
    from workflow_registry import ACTION_DEFINITIONS

    return ", ".join(sorted(ACTION_DEFINITIONS[action].workflow for action in actions))


def _preparation_lines() -> list[str]:
    """jev-guard-tools 2026-11-19: SPONGE and SNAIL are preparation steps with no workflow YAML, so the registry above
    never listed them, and Jev read requests for them as DECLINE (dev bank r1: D017 1.00, D008 0.91, D022 0.89, D012
    0.83). Their lines use the words the run paths already give the user (`prior_request`, `normalization_request`)."""
    from workflow_registry import ACTION_DEFINITIONS

    from .normalization_request import CHAINABLE_ACTIONS, METHOD_OPTION_LINES
    from .prior_request import PRIOR_CONSUMERS

    sponge = ACTION_DEFINITIONS["build_priors"]
    normalize = ACTION_DEFINITIONS["normalize_expression"]
    methods = "/".join(METHOD_OPTION_LINES)
    return [
        "- SPONGE (a preparation step, not a network workflow): builds the two prior files a regulatory network "
        "starts from, for human genes only (hg38, hg19 or T2T-CHM13) -- a TF motif prior, by scanning JASPAR binding "
        "sites in gene promoters, and a TF PPI prior, from the STRING interactions between the selected TFs. It needs "
        "internet access to JASPAR, Ensembl, NCBI, UniProt and STRING while it runs. Its priors are inputs that "
        f"{_workflow_names(PRIOR_CONSUMERS)} read. Produces a motif prior file and a PPI prior file. "
        f"Required inputs: {', '.join(sponge.required_inputs)}. Controls: {_defaults('build_priors')}.",
        "- NORMALIZE-EXPRESSION (SNAIL, RLE, TMM, quantile or FPKM; a preparation step, not a network workflow): "
        "normalizes an expression matrix between samples -- "
        + "; ".join(METHOD_OPTION_LINES.values())
        + f". It writes a normalized expression matrix that {_workflow_names(CHAINABLE_ACTIONS)} can then read. "
        f"Required inputs: {', '.join(normalize.required_inputs)}. "
        f"Controls: normalization_method one of {methods} (default snail); "
        "log_transform none (default), log2p1 = log2(x+1) (a plain log(x+1)) or log1p = natural log(x+1) of the "
        "normalized values, after any method; log2p1 is added on its own when PCA, t-SNE, UMAP, PANDA or "
        "LIONESS-PANDA comes next (unless the request says no log), and offered as a choice otherwise; "
            "batch_file (sample, batch) runs ComBat-seq batch correction on the raw counts before the method (the "
            "groups file is kept as the condition), for requests to correct batch effects or that name ComBat-seq; "
        f"{_defaults('normalize_expression', skip=('normalization_method', 'log_transform'))}.",
        dimension_reduction_line(),
    ]


def dimension_reduction_line() -> str:
    """2026-11-30 (user): PCA, t-SNE or UMAP on any numeric table -- an analysis step, alone or after a step whose
    output is a table (SNAIL's matrix, LIONESS-PANDA's or SCORPION's networks, PORCUPINE's pathway scores)."""
    from workflow_registry import ACTION_DEFINITIONS

    step = ACTION_DEFINITIONS["reduce_dimensions"]
    return ("- DIMENSION-REDUCTION (PCA, t-SNE or UMAP; an analysis of any numeric table, not a network workflow): "
            "places the samples of a table (an expression matrix, sample-specific networks, pathway scores or any "
            "other numeric table) in two or a few dimensions, to see which samples are alike -- PCA (principal "
            "components, with the variance each explains), t-SNE or UMAP (neighbourhood embeddings). It can run alone "
            "or after a step whose output is such a table. Produces a coordinates table and a scatter plot, coloured by "
            "group when a groups file is given, plus one plot per metadata column asked for (color_by): discrete "
            "columns with a colour per category and a legend, continuous ones as z-scores with a colour bar. "
            f"Required inputs: {', '.join(step.required_inputs)}. Controls: "
            "reduction_method pca (default), tsne or umap; n_components default 2; observations auto (samples are the "
            "columns or the rows); perplexity (t-SNE); n_neighbors (UMAP); scale_data default False; seed default 0; "
            "groups_file; metadata_file with color_by (columns) and color_type (auto, discrete, continuous).")
