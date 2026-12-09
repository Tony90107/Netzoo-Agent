"""Short-term resumable session persistence and runtime retention."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID


from .contracts import (
    AIMessage,
    DEFAULT_RETENTION_DAYS,
    DEFAULT_SESSION_HARD_RETENTION_DAYS,
    HumanMessage,
    LLMUsage,
    SESSION_ROOT,
    TRACE_ROOT,
    TOOL_LOG_ROOT,
)
from .trace_contracts import RunManifest

from .memory import (
    _write_json_atomic,
)

__all__ = [
    "_safe_session_id",
    "_session_path",
    "_is_auto_session_id",
    "latest_pending_session_id",
    "resolve_resume_id",
    "cleanup_runtime_storage",
    "cleanup_trace_storage",
    "delete_session",
    "compact_conversation",
    "save_session",
    "save_task_state",
    "load_session",
    "load_session_payload",
]


def _safe_session_id(session_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", session_id).strip(".-")
    if not cleaned:
        raise ValueError("session id must contain a letter or number")
    return cleaned[:80]


def _session_path(session_id: str) -> Path:
    return SESSION_ROOT / f"{_safe_session_id(session_id)}.json"


def _is_auto_session_id(session_id: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{8}", session_id))


def waiting_session(payload: dict) -> bool:
    """Whether a saved session waits on its user: a plan needing input or confirmation, or (harness repair P3) a task
    whose clarifying questions are unanswered -- an ASK or CLARIFY turn, saved as respond_only, is resumed, not pruned."""
    if (payload.get("plan") or {}).get("status") in {"needs_input", "needs_confirmation"}:
        return True
    task = payload.get("task_state")
    return isinstance(task, dict) and task.get("status") != "closed" and bool(task.get("pending"))


def latest_pending_session_id(profile_id: str | None = None) -> str | None:
    """Return the newest resumable clarification without requiring the user to know its id."""
    if not SESSION_ROOT.exists():
        return None
    pending: list[tuple[int, str]] = []
    for path in SESSION_ROOT.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not waiting_session(payload):
                continue
            if profile_id and payload.get("profile_id", "default") != profile_id:
                continue
            pending.append(
                (path.stat().st_mtime_ns, str(payload.get("session_id") or path.stem))
            )
        except (OSError, ValueError, TypeError):
            continue
    if not pending:
        return None
    pending.sort(reverse=True)
    return pending[0][1]


def resolve_resume_id(requested_resume: str | None, profile_id: str) -> str | None:
    """Resolve an explicit resume request; fresh interactive starts do not auto-resume."""
    if requested_resume == "latest":
        resume_id = latest_pending_session_id(profile_id)
        if not resume_id:
            raise SystemExit("No pending session is available to resume.")
        return resume_id
    return requested_resume


def cleanup_runtime_storage(
    retention_days: int = DEFAULT_RETENTION_DAYS,
    hard_retention_days: int = DEFAULT_SESSION_HARD_RETENTION_DAYS,
) -> dict[str, int]:
    """Prune routine data, with a hard expiry for every session kind.

    Several CLI processes can start together and prune the same files; a file
    another one already removed is skipped (TEST_PROMPTS r6, 2026-10-04).
    """
    cutoff = time.time() - max(retention_days, 1) * 86_400
    hard_cutoff = time.time() - max(hard_retention_days, retention_days, 1) * 86_400
    removed = {"sessions": 0, "logs": 0}
    if SESSION_ROOT.exists():
        SESSION_ROOT.chmod(0o700)
        for entry in os.scandir(SESSION_ROOT):
            if not entry.is_file(follow_symlinks=False) or not entry.name.endswith(".json"):
                continue
            path = Path(entry.path)
            try:
                metadata = entry.stat(follow_symlinks=False)
                if metadata.st_mode & 0o077:
                    path.chmod(0o600)
                modified_at = metadata.st_mtime
                if modified_at < hard_cutoff:
                    path.unlink()
                    _forget_meta(path.stem)
                    removed["sessions"] += 1
                    continue
            except FileNotFoundError:
                continue
            if modified_at >= cutoff or not _is_auto_session_id(path.stem):
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if waiting_session(payload):
                    continue
                if _is_kept(path.stem):
                    # A session someone tagged, named or annotated is an
                    # experiment they meant to keep: it is retained like a
                    # named one, up to the hard expiry.
                    continue
                path.unlink()
                _forget_meta(path.stem)
                removed["sessions"] += 1
            except (OSError, ValueError, TypeError):
                continue
    if TOOL_LOG_ROOT.exists():
        TOOL_LOG_ROOT.chmod(0o700)
        for entry in os.scandir(TOOL_LOG_ROOT):
            if not entry.is_file(follow_symlinks=False) or not entry.name.endswith(".log"):
                continue
            path = Path(entry.path)
            try:
                metadata = entry.stat(follow_symlinks=False)
                if metadata.st_mode & 0o077:
                    path.chmod(0o600)
                if metadata.st_mtime < cutoff:
                    path.unlink()
                    removed["logs"] += 1
            except OSError:
                continue
    return removed


def cleanup_trace_storage(
    retention_days: int = 90,
    *,
    trace_root: Path = TRACE_ROOT,
) -> int:
    """Remove only sealed trace runs older than the configured retention."""
    root = Path(trace_root).resolve()
    if not root.exists():
        return 0
    cutoff = datetime.now(timezone.utc).timestamp() - max(retention_days, 1) * 86_400
    removed = 0
    for entry in os.scandir(root):
        if not entry.is_dir(follow_symlinks=False):
            continue
        try:
            UUID(entry.name)
        except ValueError:
            continue
        try:
            if entry.stat(follow_symlinks=False).st_mtime >= cutoff:
                continue
        except OSError:
            continue
        candidate = Path(entry.path)
        resolved = candidate.resolve()
        if resolved.parent != root:
            continue
        manifest_path = resolved / "manifest.json"
        try:
            # Active and recently completed runs cannot be expired. Avoid
            # parsing every manifest on each CLI startup; large local trace
            # stores otherwise make retention cleanup dominate boot time.
            if manifest_path.stat().st_mtime >= cutoff:
                continue
            manifest = RunManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        if not manifest.sealed or manifest.finished_at is None:
            continue
        if manifest.finished_at.timestamp() >= cutoff:
            continue
        try:
            shutil.rmtree(resolved)
        except FileNotFoundError:
            # Another process is removing the same run; finish what is left.
            shutil.rmtree(resolved, ignore_errors=True)
            continue
        removed += 1
    return removed


def _is_kept(session_id: str) -> bool:
    from .session_meta import is_kept, load_meta

    try:
        return is_kept(load_meta(session_id, sessions_root=SESSION_ROOT))
    except (OSError, ValueError):
        return False


def _forget_meta(session_id: str) -> None:
    from .session_meta import delete_meta

    try:
        delete_meta(session_id, sessions_root=SESSION_ROOT)
    except (OSError, ValueError):
        return


def delete_session(session_id: str) -> bool:
    path = _session_path(session_id)
    if not path.exists():
        return False
    path.unlink()
    _forget_meta(session_id)
    return True


def compact_conversation(
    messages: list,
    *,
    max_messages: int = 12,
    max_chars: int = 16_000,
) -> list:
    """Bound persisted short-term history while preserving the newest turns."""
    kept = []
    used_chars = 0
    for message in reversed(messages):
        content = str(getattr(message, "content", ""))
        if kept and (
            len(kept) >= max_messages or used_chars + len(content) > max_chars
        ):
            break
        kept.append(message)
        used_chars += len(content)
    return list(reversed(kept))


def save_session(
    session_id: str,
    messages: list,
    state: dict,
    profile_id: str = "default",
) -> Path:
    """Persist enough state to resume a CLI clarification after container exit."""
    path = _session_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized_messages = []
    for message in messages:
        role = "assistant" if getattr(message, "type", "") == "ai" else "user"
        serialized_messages.append({"role": role, "content": str(message.content)})
    created_at = time.time()
    if path.exists():
        try:
            created_at = json.loads(path.read_text(encoding="utf-8")).get(
                "created_at", created_at
            )
        except (OSError, ValueError, TypeError):
            pass
    payload = {
        "version": 1,
        "session_id": session_id,
        "profile_id": profile_id,
        "auto_generated": _is_auto_session_id(session_id),
        "created_at": created_at,
        "updated_at": time.time(),
        "messages": serialized_messages,
        "plan": state.get("plan"),
        "evaluation": state.get("evaluation"),
        "tool_results": state.get("tool_results", []),
        # Graph state retains typed UUID/date values in its Python-mode dumps.
        # Normalize the usage contract only when crossing the JSON boundary.
        "token_usage": (
            LLMUsage.model_validate(state["token_usage"]).model_dump(mode="json")
            if state.get("token_usage") is not None else None
        ),
        "run_id": state.get("run_id"),
        # Harness repair P3: the task's questions, answers and rounds -- apart from the messages, so compaction keeps it.
        "task_state": state.get("task_state"),
        # Phase 7 (2026-12-01): the dry-run preview /execute acts on, so a resumed session can still execute it (the
        # execution turn plans and evaluates it again before anything runs).
        "preview": state.get("preview"),
    }
    with _session_lock(path):
        _write_json_atomic(path, payload)
    return path


def _session_lock(path: Path):
    """One writer at a time per session file (phase 7: the CLI and the desktop app could both write it)."""
    from .memory.storage import _exclusive_file_lock

    return _exclusive_file_lock(path.with_name(path.name + ".lock"))


def load_session(
    session_id: str,
    *,
    include_usage: bool = False,
) -> tuple[list, dict | None] | tuple[list, dict | None, dict | None]:
    payload = load_session_payload(session_id)
    messages = []
    for item in payload.get("messages", []):
        cls = AIMessage if item.get("role") == "assistant" else HumanMessage
        messages.append(cls(content=item.get("content", "")))
    plan = payload.get("plan")
    if include_usage:
        return messages, plan, payload.get("token_usage")
    return messages, plan


def save_task_state(session_id: str, task_state: dict | None) -> None:
    """Harness repair P3 (a): a round counted without a graph turn changes only the saved task state."""
    path = _session_path(session_id)
    if not path.exists():
        return
    with _session_lock(path):  # phase 7: read, change and write under the session's lock
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload.update(task_state=task_state, updated_at=time.time())
        _write_json_atomic(path, payload)


def load_session_payload(session_id: str) -> dict:
    """Load the complete versioned checkpoint for CLI lifecycle decisions."""
    path = _session_path(session_id)
    if not path.exists():
        raise FileNotFoundError(f"Session not found: {session_id} ({path})")
    return json.loads(path.read_text(encoding="utf-8"))
