"""PCA, t-SNE or UMAP from the request's own words (2026-11-30, user: the agent should run these on any table).

The lean decider picks the step (DIMENSION-REDUCTION); code reads the rest from the words, as for SNAIL and SPONGE:
the method named (PCA when none is), how many components, t-SNE's perplexity, UMAP's neighbours, which axis holds the
samples, feature scaling, the seed, a groups file to colour the plot by, the output file and the table itself (a
labelled path, else the one path left once the others are taken). A request naming several methods is asked which
one, since one plan runs one method.

Colouring (2026-12-06, user: "tSNE、PCA、Umap 選不同欄位標記（Discrete、Continuous -> z score）"): the columns named after
"colour by" / "依 ... 上色", a type stated for a column ("stage as discrete", "age (continuous)", "age 為連續"), and the
metadata table (a file labelled metadata / annotation / sample sheet, else the file the colouring names). A type is only
taken when the words tie it to a column (or there is one column and one type word); otherwise it is detected from the
values when the step runs.
"""

from __future__ import annotations

import re

from .contracts import TaskDecision
from .contracts.decisions import RequestedOutcome
from .data.dimension_reduction import METHOD_LABELS, split_color_by

__all__ = ["METHOD_WORDS", "build_dimred_decision", "color_line", "color_plan_lines", "metadata_file_evidence", "color_request", "color_wished", "methods_named", "read_settings",
           "request_paths"]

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
    colored = split_color_by(color_request(task).get("color_by", ""))
    for part in _clauses(task):
        if _COLOR_WORDS.search(part) or any(re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", part)
                                            for name in colored):
            continue  # "colour by age as a z-score" colours the points; it scales nothing
        if re.search(r"\b(?:scale[ds]?|scaling|standardi[sz]e[ds]?|unit variance|z[- ]?scores?)\b", part, re.I):
            out["scale_data"] = not _NEGATION.search(part)
    return out


_COLOR_WORDS = re.compile(r"\bcolou?r|上色|著色|標記|標色|染色", re.I)
_COLOR_LEAD = re.compile(
    r"\b(?:colou?r(?:ed|ing|s)?(?:[- ]cod(?:e|ed|ing))?|label(?:l?ed|l?ing)?|mark(?:ed|ing)?|shad(?:e|ed|ing))\s+"
    r"(?:(?:the|each|all)\s+)?(?:(?:points?|samples?|dots?|plots?|it|them)\s+)?(?:by|according\s+to)\s+"
    r"(?:(?:the|each|every)\s+)?(?:(?:metadata\s+|annotation\s+)?(?:columns?|fields?|variables?)\s+)?", re.I)
_ZH_LEAD = re.compile(r"(?:依|按|用|以|根據|依照|按照)\s*(?:不同\s*)?(?:的\s*)?")
_ZH_TAIL = re.compile(r"\s*(?:欄位|欄|column)?\s*(?:來|去)?\s*(?:分別\s*)?(?:上色|著色|標記|標色|染色)")
_NAME = re.compile(r"\"([^\"\n]+)\"|'([^'\n]+)'|`([^`\n]+)`|([A-Za-z_](?:[\w.-]*\w)?)")
_SEP = re.compile(r"\s*(?:,\s*(?:and\s+)?|\band\b|&|/|、|和|與|跟|及)\s*", re.I)
_TYPE = re.compile(r"\b(?:discrete|categorical|categor(?:y|ies)|continuous|numeric(?:al)?|z[- ]?scor(?:e|es|ed))\b"
                   r"|離散|類別|分類|連續", re.I)
_TYPE_AFTER = re.compile(r"\s*(?:\(\s*|:\s*|\s+(?:as|is|=)\s+(?:a\s+|an\s+)?|\s*(?:為|是|當作?|視為)\s*)("
                         + _TYPE.pattern + r")\s*\)?", re.I)
_NOT_COLUMN = {"the", "a", "an", "column", "columns", "metadata", "annotation", "annotations", "file", "table", "default",
               "colour", "color", "its", "their", "value", "values", "from", "in", "using", "with", "type", "it", "them"}
