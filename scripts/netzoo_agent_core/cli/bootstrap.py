"""CLI validation, persistence, tracing, and Graph construction."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from typing import Callable

from ..contracts import ReplyIntentDecision
from ..contracts.planning import WorkflowPlan
from ..contracts.policy import ProjectPolicySnapshot
from ..contracts.task_state import TaskState, TaskStateError, load_task_state
from ..graph import build_graph, invoke_graph_turn
from ..llm import build_llm, validate_response_model, validate_router_model
from ..memory import EpisodeStore, UserProfileStore, _safe_memory_id
from ..policy import ProjectPolicyError, ProjectPolicyLoader
from ..presentation import _trace
from ..pricing import PriceCatalog
from ..session import (
    _safe_session_id,
    cleanup_runtime_storage,
    cleanup_trace_storage,
    load_session,
    load_session_payload,
    resolve_resume_id,
)
from ..settings import DEFAULT_ROUTER_MODEL, PROJECT_ROOT, TRACE_ROOT
from ..trace_store import LocalTraceStore
from ..trace_sync import TraceSyncWorker
from ..tracing import TraceRecorder
from .reply_resolution import ContextualReplyResolver, reply_max_tokens

__all__: list[str] = []


@dataclass(frozen=True, slots=True)
class MemoryRuntime:
    profile_id: str
    profile_store: UserProfileStore
    episode_store: EpisodeStore


@dataclass(slots=True)
class CliRuntime:
    memory: MemoryRuntime
    project_policy: ProjectPolicySnapshot
    session_id: str
    resume_id: str | None
    conversation: list
    pending_plan: WorkflowPlan | None
    active_usage: dict | None
    run_id: str | None
    recorder: TraceRecorder
    trace_store: LocalTraceStore
    ensure_trace_sync: Callable[[str], None]
    app: object
    input_func: Callable[[str], str]
    invoke_graph_turn_func: Callable[[object, dict], dict]
    reply_resolver: ContextualReplyResolver
    # The models this session runs under, recorded in its sidecar (session_meta).
    session_models: dict = field(default_factory=dict)
    # Log 410: a resumed session's finished last turn (plan, tool results, evaluation), from which
    # the machine rebuilds the follow-up context its next message is resolved against.
    resumed_turn: dict | None = None
    # Harness repair P3: a resumed session's task state (`contracts.task_state`).
    task_state: TaskState | None = None


@dataclass(slots=True)
class ResumedSession:
    """What a saved session gives the runtime that resumes it."""

    conversation: list
    pending_plan: WorkflowPlan | None
    resumed_turn: dict | None
    task_state: TaskState | None
    active_usage: dict | None
    run_id: str | None


def resumed_session(resume_id: str) -> ResumedSession:
    """A saved session read back: its conversation, a plan still waiting on input or confirmation, else the finished
    last turn (Log 410), and its task state (harness repair P3) -- a newer or damaged one is never read as none."""
    saved_payload = load_session_payload(resume_id)
    try:
        task_state = load_task_state(saved_payload)
    except TaskStateError as error:
        raise SystemExit(f"Session {resume_id} cannot be resumed: {error}") from error
    conversation, saved_plan, active_usage = load_session(resume_id, include_usage=True)
    pending_plan = resumed_turn = None
    if saved_plan:
        candidate = WorkflowPlan.model_validate(saved_plan)
        if candidate.status in {"needs_input", "needs_confirmation"}:
            pending_plan = candidate
        else:
            resumed_turn = {"plan": saved_plan, "tool_results": saved_payload.get("tool_results") or [],
                            "evaluation": saved_payload.get("evaluation"), "preview": saved_payload.get("preview")}
    return ResumedSession(conversation, pending_plan, resumed_turn, task_state, active_usage,
                          saved_payload.get("run_id"))


def _check_resume_profile(resume_id: str, profile_id: str) -> None:
    """Phase 7 (2026-12-01): a session resumes only under the profile that saved it."""
    try:
        saved = load_session_payload(resume_id).get("profile_id") or "default"
    except (OSError, ValueError):
        return  # a missing or damaged session is reported where it is loaded
    if saved != profile_id:
        raise SystemExit(f"Session {resume_id} belongs to profile '{saved}', not '{profile_id}'; resume it with "
                         f"--profile {saved}.")


def _refuse_existing_session(session: str) -> None:
    """Phase 7: --session names a new session; one that exists is continued only with --resume, never overwritten."""
    from .. import session as session_store

    if session_store._session_path(_safe_session_id(session)).exists():
        raise SystemExit(f"Session {session} already exists. Resume it with --resume {session}, or choose another "
                         "name.")


def _keep_session_models(args, resume_id: str) -> None:
    """A resumed session keeps the models it started with (one session, one model).

    Only defaults are replaced -- a model named on this command line wins --
    and only by models every allowlist still permits; otherwise the session
    runs under today's defaults and its sidecar records that it did.
    """
    from .. import session as session_store
    from ..session_meta import load_meta

    meta = load_meta(resume_id, sessions_root=session_store.SESSION_ROOT)
    # After a mid-conversation switch, a resume continues with the switched-to model.
    recorded = meta.get("current_models") or meta.get("models") or {}
    defaults = {
        "model": os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
        "router_model": os.environ.get("OPENROUTER_ROUTER_MODEL", DEFAULT_ROUTER_MODEL),
        "semantic_model": os.environ.get("OPENROUTER_SEMANTIC_MODEL"),
    }
    wanted = {"model": recorded.get("response"), "router_model": recorded.get("router"),
              "semantic_model": recorded.get("semantic")}
    try:
        if wanted["model"]:
            validate_response_model(wanted["model"])
        for name in ("router_model", "semantic_model"):
            if wanted[name]:
                validate_router_model(wanted[name])
    except ValueError:
        return
    for name, value in wanted.items():
        if value and getattr(args, name, None) == defaults[name]:
            setattr(args, name, value)


# OpenRouter's free models (ids ending in ":free") are reasoning models whose
# thinking counts as output: nemotron-3-super spent the whole 1,200-token cap
# thinking and returned no tool call, and its calls take 30-60 s (2026-10-02).
# They are not billed, so the caps that guard spending are raised for them only.
_FREE_MODEL_FLOORS = {
    "router_max_tokens": 6_000,
    "response_max_tokens": 6_000,
    "max_task_tokens": 150_000,
    "llm_timeout": 180.0,
}


def _widen_limits_for_free_models(args) -> None:
    models = (getattr(args, name, None) for name in ("model", "router_model", "semantic_model"))
    if not any(str(model or "").endswith(":free") for model in models):
        return
    for name, floor in _FREE_MODEL_FLOORS.items():
        setattr(args, name, max(getattr(args, name), floor))


def bootstrap_memory(args) -> MemoryRuntime:
    profile_id = _safe_memory_id(args.profile)
    profile_store = UserProfileStore()
    if (
        min(
            args.retention_days,
            args.session_hard_retention_days,
            args.episode_retention_days,
            args.episode_max_count,
            args.episode_max_mb,
            args.trace_retention_days,
        )
        <= 0
    ):
        raise SystemExit("Retention and memory limits must be positive.")
    return MemoryRuntime(
        profile_id=profile_id,
        profile_store=profile_store,
        episode_store=EpisodeStore(
            max_episodes=args.episode_max_count,
            retention_days=args.episode_retention_days,
            max_bytes=int(args.episode_max_mb * 1024 * 1024),
        ),
    )


def load_project_policy() -> ProjectPolicySnapshot:
    try:
        return ProjectPolicyLoader(PROJECT_ROOT).load()
    except ProjectPolicyError as error:
        raise SystemExit(f"Project policy validation failed: {error}") from error


def resumed_run_id(trace_store, recorder, run_id, *, session_id: str, profile_id: str) -> tuple[str, bool]:
    """The trace run a resumed session's turns are recorded in, and whether it continues a paused turn.

    A paused run (a turn that ended on a question) continues, with that turn's token usage. A
    one-shot --task run seals its trace when it ends, and continuing that session with --resume
    -- the non-interactive way to go on -- crashed appending to the sealed run; it now starts a
    new run that names the sealed one, and, as after a finished turn in the interactive loop,
    a new turn budget (the finished turn's usage was carried over and blocked routing).
    """
    if run_id and not trace_store.verify_run(run_id).sealed:
        recorder.append(run_id, "run.resumed", "cli", {"session_id": session_id})
        return str(run_id), True
    new_run = str(recorder.start_run(session_id=session_id, profile_id=profile_id))
    if run_id:
        recorder.append(new_run, "run.resumed", "cli", {"session_id": session_id, "previous_run_id": str(run_id)})
    return new_run, False


def bootstrap_runtime(
    args,
    memory_runtime: MemoryRuntime,
    policy: ProjectPolicySnapshot,
    *,
    recorder_factory=TraceRecorder,
) -> CliRuntime:
    """Build the runtime one conversation needs.

    ``recorder_factory`` exists so a non-terminal driver can wrap the recorder
    and forward trace events to a UI.  The wrapper must still persist through
    ``LocalTraceStore`` first; a UI may not see an event the hash chain does
    not have.
    """
    from ..switches import warm_code_version

    warm_code_version()  # read before the first run.started needs it (see warm_code_version)

    from ..provider_config import llm_api_key
    from ..switches import check_environment

    check_environment()  # repair phase 2: a switch set to a value it does not allow stops here, never reads as "off"
    if not llm_api_key():
        raise SystemExit(
            "Missing OPENROUTER_API_KEY (or a provider key saved in the desktop Settings). "
            "Export it first, for example:\n"
            "export OPENROUTER_API_KEY='sk-or-v1-...'"
        )

    cleanup = cleanup_runtime_storage(
        args.retention_days,
        args.session_hard_retention_days,
    )
    cleanup["traces"] = cleanup_trace_storage(args.trace_retention_days)
    if any(cleanup.values()):
        _trace(
            "done",
            "Expired runtime data was pruned",
            (
                f"sessions={cleanup['sessions']}, logs={cleanup['logs']}, "
                f"traces={cleanup['traces']}"
            ),
        )

    resume_id = resolve_resume_id(args.resume, memory_runtime.profile_id)
    if resume_id:
        _check_resume_profile(resume_id, memory_runtime.profile_id)
        _keep_session_models(args, resume_id)
    elif args.session:
        _refuse_existing_session(args.session)
    args._parsed_limits = {name: getattr(args, name) for name in _LIMIT_NAMES}
    _widen_limits_for_free_models(args)
    if min(args.router_max_tokens, args.response_max_tokens, args.max_task_tokens) <= 0:
        raise SystemExit("Token limits must be positive integers.")
    if args.llm_timeout <= 0:
        raise SystemExit("--llm-timeout must be positive.")
    try:
        validate_router_model(args.router_model)
        if args.semantic_model:
            validate_router_model(args.semantic_model)
        validate_response_model(args.model)
    except ValueError as error:
        raise SystemExit(str(error)) from error

    session_id = _safe_session_id(args.session or resume_id or uuid.uuid4().hex[:8])
    conversation = []
    pending_plan = None
    resumed_turn = None
    active_usage = None
    trace_store = LocalTraceStore(TRACE_ROOT)
    trace_store.preflight()
    recorder = recorder_factory(trace_store)
    collector_url = os.environ.get("NETZOO_OBSERVER_URL", "").strip()
    collector_agent_key = os.environ.get("NETZOO_OBSERVER_AGENT_KEY", "").strip()
    allow_insecure_observer = os.environ.get(
        "NETZOO_OBSERVER_ALLOW_INSECURE", ""
    ).casefold() in {"1", "true", "yes"}
    sync_worker = (
        TraceSyncWorker(
            trace_store,
            collector_url,
            collector_agent_key,
            allow_insecure=allow_insecure_observer,
        )
        if collector_url and collector_agent_key
        else None
    )
    synchronizing_runs: set[str] = set()

    def ensure_trace_sync(active_run_id: str) -> None:
        if sync_worker is None or active_run_id in synchronizing_runs:
            return
        sync_worker.start_background(active_run_id)
        synchronizing_runs.add(active_run_id)

    run_id = None
    task_state = None
    if resume_id:
        saved = resumed_session(resume_id)
        conversation, pending_plan, resumed_turn, task_state = (saved.conversation, saved.pending_plan,
                                                                saved.resumed_turn, saved.task_state)
        active_usage = saved.active_usage
        run_id, paused = resumed_run_id(trace_store, recorder, saved.run_id,
                                        session_id=session_id, profile_id=memory_runtime.profile_id)
        if not paused:
            active_usage = None
        ensure_trace_sync(run_id)
        _trace("done", f"Resumed session {session_id}")
    else:
        _trace("done", f"Session: {session_id}")

    app, reply_resolver = build_model_layer(args, memory_runtime, policy, recorder)
    return CliRuntime(
        session_models=_session_models(args),
        memory=memory_runtime,
        project_policy=policy,
        session_id=session_id,
        resume_id=resume_id,
        conversation=conversation,
        pending_plan=pending_plan,
        active_usage=active_usage,
        run_id=run_id,
        recorder=recorder,
        trace_store=trace_store,
        ensure_trace_sync=ensure_trace_sync,
        app=app,
        input_func=input,
        invoke_graph_turn_func=invoke_graph_turn,
        reply_resolver=reply_resolver,
        resumed_turn=resumed_turn,
        task_state=task_state,
    )


def _session_models(args) -> dict:
    return {
        "response": args.model,
        "router": args.router_model,
        "semantic": args.semantic_model or args.router_model,
    }


def build_model_layer(args, memory_runtime: MemoryRuntime, policy: ProjectPolicySnapshot, recorder):
    """The graph and the reply resolver: everything in a session bound to its models."""
    app = build_graph(
        args.model,
        args.temperature,
        profile_id=memory_runtime.profile_id,
        profile_store=memory_runtime.profile_store,
        episode_store=memory_runtime.episode_store,
        project_policy=policy,
        router_model_name=args.router_model,
        semantic_model_name=args.semantic_model,
        router_max_tokens=args.router_max_tokens,
        response_max_tokens=args.response_max_tokens,
        task_token_budget=args.max_task_tokens,
        timeout_seconds=args.llm_timeout,
        trace_recorder=recorder,
    )
    reply_llm = build_llm(
        args.router_model,
        0.0,
        max_output_tokens=min(args.router_max_tokens, reply_max_tokens(args.router_model)),
        timeout_seconds=args.llm_timeout,
    )
    reply_model = reply_llm.with_structured_output(
        ReplyIntentDecision,
        method="function_calling",
        include_raw=True,
    )
    reply_resolver = ContextualReplyResolver(
        reply_model,
        model_name=args.router_model,
        task_token_budget=args.max_task_tokens,
        recorder=recorder,
        price_catalog=PriceCatalog.from_environment(),
        max_output_tokens=min(args.router_max_tokens, reply_max_tokens(args.router_model)),
    )
    return app, reply_resolver


_LIMIT_NAMES = tuple(_FREE_MODEL_FLOORS)


def switch_session_model(args, runtime: CliRuntime, model: str) -> dict:
    """Run the rest of a conversation on another model, keeping everything else.

    The conversation, the open task (TaskState), a pending plan or question and
    the trace run all stay as they are: only the LLM-bound layer (the graph and
    the reply resolver) is rebuilt. The saved provider is re-read first, so a
    key or provider saved in Settings mid-session takes effect here. Raises
    ValueError, and changes nothing, when the model is not allowed.
    """
    from ..provider_config import apply_to_environment
    from ..session_meta import record_model_switch
    from .. import session as session_store

    model = str(model or "").strip()
    if not model:
        raise ValueError("Choose a model.")
    # The limits as parsed, before any free-model widening, so leaving a free
    # model for a billed one also brings the billed caps back.
    original = getattr(args, "_parsed_limits", None)
    if original is None:
        original = {name: getattr(args, name) for name in _LIMIT_NAMES}
    previous = {name: getattr(args, name) for name in ("model", "router_model", "semantic_model", *_LIMIT_NAMES)}
    config = apply_to_environment()
    try:
        validate_response_model(model)
        validate_router_model(model)
        args.model = args.router_model = args.semantic_model = model
        for name, value in original.items():
            setattr(args, name, value)
        _widen_limits_for_free_models(args)
        app, reply_resolver = build_model_layer(args, runtime.memory, runtime.project_policy, runtime.recorder)
    except Exception:
        for name, value in previous.items():
            setattr(args, name, value)
        raise
    runtime.app = app
    runtime.reply_resolver = reply_resolver
    runtime.session_models = _session_models(args)
    try:
        record_model_switch(runtime.session_id, runtime.session_models, provider=config["provider"],
                            sessions_root=session_store.SESSION_ROOT)
    except Exception:  # noqa: BLE001 - bookkeeping must not undo a switch
        pass
    return {"models": dict(runtime.session_models), "provider": config["provider"]}
