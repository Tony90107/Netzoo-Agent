"""The research ledger: what a profile's earlier runs established about its data (architecture repair phase 7.5).

Before, nothing was remembered across tasks at the project level: SPONGE asked the organism every time, and a later
step found the earlier step's output only through the chain's typed state. The ledger keeps, under
`.netzoo/ledger/<profile>/`:

- `runs.jsonl`: one line per executed step, pointing to its run manifest (phase 6.1);
- `datasets.json`: per file, keyed by its sha256 -- its paths, size, which steps read or wrote it, and the organism the
  user stated in the request a run answered (the word and the user's own clause, with the date).

What the ledger holds is data the user gave or code read; it never makes a file "provided", never grants a run, and a
file whose content changed is a new key. It is read only when NETZOO_MEMORY is on. The only rule that reads it is R3:
an organism the user stated for a file the request names is not asked again (the plan says where it came from).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["LEDGER_ROOT", "known_organism", "record_run"]

LEDGER_ROOT = Path(__file__).resolve().parents[3] / ".netzoo" / "ledger"
# An organism the user names outright -- never inferred from "patients", "donors" or a genome build.
_ORGANISM = re.compile(r"\b(human|homo sapiens|mouse|mice|mus musculus|rat|rattus norvegicus|zebrafish)\b", re.I)
_CANONICAL = {"homo sapiens": "human", "mice": "mouse", "mus musculus": "mouse", "rattus norvegicus": "rat"}
_PATH = re.compile(r"(?:~|\.{1,2})?/?(?:[\w.-]+/)+[\w.-]+\.(?:tsv|tab|txt|csv|gz|mtx|npy|gmt)\b")


def _root(profile_id: str) -> Path:
    from .storage import _safe_memory_id

    return LEDGER_ROOT / _safe_memory_id(profile_id)


def _stated_organism(request: str) -> dict | None:
    """The organism the request names and the user's clause naming it, or None (two different ones: None)."""
    found = {}
    for clause in re.split(r"(?<=[.;!?])\s+|\n", request or ""):
        for match in _ORGANISM.finditer(clause):
            value = _CANONICAL.get(match.group(1).casefold(), match.group(1).casefold())
            found.setdefault(value, clause.strip()[:300])
    if len(found) != 1:
        return None
    value, quote = next(iter(found.items()))
    return {"value": value, "quote": quote, "stated_utc": datetime.now(timezone.utc).date().isoformat()}


def record_run(profile_id: str, manifest_path: str, request: str) -> None:
    """Add one executed step: its manifest line, and its input and output files' records."""
    from .storage import _exclusive_file_lock

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    root = _root(profile_id)
    root.mkdir(parents=True, exist_ok=True)
    organism = _stated_organism(request)
    with _exclusive_file_lock(root / ".lock"):
        with (root / "runs.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"manifest": manifest_path, "action": manifest.get("action"),
                                     "finished_utc": manifest.get("finished_utc"),
                                     "outputs": [item.get("path") for item in manifest.get("outputs") or []]}) + "\n")
        path = root / "datasets.json"
        datasets = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        files = [(item, "read_by") for item in (manifest.get("inputs") or {}).values()]
        files += [(item, "written_by") for item in manifest.get("outputs") or []]
        for item, role in files:
            digest = item.get("sha256")
            if not digest:
                continue
            entry = datasets.setdefault(digest, {"paths": [], "bytes": item.get("bytes"), "read_by": [],
                                                 "written_by": []})
            if item.get("path") not in entry["paths"]:
                entry["paths"].append(item.get("path"))
            if manifest.get("action") not in entry[role]:
                entry[role].append(manifest.get("action"))
            entry["last_seen_utc"] = manifest.get("finished_utc")
            if organism and "organism" not in entry:
                entry["organism"] = organism
        path.write_text(json.dumps(datasets, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def known_organism(profile_id: str, request: str) -> dict | None:
    """The organism recorded for a file the request names (the same content), or None. Read-only."""
    from ..data.paths import _resolve_user_path
    from ..run_manifest import _sha256

    path = _root(profile_id) / "datasets.json"
    if not path.exists():
        return None
    try:
        datasets = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for named in dict.fromkeys(_PATH.findall(request or "")):
        try:
            file = _resolve_user_path(named)
        except (OSError, ValueError):
            continue
        if file.is_file() and (entry := datasets.get(_sha256(file))) and entry.get("organism"):
            return {**entry["organism"], "file": named}
    return None
