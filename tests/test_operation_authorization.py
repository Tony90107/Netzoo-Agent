"""Tool suitability and operation authority are separate (diagnostics F1/F2/F7).

Which registered tool fits a request is the registry's question. Whether the
user asked for an operation now, and which ones they forbade, is read from the
request's own words. Deterministic promotions read only authority-bearing text,
and a forbidding clause vetoes execution from any source, all the way to the
plan evaluator and the executor.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path[:0] = [str(Path(__file__).parents[1] / "scripts"), str(Path(__file__).parent)]

from netzoo_agent_core import settings  # noqa: E402
from netzoo_agent_core.contracts import (  # noqa: E402
    AIMessage, TaskDecision,
)
from netzoo_agent_core.evaluation import evaluate_workflow_plan  # noqa: E402
from netzoo_agent_core.framework_compat import StateGraph  # noqa: E402
from netzoo_agent_core.graph.context import _GraphContext  # noqa: E402
from netzoo_agent_core.graph.topology import compile_graph  # noqa: E402
from netzoo_agent_core.memory import EpisodeStore, UserProfileStore  # noqa: E402
from netzoo_agent_core.planning import build_workflow_plan  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.pricing import PriceCatalog  # noqa: E402
from netzoo_agent_core.routing.authorization import (  # noqa: E402
    enforce_operation_authorization, forbidding_reason, read_operation_authorization,
)
from netzoo_agent_core.routing.capability import has_explicit_execution_request  # noqa: E402
from netzoo_agent_core.routing.request_scope import operation_scope  # noqa: E402
from netzoo_agent_core.runtime import configure_runtime  # noqa: E402


POSITIVE_SEARCH = "請使用 WEB-SEARCH 搜尋官方 NCBI Gene 資料：TP53。不要執行 PANDA。"
EXPLAIN_ONLY = (
    "Only explain input preflight; do not inspect anything. expression_file=demo.tsv",
    "不要執行分析，expression_file=demo.tsv，只要解釋 PANDA。",
)
INSPECT_NOT_ANALYZE = (
    "Check my input files expression_file=e.tsv motif_file=m.tsv ppi_file=p.tsv for PANDA, "
    "but do not run the analysis.",
    "幫我檢查輸入檔案 expression_file=e.tsv motif_file=m.tsv ppi_file=p.tsv，但不要執行分析。",
)


def _kinds(task: str) -> list[tuple[str, tuple[str, ...]]]:
    return [(ban.kind, ban.tools) for ban in operation_scope(task).bans]


# --- reading the request's own words ---------------------------------------


def test_cjk_boundary_fix_does_not_read_nouns_as_commands():
    assert not has_explicit_execution_request("測試資料在哪裡？")


# --- F1: a forbidden search is never selected, at any stage ----------------


# --- F2: explain only / do not inspect / inspect but do not analyze --------

def _no_tool() -> TaskDecision:
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False,
                        confidence=1, reason="Explanation only")


def test_explain_only_refuses_operations_it_does_not_also_ask_for():
    task = "Just explain what PANDA would produce from expression_file=e.tsv."
    decision = TaskDecision(action="run_panda", in_scope=True, should_execute=True,
                            confidence=1, reason="model misread", matched_actions=["run_panda"])

    gated = enforce_operation_authorization(decision, task)

    assert gated.action == "no_tool"
    assert gated.should_execute is False
    assert gated.matched_actions == ["run_panda"]
    assert gated.operation_authorization.explain_only == "Just explain"


# --- the plan evaluator re-reads the request independently -----------------


def test_plan_evaluator_passes_an_operation_the_request_does_not_forbid():
    policy = ProjectPolicyLoader(settings.PROJECT_ROOT).load()
    decision = TaskDecision(action="web_search", in_scope=True, should_execute=True,
                            confidence=1, reason="search", web_query=POSITIVE_SEARCH)
    plan = build_workflow_plan(decision, POSITIVE_SEARCH, project_policy=policy)

    review = evaluate_workflow_plan(plan, POSITIVE_SEARCH, policy)

    item = next(item for item in review.rubric if item.criterion == "operation_authorization")
    assert item.result == "pass"
    assert review.status == "approved"


# --- end to end: the dispatcher is never reached for a forbidden search -----

@pytest.fixture
def graph_app(tmp_path, request):
    if StateGraph is None:
        pytest.skip("Run in the project Docker environment.")
    changes = {
        "PROJECT_ROOT": tmp_path, "SESSION_ROOT": tmp_path / "sessions",
        "TRACE_ROOT": tmp_path / "traces", "TOOL_LOG_ROOT": tmp_path / "tool_logs",
        "EXECUTE_TOOLS": False, "TRACE_ENABLED": False, "TRANSIENT_TRACE": False,
    }
    previous = {key: getattr(settings, key) for key in changes}
    request.addfinalizer(lambda: configure_runtime(**previous))
    policy = ProjectPolicyLoader(settings.PROJECT_ROOT).load()
    configure_runtime(**changes)
    recorder = Mock(append=Mock(), instrument_node=lambda _name, node: node)
    context = _GraphContext(
        profile_id="default",
        profile_store=UserProfileStore(tmp_path / "profiles"),
        episode_store=EpisodeStore(tmp_path / "episodes"),
        project_policy=policy, recorder=recorder,
        price_catalog=PriceCatalog.from_environment(),
        semantic_interpreter=None, semantic_reviewer=None,
        intent_router=None, input_content_mapper=None,
        response_llm=Mock(invoke=Mock(return_value=AIMessage(content="Reply."))),
        semantic_model_name="fake", router_model_name="fake", response_model_name="fake",
        semantic_prompt="Interpret.", intent_prompt="Classify.", response_prompt="Explain.",
        router_max_tokens=1200, response_max_tokens=800, task_token_budget=30_000,
    )
    return SimpleNamespace(app=compile_graph(context), recorder=recorder)


# --- a run ban beside a preview request means "not now" ---------------------

# Both are recorded requests (docs/research-log manual gene-validation and
# preview trials). The CLI's /execute re-routes this same text with execution
# on, so refusing the preview here would also refuse the later /execute.
PREVIEW_NOT_NOW = (
    "請為這組檔案準備 PANDA aggregate TF-to-gene regulatory network 的 dry-run plan。\n"
    "建立 plan 前先自動執行 input preflight。\n"
    "不要執行實際 PANDA 分析，也不要要求我輸入 `/execute`。\n"
    "expression_file=e.tsv\nmotif_file=m.tsv\nppi_file=p.tsv",
    "請建立 PANDA workflow preview。\nexpression_file=e.tsv\nmotif_file=m.tsv\nppi_file=p.tsv\n"
    "先建立 workflow preview，不要直接執行 PANDA，\n並明確告訴我是否可以輸入 /execute。",
)


@pytest.mark.parametrize("task", PREVIEW_NOT_NOW)
def test_a_run_ban_beside_a_preview_request_keeps_the_preview(task):
    authorization = read_operation_authorization(task)

    assert authorization.preview_requested
    assert forbidding_reason(authorization, "run_panda") is None


@pytest.mark.parametrize("task", [
    "My data has many zeros. Which workflow should I use? Do not run it.",
    "Please provide guidance only; do not execute the analysis.",
])
def test_a_run_ban_without_a_preview_refuses_the_run(task):
    assert forbidding_reason(read_operation_authorization(task), "run_panda") is not None


def test_guidance_only_is_an_explain_only_request():
    task = "Which netZooPy workflow is the closest match? Guidance only, please."
    authorization = read_operation_authorization(task)

    assert authorization.explain_only == "Guidance only"
    assert forbidding_reason(authorization, "run_dragon") is not None


@pytest.mark.parametrize("task", [
    "We just want one regulatory network for the epileptic rats and one for the controls, "
    "without testing anything.",
    "We simply want a co-expression network for each biopsy to browse, without any comparison or test.",
])
def test_a_statistical_test_is_not_a_forbidden_operation(task):
    assert read_operation_authorization(task).forbidden == []


def test_a_preview_never_lifts_a_search_or_inspection_ban():
    """Searches and input checks act within the turn; preview mode does not hold them."""
    task = "Prepare the PANDA dry-run preview. Do not search the web and do not inspect anything."
    authorization = read_operation_authorization(task)

    assert forbidding_reason(authorization, "run_panda") is None
    assert forbidding_reason(authorization, "web_search") is not None
    assert forbidding_reason(authorization, "inspect_inputs") is not None


# --- the CLI: "preview, not yet" keeps the preview path --------------------



