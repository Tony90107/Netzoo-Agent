from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.progress_summaries import render_progress_summary  # noqa: E402
from netzoo_agent_core.cli.follow_up import (  # noqa: E402
    build_follow_up_context,
    build_next_turn_prompt,
)
from netzoo_agent_core.contracts import (  # noqa: E402
    TaskDecision,
    WorkflowPlan,
)


def test_no_tool_summary_explains_source_and_safety():
    summary = render_progress_summary(
        "concept", {"source": "registered workflow specification"}
    )

    assert summary is not None
    assert "do not need to inspect files or run tools" in summary
    assert "registered workflow specification" in summary


def test_next_step_summary_explains_stable_guidance_without_tools():
    summary = render_progress_summary(
        "next_step",
        {"action": "no_tool", "in_scope": "true", "should_execute": "false"},
    )

    assert summary is not None
    assert "registered workflow information" in summary
    assert "without running an analysis" in summary


def test_next_step_summary_explains_analysis_preparation():
    summary = render_progress_summary(
        "next_step",
        {"action": "run_panda", "in_scope": "true", "should_execute": "true"},
    )

    assert summary is not None
    assert "prepare the matching registered workflow" in summary










def test_direct_retrieval_action_does_not_enter_workflow_follow_up_contract():
    decision = TaskDecision(
        action="web_search",
        in_scope=True,
        should_execute=True,
        intent_type="answer_question",
        confidence=1.0,
        reason="direct retrieval",
        matched_actions=["web_search"],
    )
    plan = WorkflowPlan(
        workflow="WEB-SEARCH",
        objective="retrieve official gene records",
        decision=decision.model_dump(),
        status="ready",
    )

    prompt = build_next_turn_prompt(
        {
            "plan": plan.model_dump(),
            "tool_results": [
                {
                    "action": "web_search",
                    "status": "failed",
                    "summary": "The tool or its validation failed.",
                    "errors": ["ImportError: MCP adapter is unavailable"],
                }
            ],
            "evaluation": {"status": "failed"},
        }
    )
    context = build_follow_up_context(
        {"plan": plan.model_dump()},
        prompt,
        "Search NCBI Gene for TP53.",
    )

    assert context.candidate_actions == []
    assert context.candidate_workflows == []












def test_ranked_advisory_outcome_does_not_force_a_clarification_prompt():
    decision = TaskDecision(
        action="no_tool",
        in_scope=True,
        should_execute=False,
        intent_type="answer_question",
        confidence=0.9,
        reason="One advisory workflow remains after Router ranking.",
        capability_match_status="ambiguous",
        hypothesis_actions=["run_lioness_puma"],
        clarification_question=None,
    )
    plan = WorkflowPlan(
        workflow="NO-TOOL",
        objective="answer guidance",
        decision=decision.model_dump(),
        status="respond_only",
    )

    prompt = build_next_turn_prompt({"plan": plan.model_dump()})

    assert prompt.kind == "completed"


def test_ambiguous_hypotheses_progress_preserves_candidate_context():
    text = render_progress_summary(
        "next_step",
        {
            "action": "no_tool",
            "in_scope": "true",
            "should_execute": "false",
            "capability_match_status": "ambiguous",
            "hypothesis_count": "3",
        },
    )

    assert "compatible workflow" in text
    assert "clarification" in text
    assert "requested result is ambiguous" not in text
