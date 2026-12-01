"""What the agent has been asked before, and what it is running under.

Reading only. Sessions are summarised from the checkpoints the CLI already
writes, so the two drivers see the same history, and the settings view
reports the configuration rather than offering to change it: the model
allowlists and the token budget are what stop a stray request reaching an
expensive model, and a window that could edit them would be a window that
could remove that stop.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .. import settings as runtime_settings
from ..session_meta import card_for, load_meta, normalize_tags, read_archive, readable_request, set_details, set_tags
from ..output_tags import tags_for
from ..session_outputs import SESSION_OUTPUT_ROOT
from ..settings import SESSION_ROOT
from . import files as output_files

__all__ = [
    "SessionSummary",
    "measure_storage",
    "SessionTranscript",
    "compare_sessions",
    "describe_settings",
    "list_sessions",
    "output_provenance",
    "outputs_by_session",
    "has_checkpoint",
    "read_transcript",
    "session_details",
    "tag_counts",
    "update_details",
    "update_tags",
]

#: Summaries are cheap but there are hundreds of checkpoints; show the recent.
DEFAULT_LIMIT = 60

#: Statuses a session can be resumed from, per `latest_pending_session_id` (`session.waiting_session`).
RESUMABLE = {"needs_input", "needs_confirmation", "awaiting_answer"}


@dataclass(frozen=True, slots=True)
class SessionSummary:
    session_id: str
    profile_id: str
    updated_at: float
    auto_generated: bool
    workflow: str
    status: str
    resumable: bool
    title: str
    total_tokens: int
    tags: tuple[str, ...] = ()
    models: dict | None = None
    outputs: tuple[str, ...] = ()
    """Files the session's successful runs wrote, project-relative."""
    output_dir: str = ""
    name: str = ""
    """What the person named the session; `title` stays their first request."""
    notes: str = ""
    auto_title: str = ""
    """A few words NetZoo wrote from the first request (session_title); shown when there is no `name`."""


@dataclass(frozen=True, slots=True)
class SessionTranscript:
    session_id: str
    status: str
    workflow: str
    resumable: bool
    messages: list[dict]
    """`{role, content}`, the compacted form `save_session` already writes,
    plus `card` on an assistant message whose brief form was recorded."""
    truncated: bool
    """True when the checkpoint itself is a compacted view of a longer run."""
    tags: tuple[str, ...] = ()
    models: dict | None = None
    outputs: tuple[str, ...] = ()
    output_dir: str = ""
    title: str = ""
    name: str = ""
    notes: str = ""


def _first_request(payload: dict, meta: dict | None = None) -> str:
    """The user's own words, which is how a person recognises a session.

    The sidecar keeps the first request once it is known; the checkpoint keeps
    only the newest turns and stores replies in the machine's own form, so a
    picked workflow's turn ("Continue with the X workflow.", or an older session's `PREVIOUS_ACTION=…`) is never
    shown as a title.
    """
    if meta and meta.get("first_request"):
        return str(meta["first_request"])[:160]
    for message in payload.get("messages") or []:
        if not isinstance(message, dict):
            continue
        if message.get("type") in {"human", "HumanMessage"} or message.get("role") == "user":
            request = readable_request(str(message.get("content") or ""))
            if request:
                return request
    workflow = str((payload.get("plan") or {}).get("workflow") or "")
    return f"Continue {workflow}" if workflow and workflow != "NO-TOOL" else ""


def _saved_status(payload: dict) -> str:
    """A prepared plan is not evidence that its execution completed."""
    plan = payload.get("plan") or {}
    status = str(plan.get("status") or "unknown")
    if status in RESUMABLE:
        return status
    task = payload.get("task_state")
    if isinstance(task, dict) and task.get("status") != "closed" and task.get("pending"):
        return "awaiting_answer"  # harness repair P3: clarifying questions not yet answered
    evaluation = payload.get("evaluation") or {}
    if evaluation.get("status") == "failed":
        return "failed"
    if evaluation.get("status") == "completed":
        results = [item for item in payload.get("tool_results") or []
                   if isinstance(item, dict) and not item.get("superseded")
                   and item.get("action") != "inspect_inputs"]
        return "dry_run" if results and all(item.get("status") == "dry_run" for item in results) else "completed"
    return status


