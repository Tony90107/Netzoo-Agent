"""The settings a request states, read by code (2026-11-28).

App live 2026-11-27: "Settings: n_permutations=200, max_pathway_size=200, n_cores=8." came back from the lean call with
`settings: []`, and the approved input confirmation (R18) makes no model call at all, so PORCUPINE ran with its
defaults (24 of 50 pathways tested instead of 50). A setting the user writes out is not a judgment: it is read here,
from the registry's own control names, and joins what the model read.

Read forms, for the controls of the workflows in the plan (integer, number, boolean and choice controls; text
controls only from the typed "WORKFLOW.control=value;" a continuation writes):
- an assignment: ``max_pathway_size=200``, ``PORCUPINE.n_cores: 8``, ``scale_data=false``;
- the control's words followed by a value: ``max pathway size 200``, ``seed of 7``, ``fdr threshold 0.1``;
- a count before a counted control (``n_<things>``): ``500 permutations``, ``8 cores``, ``8 CPU cores``.
A boolean is read only from an assignment (prose like "do not scale" is the model's to read). The latest statement
wins, so a follow-up's value replaces the request's. A setting prefixed with another workflow's name is that one's.
"""

from __future__ import annotations

import re

_NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?"
_TRUTH = {"true": "true", "false": "false", "yes": "true", "no": "false", "on": "true", "off": "false"}
_JOIN = r"\s*(?:=|:|\bof\b|\bto\b|\bis\b|\bat\b)?\s*"
_COUNTED_EXTRA = {"cores": r"(?:cpu\s+)?(?:cores?|threads?|cpus?)"}
_PATH = re.compile(r"[/\\]|\.(?:tsv|txt|csv|gmt|h5|h5ad|npy|json)\b", re.IGNORECASE)


def _action(step: str) -> str | None:
    from workflow_registry import ACTION_DEFINITIONS, workflow_name

    return next((action for action in ACTION_DEFINITIONS if workflow_name(action) == step), None)


def _name_pattern(name: str) -> str:
    words = name.split("_")
    return r"[_\s-]?".join(re.escape(word) for word in words[:-1]) + (r"[_\s-]?" if len(words) > 1 else "") + (
        re.escape(words[-1]) + "s?")


def _value_pattern(control) -> str | None:
    if control.control_type in ("integer", "number"):
        return _NUMBER
    if control.control_type == "boolean":
        return "|".join(_TRUTH)
    if control.control_type == "enum" and control.allowed_values:
        return "|".join(re.escape(str(value)) for value in control.allowed_values)
    return None


def _clean(control, value: str) -> str:
    value = value.strip()
    if control.control_type in ("integer", "number"):
        return value.replace(",", "")
    if control.control_type == "boolean":
        return _TRUTH[value.casefold()]
    if control.control_type == "enum":
        return next((str(item) for item in control.allowed_values if str(item).casefold() == value.casefold()), value)
    return value


def _other_workflow_before(task: str, start: int, own: str, workflows: set[str]) -> bool:
    """The words just before the match name another workflow ("SCORPION.n_cores=8" is not PORCUPINE's)."""
    before = re.search(r"([A-Za-z][A-Za-z-]*)[.:]\s*$", task[max(0, start - 40):start])
    return bool(before and before.group(1).upper() in workflows and before.group(1).upper() != own)


