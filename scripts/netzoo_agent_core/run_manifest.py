"""One reproducibility record per executed workflow step (architecture repair phase 6, 2026-12-01).

Before, PANDA and LIONESS-PANDA wrote no record, SCORPION and PORCUPINE recorded their settings but no input hashes,
and nothing recorded the image, the pinned upstream code or the agent's own commit. Every successful step that writes
files now writes `<action>-<UTC time>.manifest.json` beside its outputs: the command, the settings, every input and
output file with its sha256, the pinned upstream versions the image was built with, the agent's git commit and the
switch values it ran with, and the verdict the run was approved under. It is written by code only; a failed write is
a warning, never a failed run.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["MANIFEST_SCHEMA", "write_run_manifest"]

MANIFEST_SCHEMA = 1
# The upstream code each image pins (Dockerfile ARG/ENV); empty outside the image.
_PINNED = ("NETZOOPY_REF", "PYSNAIL_REF", "SCORPION_REF", "PORCUPINE_REF", "SPONGE_VERSION", "NETZOO_IMAGE_TAG")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _file_record(value: str) -> dict | None:
    from .data.paths import _resolve_user_path

    try:
        path = _resolve_user_path(value)
    except (OSError, ValueError):
        return None
    if path.is_dir():  # a 10x folder: each file's hash, and one over them in name order
        files = sorted(child for child in path.rglob("*") if child.is_file())
        hashes = {str(child.relative_to(path)): _sha256(child) for child in files}
        combined = hashlib.sha256("".join(f"{name}:{digest}\n" for name, digest in hashes.items()).encode())
        return {"path": value, "directory": True, "files": hashes, "sha256": combined.hexdigest(),
                "bytes": sum(child.stat().st_size for child in files)}
    if not path.is_file():
        return {"path": value, "exists": False}
    return {"path": value, "bytes": path.stat().st_size, "sha256": _sha256(path)}


def _software() -> dict[str, str]:
    found = {name: os.environ[name] for name in _PINNED if os.environ.get(name)}
    try:
        from importlib.metadata import PackageNotFoundError, version

        for package in ("netZooPy", "pysnail", "netzoopy-sponge", "pandas", "numpy"):
            try:
                found[package] = version(package)
            except PackageNotFoundError:
                continue
    except ImportError:  # pragma: no cover - importlib.metadata is standard library
        pass
    found["python"] = platform.python_version()
    return found


def _settings(decision, action: str) -> tuple[dict, list[str]]:
    """The step's settings as the run used them -- the registry's controls and executor defaults for `action`, the
    request's value where it gave one, else the default -- and the names that took the default."""
    from workflow_registry import ACTION_DEFINITIONS

    from .settings import INPUT_ROLE_FIELDS, OUTPUT_ROLE_FIELDS

    definition = ACTION_DEFINITIONS.get(action)
    if definition is None:
        return {}, []
    defaults = dict(getattr(definition, "executor_defaults", None) or {})
    names = [name for name in dict.fromkeys([*(control.name for control in definition.controls), *defaults])
             if name not in INPUT_ROLE_FIELDS | OUTPUT_ROLE_FIELDS]
    values = decision.model_dump(mode="json")
    settings, defaulted = {}, []
    for name in names:
        if values.get(name) is not None:
            settings[name] = values[name]
        elif defaults.get(name) not in (None, ""):
            settings[name] = defaults[name]
            defaulted.append(name)
    return settings, defaulted


def _next_path(directory: Path, action: str, stamp: str) -> Path:
    path = directory / f"{action}-{stamp}.manifest.json"
    index = 2
    while path.exists():
        path = directory / f"{action}-{stamp}-{index}.manifest.json"
        index += 1
    return path


def write_run_manifest(decision, *, action: str, raw_output: str, status: str, artifacts: list[str],
                       directory: Path, started_at: datetime | None = None) -> str:
    """Write the record and return its path."""
    from .session_outputs import session_output_dir
    from .settings import INPUT_ROLE_FIELDS
    from .switches import code_version, snapshot, snapshot_sha256

    finished = datetime.now(timezone.utc)
    started = (started_at or finished).astimezone(timezone.utc)
    command = re.search(r"^Command:\s*`(.+?)`\s*$", raw_output, re.MULTILINE)
    inputs = {}
    for name in sorted(INPUT_ROLE_FIELDS):
        value = getattr(decision, name, None)
        if isinstance(value, str) and value and (record := _file_record(value)) is not None:
            inputs[name] = record
    outputs = [record for value in dict.fromkeys(artifacts) if (record := _file_record(value)) is not None]
    verdict = decision.run_verdict
    session = session_output_dir()
    settings, defaulted = _settings(decision, action)
    record = {
        "schema": MANIFEST_SCHEMA,
        "action": action,
        "status": status,
        "started_utc": started.isoformat(timespec="seconds"),
        "finished_utc": finished.isoformat(timespec="seconds"),
        "session": session.rsplit("/", 1)[-1] if session else None,
        "command": command.group(1) if command else None,
        "settings": settings,
        "settings_defaulted": defaulted,
        "inputs": inputs,
        "outputs": outputs,
        "software": _software(),
        "agent": {**code_version(), "switches_sha256": snapshot_sha256(), "switches": snapshot()},
        "approved_under": None if verdict is None else {"verdict": verdict.verdict, "action": verdict.action,
                                                        "request_sha256": verdict.request_sha256},
    }
    directory.mkdir(parents=True, exist_ok=True)
    path = _next_path(directory, action, finished.strftime("%Y-%m-%dT%H-%M-%SZ"))
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(path)