def _outputs(payload: dict) -> tuple[str, ...]:
    """Files successful runs recorded, as project-relative paths, in run order."""
    found: list[str] = []
    for item in payload.get("tool_results") or []:
        if not isinstance(item, dict) or item.get("superseded") or item.get("status") != "success":
            continue
        if not str(item.get("action") or "").startswith("run_"):
            continue
        for artifact in item.get("artifacts") or []:
            text = str(artifact)
            relative = text.split("/work/", 1)[1] if text.startswith("/work/") else text
            if relative not in found:
                found.append(relative)
    return tuple(found[:200])


def _summarise(path: Path) -> SessionSummary | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # A half-written or hand-edited checkpoint is skipped, not fatal: the
        # history list must never be the reason the window fails to open.
        return None
    if not isinstance(payload, dict):
        return None
    plan = payload.get("plan") or {}
    usage = payload.get("token_usage") or {}
    if not isinstance(plan, dict) or not isinstance(usage, dict) or not isinstance(payload.get("evaluation") or {}, dict):
        return None
    if not isinstance(payload.get("messages") or [], list) or not isinstance(payload.get("tool_results") or [], list):
        return None
    try:
        updated = path.stat().st_mtime
        tokens = int(usage.get("total_tokens") or 0)
    except (OSError, TypeError, ValueError, OverflowError):
        return None
    status = _saved_status(payload)
    session_id = str(payload.get("session_id") or path.stem)
    try:
        meta = load_meta(session_id, sessions_root=SESSION_ROOT)
    except ValueError:
        meta = {"tags": [], "models": {}, "name": "", "notes": ""}
    return SessionSummary(
        session_id=session_id,
        profile_id=str(payload.get("profile_id") or "default"),
        updated_at=updated,
        auto_generated=bool(payload.get("auto_generated")),
        workflow=str(plan.get("workflow") or ""),
        status=status,
        resumable=status in RESUMABLE,
        title=_first_request(payload, meta),
        total_tokens=int(meta.get("tokens_total") or 0) or tokens,
        tags=tuple(meta.get("tags") or ()),
        models=dict(meta.get("models") or {}) or None,
        outputs=_outputs(payload),
        output_dir=str(meta.get("output_dir") or ""),
        name=str(meta.get("name") or ""),
        notes=str(meta.get("notes") or ""),
        auto_title=str(meta.get("auto_title") or ""),
    )


def list_sessions(limit: int = DEFAULT_LIMIT, profile_id: str = "", *, offset: int = 0,
                  query: str = "", status: str = "all", tag: str = "") -> list[SessionSummary]:
    """Newest first. Resumable sessions are the ones worth coming back to."""
    if not SESSION_ROOT.exists():
        return []
    paths = []
    for path in SESSION_ROOT.glob("*.json"):
        try:
            paths.append((path.stat().st_mtime, path))
        except OSError:
            continue
    paths.sort(key=lambda item: (item[0], item[1].name), reverse=True)
    summaries: list[SessionSummary] = []
    needle = query.strip().casefold()
    matched = 0
    for _, path in paths:
        summary = _summarise(path)
        if summary is None:
            continue
        if profile_id and summary.profile_id != profile_id:
            continue
        if status != "all" and summary.status != status:
            continue
        if tag and tag.casefold() not in {item.casefold() for item in summary.tags}:
            continue
        haystack = "\n".join([summary.name, summary.auto_title, summary.title, summary.workflow, summary.session_id,
                              *summary.tags, summary.notes])
        if needle and needle not in haystack.casefold():
            continue
        matched += 1
        if matched <= offset:
            continue
        summaries.append(summary)
        if len(summaries) >= limit:
            break
    return summaries


