"""Log 139: experimental-condition claims recommend among method ties, advisory only."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import OutcomeHypothesis, RequestedOutcome  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.pricing import PriceCatalog  # noqa: E402
from netzoo_agent_core.trace_store import LocalTraceStore  # noqa: E402
from netzoo_agent_core.tracing import TraceRecorder  # noqa: E402
from workflow_registry import OUTPUT_CAPABILITIES, SELECTION_AXES  # noqa: E402

TASK = (
    "I only have expression data from a handful of patients "
    "(data/blind-neutral/case-3/expression.tsv) and no prior files. I want to see how "
    "each patient's own gene co-expression structure differs, and ideally know which "
    "connections are trustworthy in that particular patient."
)
TIE = ["run_lioness_coexpression", "run_bonobo"]
AUTHORITY_FIELDS = ("action", "should_execute", "capability_match_status", "matched_actions")


def _outcome() -> RequestedOutcome:
    return RequestedOutcome(
        operation="infer", input_artifacts=["expression_matrix"],
        artifact_type="coexpression_network", entity_types=["gene", "sample"],
        granularity="sample_specific",
    )


def _decision(**update) -> TaskDecision:
    outcome = _outcome()
    fields = dict(
        action="no_tool", in_scope=True, should_execute=False,
        intent_type="answer_question", confidence=1.0, reason="guidance",
        requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9)],
        hypothesis_actions=list(TIE), capability_match_status="ambiguous",
        clarification_question="Which modeling assumption best matches your experiment?",
    )
    fields.update(update)
    return TaskDecision(**fields)


def _context(tmp_path, parsed):
    store = LocalTraceStore(tmp_path / "traces")
    recorder = TraceRecorder(store)
    run_id = recorder.start_run(session_id="log139", profile_id="default")
    adapter = SimpleNamespace(invoke=lambda _messages: {"parsed": parsed, "raw": object()})
    llm = SimpleNamespace(with_structured_output=lambda schema, **_: adapter)
    context = SimpleNamespace(
        selection_condition_llm=llm, semantic_claims=False,
        semantic_model_name="fixture", router_max_tokens=200, task_token_budget=10_000,
        recorder=recorder, price_catalog=PriceCatalog(),
    )
    return context, {"run_id": str(run_id)}, store, run_id


# R-b: every algorithm-dimension tie in the Log 137 grid can be asked about.


def test_prefer_when_conditions_are_registered_axes():
    for capability in OUTPUT_CAPABILITIES.values():
        for condition in capability.prefer_when:
            axis, _, value = condition.partition(":")
            assert value in SELECTION_AXES[axis]["values"], condition


def test_prefer_when_never_reaches_a_model_context_dump():
    """Every capability dump that can reach a model context excludes the field."""
    import re

    offenders = []
    for path in (ROOT / "scripts" / "netzoo_agent_core").rglob("*.py"):
        for match in re.finditer(r"output_capability\.model_dump\(([^)]*)\)", path.read_text()):
            if "prefer_when" not in match.group(1):
                offenders.append(f"{path.name}: {match.group(0)}")
    assert offenders == []
    assert ProjectPolicyLoader(ROOT).load().workflows["run_bonobo"].output_capability.prefer_when


# R-c: deterministic claim handling.


def _philosophy_preference(**overrides):
    preference = {
        "action": "run_bonobo", "selection_tags": ["bayesian"],
        "text_spans": ["probabilistic uncertainty"],
        "rationale": "Bayesian shrinkage matches the requested probabilistic uncertainty.",
        "assumptions": [],
    }
    return {"claims": [], "preference": {**preference, **overrides}}


def _regulatory_decision(granularity="aggregate"):
    outcome = RequestedOutcome(operation="explain", artifact_type="regulatory_network",
                               granularity=granularity)
    candidates = ["run_panda", "run_otter"] if granularity == "aggregate" else ["run_lioness_panda", "run_lioness_puma"]
    return _decision(requested_outcome=outcome, hypothesis_actions=candidates,
                     outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=.9)])


