"""Typed contracts for contextual CLI reply resolution."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from workflow_registry import Granularity, RUN_ACTIONS, RecommendedAction

from ..settings import INPUT_ROLE_FIELDS, OUTPUT_ROLE_FIELDS, PARAMETER_FIELDS, ROUTER_CONTEXT_MAX_CHARS
from .decisions import TaskDecision

ReplyIntent = Literal[
    "follow_up",
    "adds_condition",
    "new_goal",
    "accept_workflow",
    "needs_detail",
    "navigation",
]


class WorkflowConversationFact(BaseModel):
    """Bounded registry facts that may anchor a contextual follow-up."""

    action: RecommendedAction
    workflow: str = Field(min_length=1, max_length=80)
    required_inputs: list[str] = Field(default_factory=list, max_length=20)
    granularities: list[Granularity] = Field(default_factory=list, max_length=4)


class FollowUpContext(BaseModel):
    """Trusted prior-turn facts supplied to the conversational reply resolver."""

    prior_user_goal: str = Field(min_length=1, max_length=4_000)
    prompt_kind: str = Field(min_length=1, max_length=40)
    prompt_question: str = Field(min_length=1, max_length=600)
    allow_workflow_continuation: bool = True
    candidate_actions: list[RecommendedAction] = Field(default_factory=list)
    candidate_workflows: list[WorkflowConversationFact] = Field(default_factory=list)
    continuation_action: RecommendedAction | None = None
    expected_field: str | None = Field(default=None, max_length=80)
    required_fields: list[str] = Field(default_factory=list, max_length=20)
    alternative_action: RecommendedAction | None = None


class ReplyIntentDecision(BaseModel):
    """Small LLM-facing classification with no workflow authority."""

    kind: ReplyIntent
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1, max_length=240)
    selected_action: RecommendedAction | None = None
    selected_granularity: Granularity | None = None


class ContextualReplyResolution(BaseModel):
    """Validated conversational outcome consumed by the interactive CLI."""

    kind: ReplyIntent
    resolved_task: str | None = Field(default=None, max_length=8_000)
    reason: str = Field(min_length=1, max_length=240)
    selected_action: RecommendedAction | None = None
    selected_granularity: Granularity | None = None


CHAIN_FIELDS = frozenset({"then_action", "later_actions", "chain_settings", "chain_step"})
"""The steps a request carries after the continued one and their settings (2026-11-28): code-owned, never read from
the user's text, so they are not request parameters."""


class WorkflowContinuation(BaseModel):
    """CLI-selected workflow for one planning turn, never execution permission.

    Passed outside message text and bound to the current task so neither quoted
    markers nor a previous turn can supply a continuation for a new request.
    """

    model_config = ConfigDict(extra="forbid")

    action: RecommendedAction
    task: str = Field(min_length=1, max_length=ROUTER_CONTEXT_MAX_CHARS)
    parameters: dict[str, object] = Field(default_factory=dict, max_length=40)
    carried: dict[str, str] = Field(default_factory=dict, max_length=40)
    """Input files the earlier request named for this workflow by their words, not role=path (live 2026-11-06): found,
    so the plan still asks the user to confirm them. Data, not "CARRIED_DISCOVERED_FIELD=" text (stage 2, 2026-11-30)."""
    recheck: bool = False
    """M2: the user changed the request this run was planned or held for (a24b K02: "the phospho data come from a
    different set of 25 mice"; K09: "Never mind the GPU - CPU is fine"). The run is checked again against the whole
    request, as a new run request is, instead of continuing as selected."""

    @field_validator("action")
    @classmethod
    def local_workflow_only(cls, action: str) -> str:
        if action not in RUN_ACTIONS:
            raise ValueError("Only registered local workflows can be continued.")
        return action

    @model_validator(mode="after")
    def validated_prior_parameters(self):
        allowed = INPUT_ROLE_FIELDS | OUTPUT_ROLE_FIELDS | PARAMETER_FIELDS | CHAIN_FIELDS
        if set(self.parameters) - allowed:
            raise ValueError("Continuation contains unsupported request fields.")
        TaskDecision.model_validate({
            "action": self.action, "in_scope": True, "should_execute": True,
            "confidence": 1.0, "reason": "Validated continuation snapshot.",
            **self.parameters,
        })
        return self