def read_transcript(session_id: str) -> SessionTranscript | None:
    """The conversation as the checkpoint holds it.

    Read-only, and read from the same file the terminal writes, so a session
    is the same session whichever driver produced it. `save_session` compacts
    long runs, so this is what the agent kept, not necessarily every turn —
    `truncated` says so rather than presenting a trimmed history as complete.
    """
    path = SESSION_ROOT / f"{_safe(session_id)}.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    plan = payload.get("plan") or {}
    status = str(plan.get("status") or "unknown")
    session_id = str(payload.get("session_id") or path.stem)
    meta = load_meta(session_id, sessions_root=SESSION_ROOT)
    archive = read_archive(session_id, sessions_root=SESSION_ROOT)
    messages = []
    # Turns compaction moved out of the checkpoint come first, so the transcript is whole.
    for item in [*archive["messages"], *(payload.get("messages") or [])]:
        if not isinstance(item, dict):
            continue
        message = {"role": str(item.get("role") or "user"), "content": str(item.get("content") or "")}
        if message["role"] == "assistant" and (card := card_for(meta, message["content"])):
            message["card"] = card
        messages.append(message)
    return SessionTranscript(
        session_id=session_id,
        status=status,
        workflow=str(plan.get("workflow") or ""),
        resumable=status in RESUMABLE,
        messages=messages,
        # Incomplete only when the archive itself had to drop turns, or for a
        # checkpoint written before the archive existed that says it was cut.
        truncated=bool(archive["dropped"] or (not archive["messages"]
                                              and (payload.get("compacted") or payload.get("truncated")))),
        tags=tuple(meta.get("tags") or ()),
        models=dict(meta.get("models") or {}) or None,
        outputs=_outputs(payload),
        output_dir=str(meta.get("output_dir") or ""),
        title=_first_request(payload, meta),
        name=str(meta.get("name") or ""),
        notes=str(meta.get("notes") or ""),
    )


def update_tags(session_id: str, tags) -> list[str]:
    """Replace a saved session's tags; the checkpoint itself is not touched."""
    if not (SESSION_ROOT / f"{_safe(session_id)}.json").is_file():
        raise FileNotFoundError(session_id)
    return set_tags(session_id, normalize_tags(tags), sessions_root=SESSION_ROOT)


def update_details(session_id: str, *, name=None, notes=None) -> dict:
    """Rename or annotate a saved session; the checkpoint itself is not touched."""
    if not (SESSION_ROOT / f"{_safe(session_id)}.json").is_file():
        raise FileNotFoundError(session_id)
    return set_details(session_id, name=name, notes=notes, sessions_root=SESSION_ROOT)


def has_checkpoint(session_id: str) -> bool:
    """Whether a bare id names a saved session."""
    try:
        return (SESSION_ROOT / f"{_safe(session_id)}.json").is_file()
    except ValueError:
        return False


def session_details(session_id: str) -> dict:
    """What the person attached to a session, whether or not it has a checkpoint yet."""
    meta = load_meta(_safe(session_id), sessions_root=SESSION_ROOT)
    return {"session_id": session_id, "name": meta["name"], "notes": meta["notes"],
            "tags": list(meta["tags"]), "models": dict(meta.get("models") or {}),
            # The models it runs under now, after any mid-conversation switch.
            "current_models": dict(meta.get("current_models") or meta.get("models") or {}),
            "model_switches": list(meta.get("model_switches") or [])}


def tag_counts(limit: int = 500) -> list[dict]:
    """Every tag in use, most used first, so a filter can offer them."""
    counts: dict[str, list] = {}
    for summary in list_sessions(limit=limit):
        for tag in summary.tags:
            entry = counts.setdefault(tag.casefold(), [tag, 0])
            entry[1] += 1
    return [{"tag": tag, "count": count}
            for tag, count in sorted(counts.values(), key=lambda item: (-item[1], item[0].casefold()))]


def output_provenance(relative: str, limit: int = 500) -> list[dict]:
    """The sessions that wrote an output, newest first.

    A file under `outputs/sessions/<id>/` belongs to that session by
    construction. Anything else is matched against what each session's
    successful runs recorded -- so an older shared `outputs/demo` file can list
    several sessions, the newest being the one whose version is on disk.
    """
    relative = relative.strip().lstrip("/")
    owners = []
    for summary in list_sessions(limit=limit):
        folder = f"outputs/sessions/{summary.session_id}/"
        if relative.startswith(folder) or relative in summary.outputs:
            owners.append({
                "session_id": summary.session_id,
                "title": summary.title,
                "name": summary.name,
                "workflow": summary.workflow,
                "status": summary.status,
                "updated_at": summary.updated_at,
                "tags": list(summary.tags),
                "owns_folder": relative.startswith(folder),
            })
    return owners


#: What every run writes beside its results: never a result itself.
_RUN_REPORT = re.compile(r"-execution-.+_TW(?:-\d+)?\.md$")
_RUN_RECORD = re.compile(r"^manifest\.json$|-execution-.+_TW(?:-\d+)?\.md$")


def _role(name: str, result: bool) -> str:
    if _RUN_REPORT.search(name):
        return "report"
    if name == "manifest.json":
        return "manifest"
    return "result" if result else "file"


