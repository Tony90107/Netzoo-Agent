"""Reply cards: the brief, choosable form of a reply, derived from its decision.

A card may only restate what the reply's own decision contains. These tests
pin the three promises that make that safe to show first: every workflow an
option names is one the reply text names, only a recommendation grounded in
the request is marked recommended, and the reply text itself is unchanged.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from workflow_registry import OUTPUT_CAPABILITIES  # noqa: E402

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.cli.follow_up import build_next_turn_prompt  # noqa: E402
from netzoo_agent_core.contracts import AIMessage, HumanMessage, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.contracts.state import NextTurnPrompt  # noqa: E402
from netzoo_agent_core.graph import response as response_module  # noqa: E402
from netzoo_agent_core.reply_cards import build_reply_card  # noqa: E402
from netzoo_agent_core.reply_cards.method_notes import gives, highlight  # noqa: E402

ROOT = Path(__file__).parents[1]
POLICY = ProjectPolicyLoader(ROOT).load()


def evidence(dimension, value, span=None):
    return {"dimension": dimension, "value": value, "source": "explicit" if span else "inferred",
            "text_span": span, "rationale": "Scripted."}


def reading(artifact, inputs=(), regulators=(), granularity="aggregate", quote=None, entities=None):
    return {
        "outcome": {"operation": "infer", "input_artifacts": list(inputs), "artifact_type": artifact,
                    "entity_types": entities or [*regulators, "gene"], "regulator_types": list(regulators),
                    "target_types": ["gene"] if regulators else [], "granularity": granularity},
        "confidence": 0.8, "evidence": [evidence("artifact_type", artifact, quote)] if quote else [],
    }


def decision(hypotheses=(), **fields):
    base = {"action": "no_tool", "in_scope": True, "should_execute": False, "confidence": 0.9,
            "reason": "Scripted.", "outcome_hypotheses": list(hypotheses)}
    base.update(fields)
    return TaskDecision.model_validate(base)


def respond_and_card(task: str, made: TaskDecision):
    plan = WorkflowPlan(workflow="NO-TOOL", objective=task, decision=made.model_dump(), status="respond_only")
    state = {"decision": made.model_dump(), "plan": plan.model_dump(), "messages": [HumanMessage(content=task)],
             "tool_results": [], "evaluation": None}
    out = response_module.respond(SimpleNamespace(project_policy=POLICY), state)
    result = {**state, "messages": [HumanMessage(content=task), out["messages"][-1]],
              "reply_kind": out["reply_kind"]}
    card = build_reply_card(result, build_next_turn_prompt(result), POLICY, task=task)
    return out["messages"][-1].content, out["reply_kind"], card


def named(card) -> list[str]:
    return [POLICY.workflows[option.action].workflow
            for option in card.choices.options if option.action]


# -- registry-backed wording --------------------------------------------------

def test_every_run_workflow_has_a_short_highlight():
    for action in OUTPUT_CAPABILITIES:
        text = highlight(action)
        assert text, action
        assert len(text) <= 100, (action, len(text))


def test_every_run_workflow_says_what_it_gives_in_the_users_terms():
    for action in OUTPUT_CAPABILITIES:
        text = gives(action)
        assert text, action
        assert len(text) <= 100, (action, len(text))
        # The mechanism belongs to the method line and the full reply.
        assert not any(word in text for word in ("message passing", "leave-one-out", "Bayesian")), action


# -- method ties --------------------------------------------------------------

TIE = ["run_panda", "run_otter", "run_giraffe"]


# -- clarification ------------------------------------------------------------


HEART_FAILURE = ("We have microarray expression profiles from 40 heart failure patients with highly heterogeneous "
                 "clinical presentations. A single population-level network would average away individual "
                 "differences, but each patient contributed only one tissue biopsy, so a per-patient correlation "
                 "cannot be computed. How can we reconstruct a separate regulatory network for each patient from "
                 "this cohort?")
LUNG = ("We just finished RNA-seq on a batch of lung cancer tissues, and we also have standard transcription factor "
        "motif binding data and known protein-protein interaction data. We want to estimate how strongly each "
        "transcription factor regulates its target genes across these tissues, while also accounting for TFs that "
        "cooperate in complexes. What method should we use to build this network?")








def _lung_tie():
    return decision([reading("regulatory_network", [], ["tf"], granularity="unknown")],
                    capability_match_status="ambiguous",
                    hypothesis_actions=["run_panda", "run_lioness_panda", "run_otter", "run_giraffe"])


# -- readings, gaps -----------------------------------------------------------

READINGS_TASK = (
    "We have expression data from drug-resistant and sensitive cell lines. One hypothesis is "
    "that transcription factors rewire their target genes; the other is that microRNAs "
    "silence the genes. For each hypothesis, what workflow should we build?"
)


# -- whole cards through respond() ---------------------------------------------





def test_no_card_without_a_real_policy_or_while_a_wizard_is_asking():
    made = decision(capability_match_status="ambiguous", hypothesis_actions=TIE)
    plan = WorkflowPlan(workflow="NO-TOOL", objective="x", decision=made.model_dump(), status="respond_only")
    result = {"plan": plan.model_dump(), "messages": [AIMessage(content="x")], "tool_results": [],
              "reply_kind": "outcome_clarification"}
    prompt = NextTurnPrompt(kind="completed", question="Next?")
    assert build_reply_card(result, prompt, Mock(), task="x") is None
    pending = plan.model_copy(update={"status": "needs_input"})
    assert build_reply_card({**result, "plan": pending.model_dump()}, prompt, POLICY, task="x") is None


def test_a_dry_run_card_offers_execution_behind_the_existing_confirmation():
    made = decision(action="run_panda", should_execute=True, matched_actions=["run_panda"])
    plan = WorkflowPlan(workflow="PANDA", objective="run", decision=made.model_dump(), status="ready")
    result = {"plan": plan.model_dump(), "messages": [AIMessage(content="ready")], "reply_kind": "execution",
              "tool_results": [{"action": "run_panda", "status": "dry_run", "summary": "preview"}],
              "evaluation": {"status": "completed"}}
    prompt = NextTurnPrompt(kind="dry_run", question="Your PANDA plan is ready.")
    card = build_reply_card(result, prompt, POLICY, task="run PANDA")
    assert card.kind == "plan_ready"
    assert card.headline == "Your PANDA plan passed validation. Nothing has run yet."
    assert [step.answer for step in card.next_steps] == ["/execute", "new"]


def test_a_completed_run_offers_its_outputs():
    made = decision(action="run_panda", should_execute=True, matched_actions=["run_panda"])
    plan = WorkflowPlan(workflow="PANDA", objective="run", decision=made.model_dump(), status="ready")
    result = {"plan": plan.model_dump(), "messages": [AIMessage(content="done")], "reply_kind": "execution",
              "tool_results": [{"action": "run_panda", "status": "success", "summary": "ok",
                                "artifacts": ["/work/outputs/sessions/abc/panda.tsv"]}],
              "evaluation": {"status": "completed"}}
    prompt = NextTurnPrompt(kind="completed", question="Done.")
    card = build_reply_card(result, prompt, POLICY, task="run PANDA")
    assert card.kind == "run_completed" and not card.ran_nothing
    outputs = card.next_steps[0]
    assert outputs.resolution == "open_outputs" and outputs.paths == ["outputs/sessions/abc/panda.tsv"]






# -- option lines from the user's side (2026-10-02 feedback on Test 1) -------------


def _asking(made):
    return made.model_copy(update={"clarification_question": "Which modeling assumption best matches your experiment?"})






# -- r5 display fixes (Log 330) -------------------------------------------------

def _prompt(name: str) -> str:
    import json
    return json.loads((ROOT / "tests" / "fixtures" / "logs" / "test10-2026-10-03" / "prompts.json").read_text())[name]




def _prior_gap(alternatives):
    prepared = reading("regulatory_network", regulators=["tf"])
    prepared["outcome"]["operation"] = "prepare"
    return decision([prepared], capability_match_status="unsupported", alternative_actions=alternatives)


def test_a_raw_count_matrix_offers_normalizing_first():
    # 2026-11-05: the plan's matrix looks like raw counts; "Normalize first" submits a request written from the plan.
    from netzoo_agent_core.contracts import InputEvidence
    from netzoo_agent_core.contracts.planning import RawCountSignal
    from decision_fixtures import normalization_decision

    made = decision(action="run_panda", should_execute=True, matched_actions=["run_panda"])
    evidence = [InputEvidence(field=field, status="provided", value=value, reason="stated")
                for field, value in (("expression_file", "/data/counts.tsv"), ("motif_file", "/data/motif.tsv"),
                                     ("ppi_file", "/data/ppi.tsv"), ("output_file", "/data/panda.tsv"))]
    signal = RawCountSignal(expression_file="/data/counts.tsv", samples=6, max_value=2400,
                            total_min=10_000, total_max=60_000)
    plan = WorkflowPlan(workflow="PANDA", objective="run", decision=made.model_dump(), status="ready",
                        evidence=evidence, raw_counts=signal)
    result = {"plan": plan.model_dump(), "messages": [AIMessage(content="ready")], "reply_kind": "execution",
              "tool_results": [{"action": "run_panda", "status": "dry_run", "summary": "preview"}],
              "evaluation": {"status": "completed"}}
    prompt = NextTurnPrompt(kind="dry_run", question="Your PANDA plan is ready.")
    card = build_reply_card(result, prompt, POLICY, task="run PANDA")
    assert [step.key for step in card.next_steps] == ["execute", "normalize-first", "new-task"]
    assert any("228,871" not in point and "(6.0-fold)" in point for point in card.points)
    step = card.next_steps[1]
    assert step.resolution == "new_request"
    assert step.answer == ("Normalize the expression matrix expression_file=/data/counts.tsv first, then run PANDA "
                           "with motif_file=/data/motif.tsv ppi_file=/data/ppi.tsv.")
    # The request reads as "normalize, then PANDA" on that matrix; PANDA's output is not the normalization's.
    read = normalization_decision(step.answer)
    assert (read.expression_file, read.then_action) == ("/data/counts.tsv", "run_panda")
    assert read.output_file != "/data/panda.tsv"
    assert build_reply_card({**result, "plan": plan.model_copy(update={"raw_counts": None}).model_dump()},
                            prompt, POLICY, task="run PANDA").next_steps[1].key == "new-task"
