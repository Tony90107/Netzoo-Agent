"""Explain a multi-candidate tie by what separates the candidates (Log 261).

The spec sheet listed every registered field of every candidate, with the
same mathematical note repeated for each method that shares a tag. A reader
needs three things instead: which kinds of result are on the table, what
makes each method different, and what it needs. Everything here comes from
the registry; nothing is keyed to a request's wording.
"""

from __future__ import annotations

from collections import Counter

from workflow_registry import OUTPUT_CAPABILITIES

from ..settings import INPUT_ROLE_FIELDS
from .extraction import INPUT_LABELS
from .method_philosophy import method_philosophies_for

_REGISTRY_TAGS = Counter(tag for cap in OUTPUT_CAPABILITIES.values() for tag in cap.selection_tags)


def _inputs(spec) -> str:
    labels = [INPUT_LABELS.get(f, f.replace("_", " ")) for f in spec.required_inputs if f in INPUT_ROLE_FIELDS]
    for group in spec.required_input_groups:
        options = [INPUT_LABELS.get(f, f.replace("_", " ")) for f in group if f in INPUT_ROLE_FIELDS]
        if options:
            labels.append("either " + " or ".join(options))
    if not labels:
        return ""
    return "Needs " + (", ".join(labels[:-1]) + " and " + labels[-1] if len(labels) > 1 else labels[0]) + "."


def _distinguishing_note(capability, shared: Counter, *, full: bool, said=frozenset()) -> str:
    """The note for the method's least-shared tag here, then registry-wide."""
    tags = [tag for tag in capability.selection_tags if method_philosophies_for([tag]) and tag not in said]
    if not tags:
        return ""
    tag = min(tags, key=lambda item: (shared[item], _REGISTRY_TAGS[item], item))
    note = method_philosophies_for([tag])[0]
    return note if full else note.split(". ", 1)[0].rstrip(".") + "."


