"""Log 200: divergent readings get a study-fact recommendation, advisory only.

Case 4 ("each patient's regulatory wiring is different ... each person's per-TF
regulatory strength over its targets") was read both as one TF-gene network per
sample (LIONESS-PANDA) and as TF activity per sample (GIRAFFE). Their inputs are
the same, so no folder content separates them (Log 187). What does is the
per-sample quantity the user needs: wiring to targets, or regulator activity.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import OutcomeHypothesis, RequestedOutcome  # noqa: E402
from netzoo_agent_core.pricing import PriceCatalog  # noqa: E402
from netzoo_agent_core.trace_store import LocalTraceStore  # noqa: E402
from netzoo_agent_core.tracing import TraceRecorder  # noqa: E402

CASE_4 = (
    "data/blind-neutral/case-4/ has expression, motif and PPI files. I believe each patient's "
    "regulatory wiring is different, and later I want to relate each person's per-TF regulatory "
    "strength over its targets to survival time."
)
READING_QUESTION = (
    "Which result do you mean: inferred regulator-to-target associations, one result per sample "
    "(LIONESS-PANDA); or inferred transcription-factor-by-sample activity values (GIRAFFE)?"
)
AUTHORITY = ("action", "should_execute", "capability_match_status", "matched_actions")


def _divergent(actions=("run_lioness_panda", "run_giraffe")) -> TaskDecision:
    network = RequestedOutcome(operation="infer", artifact_type="regulatory_network",
                               granularity="sample_specific", regulator_types=["tf"],
                               target_types=["gene"], input_artifacts=["expression_matrix"])
    activity = RequestedOutcome(operation="infer", artifact_type="tf_activity_matrix",
                                granularity="aggregate", input_artifacts=["expression_matrix"])
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=0.9, reason="guidance", requested_outcome=network,
        outcome_hypotheses=[OutcomeHypothesis(outcome=network, confidence=0.9),
                            OutcomeHypothesis(outcome=activity, confidence=0.8)],
        hypothesis_actions=list(actions), capability_match_status="ambiguous",
        clarification_question=READING_QUESTION,
    )


def _context(tmp_path, parsed):
    recorder = TraceRecorder(LocalTraceStore(tmp_path / "traces"))
    run_id = recorder.start_run(session_id="log200", profile_id="default")
    calls = []

    def bind(schema, **_):
        calls.append(schema.__name__)
        return SimpleNamespace(invoke=lambda _messages: {"parsed": parsed, "raw": object()})

    context = SimpleNamespace(
        selection_condition_llm=SimpleNamespace(with_structured_output=bind), semantic_claims=False,
        semantic_model_name="fixture", router_max_tokens=200, task_token_budget=10_000,
        recorder=recorder, price_catalog=PriceCatalog(),
    )
    return context, {"run_id": str(run_id)}, calls