_GROUPS_FILE_WORDS = {"group", "groups", "label", "labels"}


def _kind(word: str) -> str:
    return "continuous" if re.match(r"continuous|numeric|z|連續", word, re.I) else "discrete"


def _names_at(task: str, start: int) -> list[tuple[str, str | None]]:
    """[(column, stated type or None)] read from `start`: names joined by commas / and, each maybe with a type."""
    from .routing.path_tokens import is_path_token

    found: list[tuple[str, str | None]] = []
    position = start
    while (hit := _NAME.match(task, position)):
        name = next(group for group in hit.groups() if group is not None).strip()
        bare = hit.group(4) is not None
        after = task[hit.end():]
        if bare and (name.casefold() in _NOT_COLUMN or is_path_token(name) or _TYPE.fullmatch(name)):
            break
        if bare and name.casefold() in _GROUPS_FILE_WORDS and re.match(r"\s+(?:file\s+)?\S*[/.]\S", after):
            break  # "coloured by groups data/g.tsv": the groups file, not a column
        position = hit.end()
        kind = None
        if (typed := _TYPE_AFTER.match(task, position)):
            kind, position = _kind(typed.group(1)), typed.end()
        found.append((name, kind))
        if not (sep := _SEP.match(task, position)):
            break
        position = sep.end()
    return found


def color_wished(task: str) -> bool:
    """The words ask to colour or mark the points but name no column to colour by ("選不同欄位標記")."""
    return bool(re.search(r"\bcolou?r(?:ed|ing)?\s+(?:the\s+)?(?:points?\s+|samples?\s+)?by\b|欄位\s*(?:來)?\s*(?:上色|"
                          r"著色|標記)|(?:上色|著色|標記)", task, re.I)) and not color_request(task)


def color_request(task: str) -> dict:
    """color_by ("stage,age") and color_type ("stage=discrete") as the words state them; {} when they colour nothing."""
    columns: dict[str, str | None] = {}
    starts = [hit.end() for hit in _COLOR_LEAD.finditer(task)] + [hit.end() for hit in _ZH_LEAD.finditer(task)]
    for start in starts:
        names = _names_at(task, start)
        if start in [hit.end() for hit in _ZH_LEAD.finditer(task)]:  # Chinese: only when 上色 / 標記 follows
            end = start
            for name, _ in names:
                end = task.find(name, end) + len(name)
            if not names or not _ZH_TAIL.match(task, end):
                continue
        for name, kind in names:
            if kind or name not in columns:
                columns[name] = kind or columns.get(name)
    if not columns:
        return {}
    for name in columns:  # "treat stage as discrete", "age is continuous", "age 為連續" anywhere in the request
        said = re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])" + _TYPE_AFTER.pattern, task, re.I)
        if said and columns[name] is None:
            columns[name] = _kind(said.group(1))
    kinds = {_kind(word) for word in _TYPE.findall(task)}
    if len(columns) == 1 and len(kinds) == 1 and next(iter(columns.values())) is None:
        columns = {name: next(iter(kinds)) for name in columns}  # one column, one type word
    out = {"color_by": ",".join(columns)}
    if stated := [f"{name}={kind}" for name, kind in columns.items() if kind]:
        out["color_type"] = ",".join(stated)
    return out


AUTO_TYPE = ("type read from the values: text or a few repeated whole numbers are discrete (a colour per category, "
             "with a legend), other numbers continuous (z-scored, with a colour bar)")


def color_kinds_text(color_by: str, color_type: str | None) -> str:
    """"stage (discrete, from your request), age (type read from the values: ...)"."""
    from .data.dimension_reduction import parse_color_type

    columns = split_color_by(color_by)
    kinds, _ = parse_color_type(color_type or "auto", columns)
    return ", ".join(f"{name} (" + (f"{kinds[name]}" + (", drawn as a z-score with a colour bar" if kinds[name] ==
                                                        "continuous" else ", a colour per category with a legend")
                                    + ", from your request" if kinds[name] != "auto" else AUTO_TYPE) + ")"
                     for name in columns)


