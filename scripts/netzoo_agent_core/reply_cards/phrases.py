"""Short English phrases for typed outcomes, shared by every card builder."""

from __future__ import annotations

__all__ = [
    "clip",
    "join_names",
    "quote",
    "workflow_name",
]

_NOUNS = {
    "regulatory_network": "regulatory network",
    "signed_regulatory_effect_network": "signed regulatory-effect network",
    "regulatory_network_and_tf_activity": "regulatory network with TF activities",
    "tf_activity_matrix": "TF activity matrix",
    "coexpression_network": "co-expression network",
    "pvalue_matrix": "p-value matrix",
    "community_assignment": "set of network communities (modules)",
    "sample_cluster_assignment": "set of sample subtypes",
    "sample_distance_matrix": "sample distance matrix",
    "pathway_mutation_matrix": "pathway mutation score matrix",
    "gene_mutation_scores": "gene mutation score matrix",
    "pathway_heterogeneity_table": "table of pathways ranked by regulatory heterogeneity across samples",
    "multi_omic_network": "multi-omic network",
    "mutation_matrix": "mutation matrix",
    "expression_matrix": "expression matrix",
    "measurement_dataset": "measurement dataset",
    "validation_report": "input validation report",
}
_SCALES = {"aggregate": "cohort-level", "sample_specific": "per-sample"}
_REGULATORS = {
    ("tf",): "TF-gene",
    ("mirna",): "miRNA-gene",
    ("mirna", "tf"): "TF/miRNA-gene",
}


def clip(text: str, limit: int) -> str:
    """Shorten at a word boundary, never mid-word, with an ellipsis."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:.")
    return cut + "…"


def quote(text: str, limit: int = 60) -> str:
    return "“" + clip(text, limit) + "”"


def workflow_name(policy, action: str) -> str:
    spec = policy.workflows.get(action)
    return spec.workflow if spec is not None else action.removeprefix("run_").upper()


def join_names(names: list[str], word: str = "or") -> str:
    names = list(dict.fromkeys(names))
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + f" {word} " + names[-1]


