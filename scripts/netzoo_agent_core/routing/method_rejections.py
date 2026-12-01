"""Registry-owned incompatibilities carried separately from recommendations."""
from __future__ import annotations

import re

from .request_scope import has_current_positive_mention


_GLASSO_MARKER = re.compile(
    r"\b(?:glasso|graphical\s+lasso|precision\s+matrix|inverse\s+covariance)\b"
    r"|逆共變異數|逆協方差|精度矩陣",
    re.IGNORECASE,
)
_BAYESIAN_OPTIMIZATION_MARKER = re.compile(
    r"\b(?:bayesian\s+optimization|bayesian\s+optimisation|hyperparameter)\b"
    r"|貝氏最佳化|貝葉斯最佳化|超參數",
    re.IGNORECASE,
)
_ACTIVE_LEARNING_GP_MARKER = re.compile(
    r"\b(?:active\s+learning|gaussian\s+process|parameter\s+bounds?|iteration\s+budget)\b"
    r"|主動學習|高斯程序|高斯過程|參數邊界|上下邊界|迭代預算",
    re.IGNORECASE,
)


def unsupported_algorithm_request(task: str) -> str | None:
    """Return a stable boundary key for known unsupported method combinations."""
    if (has_current_positive_mention(task, _GLASSO_MARKER)
            and has_current_positive_mention(task, _BAYESIAN_OPTIMIZATION_MARKER)):
        return "glasso_bayesian_optimization"
    if (
        has_current_positive_mention(task, _ACTIVE_LEARNING_GP_MARKER)
        and has_current_positive_mention(
            task,
            r"\b(?:motif|prior|regulatory|network)\b|先驗|調控|網路",
        )
    ):
        return "active_learning_gaussian_process"
    return None


