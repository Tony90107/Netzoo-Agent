"""PCA, t-SNE or UMAP from the request's own words (2026-11-30, user: the agent should run these on any table).

The lean decider picks the step (DIMENSION-REDUCTION); code reads the rest from the words, as for SNAIL and SPONGE:
the method named (PCA when none is), how many components, t-SNE's perplexity, UMAP's neighbours, which axis holds the
samples, feature scaling, the seed, a groups file to colour the plot by, the output file and the table itself (a
labelled path, else the one path left once the others are taken). A request naming several methods is asked which
one, since one plan runs one method.
"""

from __future__ import annotations

import re

from .contracts import TaskDecision
from .contracts.decisions import RequestedOutcome
from .data.dimension_reduction import METHOD_LABELS

__all__ = ["METHOD_WORDS", "build_dimred_decision", "methods_named", "read_settings", "request_paths"]

STEP = "DIMENSION-REDUCTION"
METHOD_WORDS = {
    "pca": re.compile(r"(?<![A-Za-z0-9])PCA(?![A-Za-z0-9])|principal[- ]component|主成分", re.I),
    "tsne": re.compile(r"(?<![A-Za-z0-9])t[- _]?SNE(?![A-Za-z0-9])", re.I),
    "umap": re.compile(r"(?<![A-Za-z0-9])UMAP(?![A-Za-z0-9])", re.I),
}
_NEGATION = re.compile(r"\b(?:no|not|without|instead of|rather than)\b|不要|不用", re.I)
_CLAUSE = re.compile(r"[.;!?\n。；！？]|,\s|，")
_TRAILING = ".,;:!?)]}\"'"
_PATH = re.compile(r"[^\s\"'`()\[\]{}<>，。；：、「」（）]+")
_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}


def _clauses(task: str) -> list[str]:
    return [part for part in _CLAUSE.split(task) if part.strip()]


def methods_named(task: str) -> list[str]:
    """The methods the request names, in their order, outside clauses that negate them ("UMAP, not t-SNE")."""
    found: dict[str, int] = {}
    for part in _clauses(task):
        for method, words in METHOD_WORDS.items():
            if (hit := words.search(part)) and method not in found:
                before = part[:hit.start()]
                if not _NEGATION.search(before[-25:]):
                    found[method] = len(found) + task.find(part)
    return sorted(found, key=found.get)


def _number(text: str) -> int | None:
    return int(text) if text.isdigit() else _NUMBER_WORDS.get(text.casefold())


def read_settings(task: str) -> dict:
    """The settings the words state, as decision fields (only what is stated)."""
    out: dict = {}
    if found := re.search(r"\b(\d{1,2}|two|three|four|five|ten)\s+(?:principal\s+)?(?:components?|dimensions?|PCs|"
                          r"axes)\b|\bn_components\s*=\s*(\d{1,2})\b", task, re.I):
        value = _number(found.group(1) or found.group(2))
        if value:
            out["n_components"] = value
    elif found := re.search(r"(?<![A-Za-z0-9])([23])[- ]?D(?![A-Za-z0-9])|\b(two|three)[- ]dimensional\b", task, re.I):
        out["n_components"] = int(found.group(1)) if found.group(1) else _NUMBER_WORDS[found.group(2).casefold()]
    if found := re.search(r"\bperplexity\s*(?:of|=|:|to)?\s*(\d+(?:\.\d+)?)", task, re.I):
        out["perplexity"] = float(found.group(1))
    if found := re.search(r"\bn_neighbou?rs\s*=\s*(\d+)|\b(\d+)\s+(?:nearest\s+)?neighbou?rs\b", task, re.I):
        out["n_neighbors"] = int(found.group(1) or found.group(2))
    if found := re.search(r"\bseed\s*(?:of|=|:)?\s*(\d+)", task, re.I):
        out["seed"] = int(found.group(1))
    if re.search(r"\b(?:samples?|cells?|patients?)\s+(?:are|as|in)\s+(?:the\s+)?rows\b|\brows\s+are\s+(?:the\s+)?"
                 r"(?:samples?|cells?|patients?)\b|\beach\s+row\s+is\s+(?:a|one)\s+(?:sample|cell|patient)\b", task, re.I):
        out["observations"] = "rows"
    elif re.search(r"\b(?:samples?|cells?|patients?)\s+(?:are|as|in)\s+(?:the\s+)?columns\b|\bcolumns\s+are\s+(?:the\s+)?"
                   r"(?:samples?|cells?|patients?)\b|\beach\s+column\s+is\s+(?:a|one)\s+(?:sample|cell|patient)\b",
                   task, re.I):
        out["observations"] = "columns"
    for part in _clauses(task):
        if re.search(r"\b(?:scale[ds]?|scaling|standardi[sz]e[ds]?|unit variance|z[- ]?scores?)\b", part, re.I):
            out["scale_data"] = not _NEGATION.search(part)
    return out


def _labelled(task: str, words: str) -> str | None:
    found = re.search(words + r"[^/~\n]{0,40}?\s((?:/|\./|\.\./|~)\S+|\S+\.(?:tsv|txt|csv|tab))", task, re.I)
    return found.group(1).rstrip(_TRAILING) if found else None


def request_paths(task: str) -> dict[str, str]:
    """groups_file and output_file when labelled, and the one path left as table_file."""
    from .routing.path_tokens import is_path_token

    paths: dict[str, str] = {}
    if (groups := _labelled(task, r"\b(?:groups?|labels?|colou?r(?:ed|s)?\s+(?:by|with)|annotations?)\b")) and \
            is_path_token(groups):
        paths["groups_file"] = groups
    if (found := re.search(r"\b(?:write|save|store|output)\b[^/~.]{0,40}?\b(?:to|as|in|at|into)\s+(\S+)", task, re.I)) \
            and is_path_token(found.group(1).rstrip(_TRAILING)):
        paths["output_file"] = found.group(1).rstrip(_TRAILING)
    taken = set(paths.values())
    rest = list(dict.fromkeys(chunk.rstrip(_TRAILING) for chunk in _PATH.findall(task)
                              if is_path_token(chunk.rstrip(_TRAILING)) and chunk.rstrip(_TRAILING) not in taken
                              and not chunk.rstrip(_TRAILING).endswith("/")))
    rest = [chunk for chunk in rest if not re.match(r"[A-Z][A-Z-]*\.[a-z_]+=", chunk)]  # a chain's typed option
    if len(rest) == 1:
        paths["table_file"] = rest[0]
    return paths


def build_dimred_decision(task: str, held: dict | None = None) -> TaskDecision:
    """reduce_dimensions for this request; `held` holds options a chain carried ("reduction_method": "umap")."""
    named = methods_named(task)
    settings = {**read_settings(task), **(held or {})}
    method = settings.pop("reduction_method", None) or (named[0] if len(named) == 1 else "pca")
    label = METHOD_LABELS[method]
    return TaskDecision(
        **request_paths(task), **settings,
        action="reduce_dimensions", in_scope=True, should_execute=True, intent_type="run_analysis", confidence=1.0,
        reason=f"Run {label} on the table." + ("" if named else " PCA is the default; t-SNE and UMAP are also "
                                                               "available."),
        requested_outcome=RequestedOutcome(operation="analyze", artifact_type="unknown",
                                           granularity="not_applicable"),
        capability_match_status="exact", match_basis="semantic", matched_actions=["reduce_dimensions"],
        reduction_method=method,
    )