def _found(task: str, control, own: str, workflows: set[str]) -> tuple[int, str, str] | None:
    """(position, quote, value) of the control's latest statement in the task, or None."""
    if control.control_type in ("string", "string_list"):
        # A text setting only from the typed form code writes ("SCORPION.group_by=sample;", 2026-11-29): free text
        # has no edge to read a value up to, so prose stays the model's to read.
        pattern = rf"(?<![A-Za-z0-9_]){re.escape(own)}\.{re.escape(control.name)}=(?P<value>[^;\n]+);"
        hits = [(match.start(), match.group(0).strip(), match.group("value").strip())
                for match in re.finditer(pattern, task)]
        return max(hits) if hits else None
    value = _value_pattern(control)
    if value is None:
        return None
    name = _name_pattern(control.name)
    edge_left, edge_right = r"(?<![A-Za-z0-9_])", r"(?![A-Za-z0-9_])"
    patterns = [rf"{edge_left}(?:{re.escape(own)}\.)?{name}\s*[=:]\s*(?P<value>{value}){edge_right}"]
    if control.control_type != "boolean":
        patterns.append(rf"{edge_left}{name}{_JOIN}(?P<value>{value}){edge_right}")
        if control.name.startswith("n_") and control.control_type == "integer":
            counted = control.name[2:]
            counted = _COUNTED_EXTRA.get(counted, _name_pattern(counted))
            patterns.append(rf"{edge_left}(?P<value>{_NUMBER})\s+{counted}{edge_right}")
    hits = []
    for pattern in patterns:
        for match in re.finditer(pattern, task, flags=re.IGNORECASE):
            if not _other_workflow_before(task, match.start(), own, workflows):
                hits.append((match.start(), match.group(0).strip(), _clean(control, match.group("value"))))
    return max(hits) if hits else None


def read(task: str, steps: list[str]) -> list[dict]:
    """Each setting of the steps' workflows the task states: {"setting": "WORKFLOW.control", "value", "quote"}. A
    control two steps share (n_cores, seed) is read for each of them."""
    from workflow_registry import ACTION_DEFINITIONS, workflow_name

    workflows = {workflow_name(action).upper() for action in ACTION_DEFINITIONS}
    found = []
    for step in dict.fromkeys(steps):
        action = _action(step)
        if action is None:
            continue
        for control in ACTION_DEFINITIONS[action].controls:
            if (hit := _found(task or "", control, step.upper(), workflows)) is not None:
                found.append({"setting": f"{step}.{control.name}", "value": hit[2], "quote": hit[1]})
    return found


def misfiled_boolean(item: dict) -> bool:
    """A model item for a boolean control whose value and quote say neither yes nor no nor name the control.

    Live 2026-12-06: "a KEGG GMT" and "weighted" came back as PORCUPINE.scale_data and were shown as settings "from
    your request". Words that name the control ("do not scale") or a yes/no word still count (`control_boolean_value`;
    `setting_unresolved` asks about those it cannot settle).
    """
    from ..workflow_conditions import conditions_for, control_boolean_value

    workflow, _, control = str(item.get("setting", "")).partition(".")
    limits = conditions_for(workflow) if control else None
    limit = limits.settings.get(control) if limits else None
    if limit is None or limit.control_type != "boolean":
        return False
    value, quote = str(item.get("value", "")), str(item.get("quote", ""))
    return control_boolean_value(limit, value, quote) is None and control_boolean_value(limit, quote, quote) is None


def merged(model_items: list[dict] | None, read_items: list[dict]) -> list[dict]:
    """The model's settings with code's reading of the same words: code's value wins for a setting both read, and a
    model item whose value is a file path (a path read as PORCUPINE.scale_data, live 2026-11-27) or that is a
    misfiled boolean (`misfiled_boolean`, 2026-12-06) is dropped."""
    from ..method_names import UNREGISTERED

    ours = {item["setting"] for item in read_items}
    kept = [item for item in model_items or []
            if item.get("setting") not in ours
            and not (item.get("setting") != UNREGISTERED and _PATH.search(str(item.get("value", ""))))
            and not misfiled_boolean(item)]
    return kept + read_items


def as_assignments(settings: dict[str, object]) -> str:
    """Settings as the assignments `read` reads back (" PORCUPINE.max_pathway_size=200;"), for a typed continuation."""
    def word(value):
        return str(value).lower() if isinstance(value, bool) else str(value)

    return "".join(f" {name}={word(value)};" for name, value in settings.items() if value is not None)