def outputs_by_session(limit: int = 500) -> dict:
    """One entry per session with files in outputs/, the most recently written first.

    A session's files are everything in its own folder (`outputs/sessions/<id>/`:
    each result, its manifest and the run's execution record) plus what its runs
    recorded elsewhere, so a run that wrote several files is one entry holding
    only that session's files. A file several sessions wrote to the same place
    (the old shared `outputs/demo`) is the newest writer's, whose version is on
    disk. A folder whose checkpoint has expired is still listed. A file is a
    `result` when a run recorded it and it is not the run's manifest or
    execution record. `other_files` counts what no session wrote, for the
    folder browser.
    """
    summaries = {summary.session_id: summary for summary in list_sessions(limit=limit)}
    folders = output_files.subdirectories(SESSION_OUTPUT_ROOT)
    owned: dict[str, dict] = {}
    for session_id in folders:
        for item in output_files.files_under(f"{SESSION_OUTPUT_ROOT}/{session_id}"):
            owned.setdefault(session_id, {})[item.path] = item
    taken = {path for items in owned.values() for path in items}
    results: dict[str, set[str]] = {}
    for session_id, summary in summaries.items():  # newest first
        for path in summary.outputs:
            if not path.startswith(f"{output_files.FILE_ROOT}/"):
                continue
            entry = output_files.file_entry(path)
            # A recorded artifact can be a folder of files (per-sample networks).
            for item in [entry] if entry else output_files.files_under(path):
                if item.path in owned.get(session_id, {}):
                    results.setdefault(session_id, set()).add(item.path)
                elif item.path not in taken:
                    owned.setdefault(session_id, {})[item.path] = item
                    results.setdefault(session_id, set()).add(item.path)
                    taken.add(item.path)
    entries = []
    for session_id, items in owned.items():
        summary = summaries.get(session_id)
        meta = {} if summary else load_meta(session_id, sessions_root=SESSION_ROOT)
        marked = {path for path in results.get(session_id, set()) if not _RUN_RECORD.search(path.rsplit("/", 1)[-1])}
        entries.append({
            "session_id": session_id,
            "name": summary.name if summary else str(meta.get("name") or ""),
            "title": summary.title if summary else "",
            "workflow": summary.workflow if summary else "",
            "status": summary.status if summary else "",
            "saved": summary is not None,
            "added_at": max(item.modified_at for item in items.values()),
            "folder": f"{SESSION_OUTPUT_ROOT}/{session_id}" if session_id in folders else "",
            "files": [
                {"name": item.name, "path": item.path, "size_bytes": item.size_bytes,
                 "modified_at": item.modified_at, "result": item.path in marked,
                 "role": _role(item.name, item.path in marked)}
                for item in sorted(items.values(), key=lambda item: (item.path not in marked, item.path))
            ],
        })
    entries.sort(key=lambda entry: (entry["added_at"], entry["session_id"]), reverse=True)
    tagged = tags_for([file["path"] for entry in entries for file in entry["files"]])
    for entry in entries:
        for file in entry["files"]:
            file["tags"] = tagged.get(file["path"], {"auto": [], "user": []})
    others = [item for item in output_files.files_under(output_files.FILE_ROOT, limit=2000, skip=("sessions",))
              if item.path not in taken]
    return {"sessions": entries, "other_files": len(others)}


_INPUT_FIELDS = (
    "expression_file", "motif_file", "ppi_file", "mirna_file", "coexpression_file", "design_file",
    "network_file", "mutation_file", "exon_size_file", "cancer_gene_file", "pathway_file",
    "omics_layer_1", "omics_layer_2",
)


def compare_sessions(session_ids: list[str]) -> list[dict]:
    """Side-by-side facts of several saved sessions: what each ran, on what, with what."""
    rows = []
    for session_id in session_ids[:6]:
        path = SESSION_ROOT / f"{_safe(session_id)}.json"
        summary = _summarise(path) if path.is_file() else None
        if summary is None:
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        decision = ((payload.get("plan") or {}).get("decision") or {})
        rows.append({
            "session_id": summary.session_id,
            "title": summary.title,
            "name": summary.name,
            "notes": summary.notes,
            "status": summary.status,
            "workflow": summary.workflow,
            "updated_at": summary.updated_at,
            "total_tokens": summary.total_tokens,
            "tags": list(summary.tags),
            "models": summary.models or {},
            "inputs": {field: str(decision[field]) for field in _INPUT_FIELDS if decision.get(field)},
            "outputs": list(summary.outputs),
            "output_dir": summary.output_dir,
        })
    return rows