class ChainNext(BaseModel):
    """The preparation step a request's chain offers next (SPONGE, SNAIL, dimension reduction), which the user
    accepted ("continue"), and the steps after it -- typed state beside the turn's words, bound to them like a
    WorkflowContinuation (architecture repair stage 2, 2026-11-30). Before, "CHAIN_NEXT. NEXT_ACTION=x. ... then run
    Y on it. CHAIN_STEP=2;" text that the lean call read back by regex (R18)."""

    model_config = ConfigDict(extra="forbid")

    action: str
    later: list[str] = Field(default_factory=list, max_length=8)
    step: int | None = Field(default=None, ge=1, le=99)
    task: str = Field(min_length=1, max_length=ROUTER_CONTEXT_MAX_CHARS)

    @field_validator("action", "later")
    @classmethod
    def registered_actions(cls, value):
        from workflow_registry import ACTION_DEFINITIONS

        if any(action not in ACTION_DEFINITIONS for action in ([value] if isinstance(value, str) else value)):
            raise ValueError("Only registered steps can be continued.")
        return value


class InputConfirmation(BaseModel):
    """The user's answer to an input confirmation, as data beside their words (architecture repair phase 3,
    2026-11-30).

    Before, the answer became text -- "DATA_CONFIRMATION_APPROVED. PREVIOUS_ACTION=run_x. ... then run Y on it.
    X.field=v; CONFIRMED_INPUT_f=path; SELECTED_FIELD=f." -- that regexes read back into a decision (R18), the
    planner's bindings and the plan check's provenance: a lossy round trip (";" had to become ","; the user's folder
    had to be re-read from the words). Now the confirmed plan's own decision is reused as it is, the files carry
    their provenance as fields, and the turn's message is only what the user said. Built by the engine from a plan
    it showed, never from the user's words, so it may ground "selected" provenance.
    """

    model_config = ConfigDict(extra="forbid")

    approved: bool
    decision: dict
    """The confirmed plan's TaskDecision (model_dump): its workflow, chain, settings, organism and outputs."""
    inputs: dict[str, str] = Field(default_factory=dict)
    """Approved: every input the plan showed. Corrected: the inputs the user's answer gave (field=path)."""
    selected: list[str] = Field(default_factory=list)
    """Approved inputs the agent found (not given by the user): the user's approval makes them their choice."""
    defaulted: list[str] = Field(default_factory=list)
    """Outputs at the session's default location."""
    provided: dict[str, str] = Field(default_factory=dict)
    """What the plan showed as given by the user (inputs and outputs, e.g. output_file=outputs/my-net.tsv): still the
    user's own values on this turn, whose words need not repeat them."""
    carried: dict[str, str] = Field(default_factory=dict)
    """Files the agent found that the user has not confirmed yet (a missing-input answer leaves them as they were)."""

    @field_validator("inputs")
    @classmethod
    def input_roles_only(cls, inputs: dict[str, str]) -> dict[str, str]:
        if set(inputs) - INPUT_ROLE_FIELDS:
            raise ValueError("An input confirmation carries input roles only.")
        return inputs

    @model_validator(mode="after")
    def a_decision_and_known_fields(self):
        TaskDecision.model_validate(self.decision)
        if (set(self.selected) - set(self.inputs) or set(self.defaulted) - OUTPUT_ROLE_FIELDS
                or set(self.provided) - INPUT_ROLE_FIELDS - OUTPUT_ROLE_FIELDS
                or set(self.carried) - INPUT_ROLE_FIELDS or set(self.carried) & set(self.inputs)):
            raise ValueError("Selected fields must be confirmed inputs, defaulted ones outputs.")
        return self


__all__ = [
    "ContextualReplyResolution",
    "FollowUpContext",
    "ChainNext",
    "InputConfirmation",
    "ReplyIntent",
    "ReplyIntentDecision",
    "WorkflowConversationFact",
    "WorkflowContinuation",
]