def color_line(task: str) -> str | None:
    """The plan note's colouring part: what the words colour by, or that they ask to colour but name no column."""
    color, paths = color_request(task), request_paths(task)
    if color:
        table = paths.get("metadata_file")
        return (f"colour by {color_kinds_text(color['color_by'], color.get('color_type'))}, one plot per column; "
                + (f"metadata table {table} (from your request)" if table else
                   "metadata table: not named -- give the table with a sample-id column and these columns"))
    if color_wished(task) and "groups_file" not in paths:
        return ("colour: your request asks to colour the points but names no column -- name the metadata column(s) "
                "and the metadata table (one plot per column; say discrete or continuous to set the type)")
    return None


def metadata_file_evidence(decision: TaskDecision) -> list:
    """Colouring by a column asked for without the metadata table: the table is asked for."""
    from .contracts import InputEvidence

    if decision.action != "reduce_dimensions" or not decision.color_by or decision.metadata_file:
        return []
    return [InputEvidence(field="metadata_file", status="missing", reason=(
        f"Colouring by {', '.join(split_color_by(decision.color_by))} needs a metadata table: a tab-separated or CSV "
        "file with a header, one column of sample ids matching the table's samples and a column for each name. "
        "Each column gets its own plot."))]


def color_plan_lines(decision: dict) -> list[str]:
    """The plan's Colouring section: the columns with their types, and how missing points are drawn."""
    lines = [f"- Colour by: {color_kinds_text(decision.get('color_by') or '', decision.get('color_type'))}",
             "- One plot per column. Points the metadata table lacks, or that have no value in a column, are kept, "
             "drawn grey and listed; none is dropped."]
    if not decision.get("metadata_file"):
        lines.append("- Metadata table: not given -- needed: a table with a sample-id column and these columns "
                     "(metadata_file)")
    return lines


def _labelled(task: str, words: str) -> str | None:
    found = re.search(words + r"[^/~\n]{0,40}?\s((?:/|\./|\.\./|~)\S+|\S+\.(?:tsv|txt|csv|tab))", task, re.I)
    return found.group(1).rstrip(_TRAILING) if found else None


def request_paths(task: str) -> dict[str, str]:
    """groups_file, metadata_file and output_file when labelled, and the one path left as table_file. A labelled
    metadata table is the groups file when the request colours by no column (as before 2026-12-06); when it does, the
    file the colouring names is the metadata table."""
    from .routing.path_tokens import is_path_token

    paths: dict[str, str] = {}
    if (metadata := _labelled(task, r"\b(?:meta[- ]?data|annotations?|sample[- ]?(?:sheet|info(?:rmation)?|table)|"
                                    r"phenotypes?|clinical)\b")) and is_path_token(metadata):
        paths["metadata_file"] = metadata
    if (groups := _labelled(task, r"\b(?:groups?|labels?|colou?r(?:ed|s)?\s+(?:by|with))\b")) and \
            is_path_token(groups) and groups != paths.get("metadata_file"):
        paths["groups_file"] = groups
    if color_request(task):
        if "metadata_file" not in paths and "groups_file" in paths:
            paths["metadata_file"] = paths.pop("groups_file")
    elif "metadata_file" in paths and "groups_file" not in paths:
        paths["groups_file"] = paths.pop("metadata_file")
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
    settings = {**request_paths(task), **color_request(task), **read_settings(task), **(held or {})}
    method = settings.pop("reduction_method", None) or (named[0] if len(named) == 1 else "pca")
    label = METHOD_LABELS[method]
    return TaskDecision(
        **settings,
        action="reduce_dimensions", in_scope=True, should_execute=True, intent_type="run_analysis", confidence=1.0,
        reason=f"Run {label} on the table." + ("" if named else " PCA is the default; t-SNE and UMAP are also "
                                                               "available."),
        requested_outcome=RequestedOutcome(operation="analyze", artifact_type="unknown",
                                           granularity="not_applicable"),
        capability_match_status="exact", match_basis="semantic", matched_actions=["reduce_dimensions"],
        reduction_method=method,
    )
