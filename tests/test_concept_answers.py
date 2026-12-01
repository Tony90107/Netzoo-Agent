from __future__ import annotations

import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.contracts import (  # noqa: E402
    RequestedOutcome,
    TaskDecision,
)
from netzoo_agent_core.interpretation.concept_answers import render_cobra_expression_boundary, render_unsupported_algorithm_boundary  # noqa: E402


def _decision() -> TaskDecision:
    return TaskDecision(
        action="no_tool",
        in_scope=True,
        should_execute=False,
        intent_type="answer_question",
        confidence=1.0,
        reason="concept question",
    )


def _measurement_outcome() -> RequestedOutcome:
    return RequestedOutcome(
        operation="acquire",
        artifact_type="measurement_dataset",
        entity_types=["mirna"],
        display_entities=["miRNA"],
        regulator_types=[],
        target_types=[],
        granularity="sample_specific",
        unresolved_dimensions=[],
    )


def test_cobra_output_cannot_be_routed_as_panda_expression():
    answer = render_cobra_expression_boundary(
        "請將 COBRA 的結果直接當成 expression input 跑 PANDA。"
    )

    assert answer is not None
    assert "cannot be used directly as PANDA expression input" in answer
    assert "covariance decomposition" in answer


def test_glasso_bayesian_request_reports_no_exact_workflow_and_nearest_boundary():
    answer = render_unsupported_algorithm_boundary(
        "Use Graphical Lasso to estimate the inverse covariance precision matrix "
        "and Bayesian optimization to tune the regularization strength."
    )

    assert answer is not None
    assert answer.startswith("No registered netZooPy workflow implements")
    assert "DRAGON" in answer
    assert "BONOBO" in answer
    assert "not Graphical Lasso" in answer
    assert "not Bayesian Optimization" in answer
    assert "likely looking for" not in answer
    assert "No files were inspected and no analysis ran." in answer


def test_active_learning_gaussian_process_request_reports_no_exact_workflow():
    answer = render_unsupported_algorithm_boundary(
        "Use motif priors and active learning with a Gaussian process over parameter "
        "bounds and an iteration budget to produce a sparse regulatory network."
    )

    assert answer is not None
    assert answer.startswith("No registered netZooPy workflow implements")
    assert "Gaussian-process" in answer
    assert "GIRAFFE" in answer
    assert "OTTER" in answer
    assert "BONOBO" in answer
    assert "does not accept motif/PPI priors" in answer
    assert "likely looking for" not in answer


def test_full_chinese_glasso_prompt_rejects_the_false_bonobo_premise():
    answer = render_unsupported_algorithm_boundary(
        "我手邊有基因表現量矩陣與先驗資料。我不想使用傳統 PANDA 的啟發式訊息傳遞，"
        "而是希望使用 Graphical Lasso (GLASSO) 來估算基因之間的逆共變異數矩陣 "
        "(Precision Matrix)。但 Glasso 的正則化懲罰參數非常難調，我需要演算法透過"
        "貝氏最佳化 (Bayesian Optimization) 自動幫我搜尋最佳正則化強度與先驗權重。"
        "netZooPy 中哪一個模組實作這種架構？"
    )

    assert answer is not None
    assert answer.startswith("No registered netZooPy workflow implements")
    assert "DRAGON" in answer
    assert "BONOBO" in answer
    assert "not Graphical Lasso" in answer
    assert "not Bayesian Optimization" in answer
    assert "likely looking for" not in answer


def test_full_chinese_active_learning_prompt_rejects_the_false_bonobo_premise():
    answer = render_unsupported_algorithm_boundary(
        "我想要建構一個基因調控網路，輸入包括基因表現量檔案和 Motif 先驗矩陣。"
        "我希望使用一個具備主動學習機制的工作流，它能在設定的迭代預算內，自動在"
        "定義好的上下邊界之中利用高斯程序代理模型進行超參數採樣，最後回傳一個稀疏"
        "且條件獨立的調控網路檔案。請問 netZooPy 中哪一個工作流符合這樣的呼叫邏輯？"
    )

    assert answer is not None
    assert answer.startswith("No registered netZooPy workflow implements")
    assert "GIRAFFE" in answer
    assert "OTTER" in answer
    assert "BONOBO" in answer
    assert "does not accept motif/PPI priors" in answer
    assert "likely looking for" not in answer


