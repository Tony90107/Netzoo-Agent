"""Deterministic answers for basic registered-workflow concept questions."""

from __future__ import annotations

import re


from ..presentation import _ui_text
from ..routing.method_rejections import unsupported_algorithm_request


def render_cobra_expression_boundary(task: str) -> str | None:
    """Prevent a scientifically invalid COBRA-output-to-PANDA handoff."""
    normalized = task.casefold()
    if not (
        "cobra" in normalized
        and "panda" in normalized
        and re.search(r"(?:result|output|結果|輸出).{0,80}(?:expression|表現)", normalized)
    ):
        return None
    return _ui_text(
        "COBRA output cannot be used directly as PANDA expression input. "
        "COBRA produces a covariate-associated covariance decomposition plus an "
        "adjusted_coexpression.tsv/.npz "
        "artifact. Pass that labeled gene-by-gene matrix through coexpression_file; "
        "keep the original gene-by-sample expression matrix as PANDA's expression_file "
        "for gene/prior compatibility, together with motif and PPI inputs. The raw "
        "psi/Q/d/g decomposition is not itself a PANDA matrix input.\n\n"
        "No files were inspected and no analysis ran."
    )


def render_unsupported_algorithm_boundary(task: str) -> str | None:
    """Correct method premises that no registered workflow actually satisfies."""
    boundary = unsupported_algorithm_request(task)
    if boundary is None:
        return None
    if boundary == "glasso_bayesian_optimization":
        return _ui_text(
            "No registered netZooPy workflow implements the requested combination "
            "of Graphical Lasso precision-matrix inference and Bayesian Optimization. "
            "DRAGON is the nearest registered precision/partial-correlation workflow, "
            "but it uses covariance shrinkage for one or two omics layers; it is not "
            "Graphical Lasso and does not use Bayesian Optimization or motif/PPI priors. "
            "BONOBO is a conjugate Bayesian sample-specific covariance/co-expression "
            "model; its data-calibrated delta is not Bayesian Optimization, and it "
            "does not estimate an inverse-covariance precision matrix.\n\n"
            "No files were inspected and no analysis ran."
        )
    if boundary == "active_learning_gaussian_process":
        return _ui_text(
            "No registered netZooPy workflow implements active learning with "
            "Gaussian-process sampling over parameter bounds for a sparse, "
            "conditionally independent regulatory network. GIRAFFE and OTTER are the "
            "nearest registered expression/motif/PPI regulatory workflows, but their "
            "iterative optimization is not Gaussian-process Bayesian Optimization. "
            "BONOBO is expression-only sample-specific gene-gene co-expression; it "
            "does not accept motif/PPI priors or produce a TF-gene precision network.\n\n"
            "No files were inspected and no analysis ran."
        )
    return None


__all__ = [
    "render_cobra_expression_boundary",
    "render_unsupported_algorithm_boundary",
]