def _safe(session_id: str) -> str:
    """Only a bare id names a checkpoint; anything else is not a session."""
    cleaned = "".join(c for c in session_id if c.isalnum() or c in "-_")
    if not cleaned or cleaned != session_id:
        raise ValueError(f"{session_id!r} is not a session id")
    return cleaned


def measure_storage() -> dict:
    """How much the runtime stores keep, so the question is answerable.

    Reported rather than guessed at: a trace run is small, but there are a lot
    of them, and "is this wasting space?" should be a thing you can look at.
    Unsealed runs are counted separately because retention never removes them.
    """
    def _walk(root: Path) -> tuple[int, int]:
        if not root.exists():
            return 0, 0
        count = total = 0
        for path in root.rglob("*"):
            if path.is_file():
                count += 1
                try:
                    total += path.stat().st_size
                except OSError:
                    continue
        return count, total

    session_files, session_bytes = _walk(SESSION_ROOT)
    trace_files, trace_bytes = _walk(runtime_settings.TRACE_ROOT)
    trace_runs = unsealed = 0
    if runtime_settings.TRACE_ROOT.exists():
        for entry in runtime_settings.TRACE_ROOT.iterdir():
            if not entry.is_dir():
                continue
            trace_runs += 1
            try:
                manifest = json.loads((entry / "manifest.json").read_text())
            except (OSError, ValueError):
                unsealed += 1
                continue
            if not (manifest.get("sealed") and manifest.get("finished_at")):
                unsealed += 1
    return {
        "sessions": {"files": session_files, "bytes": session_bytes},
        "traces": {
            "files": trace_files,
            "bytes": trace_bytes,
            "runs": trace_runs,
            "unsealed_runs": unsealed,
        },
    }


def _model(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip() or "(unset)"


def describe_settings() -> dict:
    """The configuration this daemon is actually running under.

    Reported, not editable -- except the provider, which has its own route
    (``/v1/provider``): the limits and the .env allowlists stay read-only.
    """
    from ..provider_config import public_view

    provider = public_view()
    from ..switches import snapshot

    return {
        "switches": snapshot(),
        "models": {
            "response": _model("OPENROUTER_MODEL"),
            "router": _model("OPENROUTER_ROUTER_MODEL"),
            "semantic": _model("OPENROUTER_SEMANTIC_MODEL"),
        },
        # What `validate_*_model` enforces, defaults included: the desktop
        # offers a session model only when both roles accept it.
        "allowlists": {
            "response": _model("NETZOO_RESPONSE_MODEL_ALLOWLIST", runtime_settings.DEFAULT_ROUTER_MODEL),
            "router": _model("NETZOO_ROUTER_MODEL_ALLOWLIST", runtime_settings.DEFAULT_ROUTER_MODEL),
        },
        "limits": {
            "task_token_budget": int(
                os.environ.get("NETZOO_MAX_TASK_TOKENS")
                or runtime_settings.DEFAULT_TASK_TOKEN_BUDGET
            ),
            "tool_timeout_seconds": float(runtime_settings.TOOL_TIMEOUT_SECONDS),
            "llm_timeout_seconds": float(
                os.environ.get("NETZOO_LLM_TIMEOUT_SECONDS")
                or runtime_settings.DEFAULT_LLM_TIMEOUT_SECONDS
            ),
        },
        "paths": {
            "project_root": str(runtime_settings.PROJECT_ROOT),
            "host_project_root": os.environ.get("NETZOO_HOST_PROJECT_ROOT", ""),
            "traces": str(runtime_settings.TRACE_ROOT),
            "sessions": str(SESSION_ROOT),
        },
        "retention_days": {
            "sessions": int(
                os.environ.get("NETZOO_SESSION_RETENTION_DAYS")
                or runtime_settings.DEFAULT_RETENTION_DAYS
            ),
            "traces": int(os.environ.get("NETZOO_TRACE_RETENTION_DAYS") or 30),
        },
        "storage": measure_storage(),
        "api_key_present": provider["key_source"] != "none" or provider["provider"] != "openrouter",
        # The provider sessions start under (Settings), never with its key, and
        # the models a session may start on or switch to under it.
        "provider": provider,
        "model_choices": provider["model_choices"],
    }
