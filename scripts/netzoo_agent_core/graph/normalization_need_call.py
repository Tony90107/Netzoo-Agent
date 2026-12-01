"""Choose the normalization method from what the request says it needs corrected (2026-11-04).

Two places in routing call `normalization_route`:
- before workflow matching, for a request that asks to normalize: a named method is used as named; with none
  named, the need reader is asked which correction the request states, and that decides the method;
- after workflow matching found nothing, for a command about an expression matrix that may describe a
  normalization without the word ("make /data/counts.tsv comparable across sequencing depths"): the need reader
  decides whether it asks to normalize at all.
The reader is one strict model call that proposes needs with quotes; only quotes found in the request are kept
(`normalization_request.verified_needs`). One method fitting the needs is used; several are asked; none stated
leaves SNAIL as the default, said as the default. A failed or unconfigured call never invents a method.
"""

from __future__ import annotations

import time

from pydantic import BaseModel

from ..contracts import AgentState, HumanMessage, LLMUsage, SystemMessage
from ..contracts.normalization import NeedReading, NormalizationNeedProposal
from ..interpretation.provider_fallback import _is_fatal_exception
from ..interpretation.semantic_repair import semantic_payload
from ..llm import append_llm_usage
from ..normalization_request import (
    verified_needs,
)
from ..settings import ROUTER_CONTEXT_MAX_CHARS
from .reading_allowance import with_reading_allowance
from .context import _GraphContext, preflight_budget, record_event
from .structured_calls import _serialized_structured_input, _validation_issue_types

__all__ = [ "invoke_need_reader",]


NEED_READER_SYSTEM = """You read one request to a gene-regulatory-network toolkit.
Say whether it asks, now, to normalize (rescale, make comparable) the values of an expression or count matrix,
and which corrections it states. Report only what the request itself says; do not recommend a method.
For every need, copy the exact contiguous words of the request that state it into text_span.
- sequencing_depth: the samples differ in sequencing depth, read depth or library size.
- gene_length: the values must account for or be scaled by gene length.
- group_differences: the samples come from different tissues, conditions or groups whose real differences
  must be kept.
- same_distribution: every sample should end with the same distribution of values.
Leave needs empty when the request states none of these."""


def invoke_need_reader(
    context: _GraphContext, state: AgentState, user_task: str, usage: LLMUsage, budget_warnings: list[str],
) -> tuple[tuple[bool, list[NeedReading]] | None, LLMUsage, list[str]]:
    """(asks to normalize, verified needs), or None when the call is not configured, blocked or failed."""
    llm = getattr(context, "study_purpose_llm", None)
    if llm is None:
        return None, usage, budget_warnings
    messages = [SystemMessage(content=NEED_READER_SYSTEM), HumanMessage(content=user_task[-ROUTER_CONTEXT_MAX_CHARS:])]
    input_text = _serialized_structured_input(messages, NormalizationNeedProposal)
    call_state = dict(state, token_usage=usage.model_dump(), budget_warnings=budget_warnings)
    budget, budget_warnings = preflight_budget(
        (reading := with_reading_allowance(context, usage)), call_state, role="normalization_need",
        model=context.semantic_model_name, input_text=input_text,
        reserved_output_tokens=context.router_max_tokens, allow_reserve=False,
    )
    if budget.status == "blocked":
        return None, usage, budget_warnings
    started_ns = time.monotonic_ns()
    raw, payload, output_text, call_status, result = None, None, "", "failed", None
    try:
        adapter = llm.with_structured_output(
            NormalizationNeedProposal, method="function_calling", include_raw=True, strict=True,
        )
        payload, raw = semantic_payload(adapter.invoke(messages))
        if isinstance(payload, BaseModel):
            payload = payload.model_dump()
        proposal = NormalizationNeedProposal.model_validate(payload)
        output_text = proposal.model_dump_json()
        call_status = "success"
        needs = verified_needs(user_task, proposal.needs)
        record_event(context, state, "routing.normalization_needs_read", "classify", {
            "proposal": proposal.model_dump(), "kept": [need.model_dump() for need in needs],
        })
        result = (proposal.asks_to_normalize, needs)
    except BaseException as error:
        if _is_fatal_exception(error):
            raise
        record_event(context, state, "routing.normalization_needs_failed", "classify", {
            "error_type": type(error).__name__, "error_message": str(error)[:2000],
            "validation_issues": _validation_issue_types(error), "provider_payload": payload,
        })
    usage = append_llm_usage(
        usage, role="normalization_need", model=context.semantic_model_name,
        response=raw, input_text=input_text, output_text=output_text,
        budget_tokens=reading.task_token_budget,
        duration_ms=max(0, (time.monotonic_ns() - started_ns) // 1_000_000),
        status=call_status, price_catalog=context.price_catalog,
    )
    return result, usage, budget_warnings


