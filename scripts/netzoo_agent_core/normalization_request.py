"""A request to normalize expression -- SNAIL (PySNAIL), RLE (DESeq2), TMM (edgeR), quantile or FPKM -- read before
workflow matching. One method runs per step; a request naming two methods is left to routing.

The semantic interpreter reads results the registry's workflows produce; normalization produces none, so a plain
"Normalize my counts with SNAIL" reads as "no registered result" and the goal is asked (live 2026-11-04). Like the
STRING download, this preparation step is taken from the request's own words: the method or the act named, and a
command rather than a question.

"Normalize ... and then run PANDA" names one workflow that reads an expression matrix: the normalization is planned
now and the workflow is recorded as `then_action`, planned on a later turn with the normalized matrix (no step runs
unconfirmed, and the two are never run as one). Any other workflow named alongside is left to routing.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .contracts import InputEvidence, RequestedOutcome, TaskDecision
from .contracts.normalization import NeedReading, NormalizationChoice, log_transform_value
from .data.normalization import METHOD_LABELS, raw_count_signal
from .interpretation.extraction import _task_path
from .log_request import AUTO_LOG_NEXT, log_request
from workflow_registry import ACTION_DEFINITIONS

from .method_names import LIONESS_FAMILY, bare_lioness, registered_workflows
from .routing.path_tokens import is_path_token
from .settings import INPUT_ROLE_FIELDS

if TYPE_CHECKING:
    pass

__all__ = [
    "CHAINABLE_ACTIONS", "NEED_METHODS", "build_normalization_decision", "chained_action", "decision_from_needs",
    "method_named", "methods_for_needs", "named_methods", "verified_needs", "METHOD_OPTION_LINES", "method_choice_evidence",
    "normalize_first_request", "with_raw_count_note", "SMOOTH_QUANTILE_NOTE", "log_transform_named",
    "log_transform_value", "with_log_choice", "AUTO_LOG_NEXT", "log_option_request", "unlogged_normalized_input",
    "unlogged_input_line", "redo_with_log_request", "batch_requested", "batch_file_evidence",
]

_METHOD_WORDS = {
    "snail": r"(?<![A-Za-z0-9])(?:py)?snail(?![A-Za-z0-9])|qsmooth|smooth[- _]?quantile",
    "rle": r"(?<![A-Za-z0-9])rle(?![A-Za-z0-9])|deseq2?|median[- _]of[- _]ratios?",
    "tmm": r"(?<![A-Za-z0-9])tmm(?![A-Za-z0-9])|edger",
    "quantile": r"(?<!smooth )(?<!smooth-)(?<!smooth_)quantile[- _]normali[sz]|preprocess[- _]?core|normalize\.quantiles",
    "fpkm": r"(?<![A-Za-z0-9])[fr]pkm(?![A-Za-z0-9])",
}
_METHODS = {method: re.compile(words, re.I) for method, words in _METHOD_WORDS.items()}
_NEGATED = re.compile(
    r"\b(?:do\s*n[o']t|don't|never|without|no|skip|not)\s+(?:\w+\s+){0,2}"
    r"(?:normali[sz]|snail|qsmooth|rle\b|tmm\b|[fr]pkm\b|deseq|edger|quantile)"
    r"|(?:不要|不用|不需要|別|勿).{0,6}(?:標準化|正規化|常態化|snail)",
    re.I,
)
_COMMAND = re.compile(
    r"(?:^|[.;!\n]\s*|\b(?:please|pls|can you|could you)\s+)"
    r"(?:normali[sz]e|run|apply|use|perform|do|compute|calculate|convert|make|correct|adjust|rescale|scale)\b"
    r"|請|幫我|做",
    re.I,
)
_SEQUENCE = re.compile(r"\b(?:then|after(?:wards)?|before|first|followed by)\b|之後|然後|再", re.I)
_TRAILING = ".,;:!?)]}\"'"  # sentence and bracket marks after a path, never part of it
_PATH_CHUNK = re.compile(r"[^\s\"'`()\[\]{}<>，。；：、「」（）]+")


# Workflows that read the expression matrix a normalization writes. BONOBO is left out: it needs log-transformed,
# centered values, and every method here writes count-scale (or CPM) values.
CHAINABLE_ACTIONS = frozenset(
    action for action in registered_workflows().values()
    if action != "run_bonobo" and "expression_file" in {
        *ACTION_DEFINITIONS[action].required_inputs, *ACTION_DEFINITIONS[action].optional_inputs,
        *(field for group in ACTION_DEFINITIONS[action].required_input_groups for field in group),
    }
)
# The act of normalizing, not a description of data already normalized ("my SNAIL-normalized counts").
_NORMALIZE_ACT = re.compile(
    r"\bnormali[sz](?:e|ing)\b|\b(?:run|apply|use|with)\s+(?:the\s+)?(?:py)?(?:snail|qsmooth|smooth[- _]?quantile|rle|tmm|[fr]pkm|deseq2?|edger)\b"
    r"|(?:先|請|幫我).{0,10}(?:標準化|正規化|常態化)",
    re.I,
)

# A question about doing the one normalization it names ("which tool does smooth quantile normalization?", "how do I
# run qsmooth on my counts?", or the bare "smooth quantile normalization"): 4 of 6 went to workflow matching and got
# the list of network results, with no word of normalization (live 2026-11-12). Like a "which tool" question about
# a network, it is answered with the method's plan; nothing runs before the matrix is given and the plan confirmed.
_DOING = re.compile(r"normali[sz]|\b(?:run|apply|use|do|perform|get)\b|\b(?:tool|method|workflow)s?\b", re.I)
# ... but not a question about the method itself: what it is, how it works, or how it compares.
_ABOUT_METHOD = re.compile(
    r"^\s*what(?:'s|\s+is|\s+are|\s+does)\s+(?:an?\s+|the\s+)?(?:py)?(?:snail|qsmooth|smooth[- _]?quantile|quantile"
    r"|rle|tmm|[fr]pkm|deseq2?|edger)\b"
    r"|\bhow\s+does\b|\bwhy\b|\bexplain\b|\bdifferen(?:ce|t)\b|\bcompar|\bversus\b|\bvs\.?\s|\bbetter\b|\bmean(?:s|ing)?\b",
    re.I,
)


def _asks_named_method(task: str) -> bool:
    return len(named_methods(task)) == 1 and bool(_DOING.search(task)) and not _ABOUT_METHOD.search(task)


def _named_workflows(task: str) -> list[str]:
    """The workflows the request names, longest name first ("LIONESS-PANDA" is not also "PANDA")."""
    workflows = registered_workflows()
    spans: list[tuple[int, int, str]] = []
    for name in sorted([*workflows, LIONESS_FAMILY], key=len, reverse=True):
        for found in re.finditer(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", task, re.I):
            if not any(start <= found.start() and found.end() <= end for start, end, _ in spans):
                spans.append((found.start(), found.end(), name))
    return list(dict.fromkeys(workflows.get(bare_lioness(task) if name == LIONESS_FAMILY else name, name) for _, _, name in spans))


def chained_action(task: str, *, normalizing_read: bool = False) -> str | None:
    """The one workflow a "normalize, then run it" request names, when it reads a normalized expression matrix.

    The act of normalizing is in the words, or (`normalizing_read`) the need reader read the request as one.
    """
    named = _named_workflows(task)
    if len(named) != 1 or named[0] not in CHAINABLE_ACTIONS or not (normalizing_read or _NORMALIZE_ACT.search(task)):
        return None
    return named[0]


def named_methods(task: str) -> list[str]:
    """The normalization methods the request names (SNAIL when it names none)."""
    return [method for method, words in _METHODS.items() if words.search(task)]


def _not_a_matrix(chunk: str) -> bool:
    """A folder, or a file whose name says it is a GMT, motif or PPI input, is never the matrix (2026-11-27: "yes, use
    the files in data/porcupine-demo-ov" bound the folder itself as the expression file)."""
    from .data.paths import _resolve_user_path

    try:
        if _resolve_user_path(chunk).is_dir():
            return True
    except (OSError, RuntimeError, ValueError):
        pass
    name = chunk.rsplit("/", 1)[-1].casefold()
    return name.endswith(".gmt") or any(word in name for word in ("motif", "ppi", "pathway"))


def _request_paths(task: str) -> dict[str, str]:
    """The request's own file roles: labelled groups and output, and the one remaining path as the matrix.

    "Normalize the counts in /data/counts.tsv" labels its matrix "counts", which is no expression alias for the
    other workflows; here, with the groups file and the output taken out, a single path left can only be the matrix.
    """
    paths: dict[str, str] = {}
    for field in ("groups_file", "gene_lengths_file", "batch_file", "output_file", "expression_file"):
        if value := _task_path(task, field):
            paths[field] = value.rstrip(_TRAILING)
    if "groups_file" not in paths and (
        found := re.search(r"\b(?:groups?|tissues?|conditions?)\b[^/~\n]{0,40}?\s((?:/|\./|\.\./|~)\S+|\S+\.(?:tsv|txt|csv|tab))", task, re.I)
    ) and is_path_token(found.group(1).rstrip(_TRAILING)):
        paths["groups_file"] = found.group(1).rstrip(_TRAILING)
    if "batch_file" not in paths and (  # 2026-12-06: "batches in data/b.tsv", never "batch effects in <the matrix>"
        found := re.search(r"\bbatch(?:es)?\b(?!\s*[- ]?(?:effects?|correct|adjust|remov))[^/~\n]{0,30}?\s"
                           r"((?:/|\./|\.\./|~)\S+|\S+\.(?:tsv|txt|csv|tab))", task, re.I)
    ) and is_path_token(found.group(1).rstrip(_TRAILING)):
        paths["batch_file"] = found.group(1).rstrip(_TRAILING)
    if "gene_lengths_file" not in paths and (
        found := re.search(r"\blengths?\b[^/~\n]{0,40}?\s((?:/|\./|\.\./|~)\S+|\S+\.(?:tsv|txt|csv|tab))", task, re.I)
    ) and is_path_token(found.group(1).rstrip(_TRAILING)):
        paths["gene_lengths_file"] = found.group(1).rstrip(_TRAILING)
    if "output_file" not in paths and (
        found := re.search(r"\b(?:write|save|store|output)\b[^/~.]{0,40}?\b(?:to|as|in|at|into)\s+(\S+)", task, re.I)
    ) and is_path_token(found.group(1)):
        paths["output_file"] = found.group(1).rstrip(_TRAILING)
    if "expression_file" not in paths:
        # Files labelled for the chained workflow's other roles ("motif /data/motif.tsv") are not the matrix.
        others = {value.rstrip(_TRAILING) for field in INPUT_ROLE_FIELDS - {"expression_file", "groups_file", "gene_lengths_file"}
                  if (value := _task_path(task, field))}
        taken = {*paths.values(), *others}
        rest = [chunk.rstrip(_TRAILING) for chunk in _PATH_CHUNK.findall(task)]
        rest = list(dict.fromkeys(chunk for chunk in rest if is_path_token(chunk) and chunk not in taken
                                  and not _not_a_matrix(chunk)))
        if len(rest) == 1:
            paths["expression_file"] = rest[0]
    return paths


# Asked for as smooth quantile normalization (qsmooth): said to be SNAIL, and why (PySNAIL's README, 2026-11-12).
SMOOTH_QUANTILE_NOTE = (
    ". NetZoo runs smooth quantile normalization with SNAIL: it is smooth quantile normalization adapted so that it "
    "does not create false co-expression between lowly expressed genes, which matters for NetZoo's co-expression "
    "based networks"
)


# What each stated need is corrected by. Sequencing depth fits two methods, so it is asked, never picked.
NEED_METHODS = {
    "sequencing_depth": ("rle", "tmm"),
    "gene_length": ("fpkm",),
    "group_differences": ("snail",),
    "same_distribution": ("quantile",),
}


def verified_needs(task: str, readings) -> list[NeedReading]:
    """The model's need readings whose quote the request contains, one per need."""
    lowered = task.casefold()
    kept: dict[str, NeedReading] = {}
    for reading in readings:
        quote = reading.text_span.strip().strip("\"'")
        if len(quote) >= 3 and quote.casefold() in lowered and reading.need not in kept:
            kept[reading.need] = NeedReading(need=reading.need, text_span=quote)
    return list(kept.values())


def methods_for_needs(needs: list[NeedReading]) -> list[str]:
    """The methods that correct every stated need; one means it is used, several mean the user chooses."""
    kinds = {reading.need for reading in needs}
    if "gene_length" in kinds:
        # FPKM divides by gene length and by library size, so it also answers a stated depth difference.
        return ["fpkm"]
    return list(dict.fromkeys(method for need in NEED_METHODS if need in kinds for method in NEED_METHODS[need]))


def method_named(task: str) -> str | None:
    """The one method the request names, or an explicit normalization_method= assignment."""
    if explicit := re.search(r"\bnormalization_method\s*=\s*(snail|rle|tmm|quantile|fpkm)\b", task, re.I):
        return explicit.group(1).lower()
    named = named_methods(task)
    return named[0] if len(named) == 1 else None


def _in_named_folder(task: str, paths: dict[str, str]) -> dict[str, str]:
    """A bare input file name read in the one folder the request names, when the file is there (2026-11-29, live:
    "counts ... are in data/porcupine-demo-ov (tcga_ov_40_raw_counts.tsv)" planned SNAIL on the bare name, which does
    not exist, while the other workflows read it in the named folder)."""
    from .interpretation.input_bindings import request_input_bindings
    from .presentation import _display_path

    folder = request_input_bindings(task).directory
    if folder is None:
        return paths
    return {field: _display_path(folder / value)
            if field != "output_file" and "/" not in value and (folder / value).is_file() else value
            for field, value in paths.items()}


def log_transform_named(task: str) -> str | None:
    """log2p1 or log1p when the request asks for log(x+1) of the normalized values (`log_request.log_request`)."""
    return log_request(task).value


def with_log_choice(decision: TaskDecision, task: str) -> TaskDecision:
    """normalize_expression with the log step the request asks for, says not to take, or (nothing said) the one its
    next step takes on its own (`AUTO_LOG_NEXT`)."""
    if decision.action != "normalize_expression":
        return decision
    asked = log_request(task)
    if asked.value:
        return decision.model_copy(update={"log_transform": asked.value, "log_choice": "asked"})
    if asked.stated:
        return decision.model_copy(update={"log_transform": None, "log_choice": "declined"})
    if decision.then_action in AUTO_LOG_NEXT:
        return decision.model_copy(update={"log_transform": "log2p1", "log_choice": "auto"})
    if decision.log_choice == "auto":  # the next step changed; what was added for the old one goes
        return decision.model_copy(update={"log_transform": None, "log_choice": None})
    return decision


# ComBat-seq (2026-12-06, user): asked for by name or as the act of correcting batch effects; a batch file given is
# the same request. Never when the request says not to.
_BATCH_WORDS = re.compile(
    r"combat(?:[- _]?seq)?|\bbatch(?:es)?[- ](?:effects?|correct\w*|adjust\w*|remov\w*)"
    r"|\b(?:correct|adjust|remove)\w*\s+(?:for\s+)?(?:the\s+)?(?:sequencing\s+)?batch(?:es)?\b"
    r"|批次(?:效應|校正|效果|差異)|(?:去除|校正|移除)批次",
    re.I,
)
_BATCH_NEGATED = re.compile(
    r"\b(?:do\s*n[o']t|never|without|no|skip|not)\s+(?:\w+\s+){0,2}?(?:batch|combat)"
    r"|(?:不要|不用|不需要|別|勿|不)\s*(?:做|進行)?\s*(?:批次|combat)",
    re.I,
)


def batch_requested(task: str) -> bool:
    """The request asks for ComBat-seq batch correction."""
    return bool(_BATCH_WORDS.search(task or "")) and not _BATCH_NEGATED.search(task or "")


def batch_file_evidence(decision: TaskDecision) -> list[InputEvidence]:
    """A batch correction asked for without a batch file: the file is asked for (sample, batch)."""
    if decision.action != "normalize_expression" or not decision.batch_correction or decision.batch_file:
        return []
    return [InputEvidence(field="batch_file", status="missing", reason=(
        "ComBat-seq needs to know each sample's batch: give a tab-separated file with two columns, sample and batch, "
        "no header, naming every sample of the matrix. It corrects the raw counts before the normalization."))]


def build_normalization_decision(
    task: str, method: str | None, choice: NormalizationChoice,
) -> TaskDecision:
    then_action = chained_action(task, normalizing_read=choice.source == "need")
    """normalize_expression for this request; `method` None leaves the choice among `choice.candidates` asked."""
    label = METHOD_LABELS[method] if method else " or ".join(METHOD_LABELS[c] for c in choice.candidates)
    if method == "snail" and not re.search(r"(?<![A-Za-z0-9])(?:py)?snail(?![A-Za-z0-9])", task, re.I) and _METHODS["snail"].search(task):
        label += SMOOTH_QUANTILE_NOTE
    paths = _in_named_folder(task, _request_paths(task))
    return with_log_choice(TaskDecision(
        **paths,
        batch_correction=True if paths.get("batch_file") or batch_requested(task) else None,
        action="normalize_expression", in_scope=True, should_execute=True,
        intent_type="prepare_input", confidence=1.0,
        reason=f"Normalize the expression matrix with {label}.",
        requested_outcome=RequestedOutcome(
            operation="prepare", artifact_type="expression_matrix", granularity="not_applicable",
        ),
        capability_match_status="exact", match_basis="semantic",
        matched_actions=["normalize_expression"],
        then_action=then_action,
        normalization_method=method,
        normalization_choice=choice,
    ), task)


def decision_from_needs(task: str, needs: list[NeedReading]) -> TaskDecision:
    """The decision for a request whose method is read from its stated needs (or the default when none)."""
    if not needs:
        return build_normalization_decision(task, "snail", NormalizationChoice(source="default"))
    candidates = methods_for_needs(needs)
    method = candidates[0] if len(candidates) == 1 else None
    return build_normalization_decision(
        task, method, NormalizationChoice(source="need", needs=needs, candidates=candidates),
    )


# One line per method for the choice: what you get · how it differs · when to use it.
METHOD_OPTION_LINES = {
    "snail": "SNAIL (PySNAIL): smooth quantile normalization within the sample groups you give · keeps real "
             "differences between groups · use with a sample-groups file (tissues, conditions)",
    "rle": "RLE (DESeq2): counts divided by a per-sample size factor, the median ratio to a pseudo-reference sample · "
           "assumes most genes do not change · use for depth differences between comparable samples",
    "tmm": "TMM (edgeR): counts per million on library sizes scaled by a trimmed mean of M-values · also adjusts "
           "when a few very abundant genes take up the reads · use for depth plus composition differences",
    "quantile": "quantile (preprocessCore): every sample takes the same value distribution · the strongest "
                "equalizing, which also removes real global differences · use when samples should be alike overall",
    "fpkm": "FPKM (edgeR rpkm): counts per kilobase of gene length per million reads · compares genes of different "
            "length within a sample · needs a gene-lengths file",
}
_NEED_WORDS = {
    "sequencing_depth": "a sequencing-depth difference",
    "gene_length": "a gene-length correction",
    "group_differences": "differences between sample groups",
    "same_distribution": "the same distribution in every sample",
}


def method_choice_evidence(decision: TaskDecision) -> list[InputEvidence]:
    """The method to ask for when the stated needs fit more than one: a missing input with the candidates."""
    choice = decision.normalization_choice
    if decision.action != "normalize_expression" or decision.normalization_method or choice is None:
        return []
    if len(choice.candidates) < 2:
        return []
    stated = "; ".join(f'{_NEED_WORDS[need.need]} ("{need.text_span}")' for need in choice.needs)
    question = (
        f"Your request states {stated}, which {len(choice.candidates)} methods correct. Which should run?\n"
        + "\n".join(f"- {METHOD_OPTION_LINES[method]}" for method in choice.candidates)
    )
    return [InputEvidence(
        field="normalization_method", status="missing", reason=question, candidates=list(choice.candidates),
    )]


def normalize_first_request(plan) -> str | None:
    """The request "Normalize first" submits for a workflow plan whose matrix looks like raw counts (2026-11-05).

    It names the matrix and the workflow's other input files as role=path, so the normalization binds the matrix
    and, once it has run, the workflow is planned on the normalized matrix with those same files. The plan's
    output paths are left out: they are the workflow's, not the normalization's.
    """
    signal = getattr(plan, "raw_counts", None)
    action = (plan.decision or {}).get("action")
    if signal is None or action not in RAW_COUNT_READERS:
        return None
    others = [
        f"{item.field}={item.value}" for item in plan.evidence
        if item.value and item.field in INPUT_ROLE_FIELDS and item.field not in ("expression_file", "table_file")
    ]
    if action == "reduce_dimensions":  # 2026-11-30: the method and settings the plan had travel to the later step
        return _normalize_then_reduce(signal.expression_file, plan.decision or {}, others)
    request = f"Normalize the expression matrix expression_file={signal.expression_file} first, then run {plan.workflow}"
    return request + (" with " + " ".join(others) if others else "") + "."


#: Plans whose matrix is checked for raw counts: the workflows reading an expression matrix, and PCA / t-SNE / UMAP
#: (2026-11-30, user: remind that raw counts make the samples separate by sequencing depth).
RAW_COUNT_READERS = CHAINABLE_ACTIONS | {"reduce_dimensions"}
_DIMRED_SETTINGS = ("reduction_method", "n_components", "perplexity", "n_neighbors", "observations", "scale_data",
                    "seed")


def _normalize_then_reduce(matrix: str, decision: dict, others: list[str]) -> str:
    """"Normalize first" for a dimension-reduction plan: SNAIL, then the same method on its output, with the plan's
    settings as the chain's typed options (read back by lean_call._chain_held) and its groups file."""
    from .data.dimension_reduction import METHOD_LABELS as DIMRED_LABELS

    method = decision.get("reduction_method") or "pca"
    held = "".join(f" DIMENSION-REDUCTION.{field}={decision[field]};" for field in _DIMRED_SETTINGS
                   if decision.get(field) not in (None, ""))
    held += "".join(f" DIMENSION-REDUCTION.{item};" for item in others if item.startswith("groups_file="))
    return (f"Normalize the expression matrix expression_file={matrix} first, then run {DIMRED_LABELS[method]} "
            f"(DIMENSION-REDUCTION) on the normalized matrix.{held}")


def with_raw_count_note(plan, action: str, task: str = ""):
    """The plan with `raw_counts` set when its workflow reads a matrix that looks like raw counts (2026-11-05).

    2026-11-28 (user: "Normalize first" was offered for data already normalized, or that cannot be normalized): not
    for a matrix a normalization here produced (its `.normalization.json` is beside it), nor when the request's own
    words say the data are already normalized or on another scale (TPM, FPKM, CPM, log values, intensities)."""
    field = "table_file" if action == "reduce_dimensions" else "expression_file"
    expression = next((item.value for item in plan.evidence if item.field == field and item.value), None)
    if action not in RAW_COUNT_READERS or not expression or plan.status == "respond_only":
        return plan
    if _already_normalized(expression, task):
        return plan
    return plan.model_copy(update={"raw_counts": raw_count_signal(expression)})


_NORMALIZED_WORDS = re.compile(r"\b(?:already|previously)\s+(?:been\s+)?(?:quantile[- ])?normali[sz]ed\b"
                               r"|\bnormali[sz]ed\s+(?:already|before|previously)\b|已(?:經)?(?:標準化|正規化)",
                               re.IGNORECASE)


def _already_normalized(expression: str, task: str) -> bool:
    from .data.paths import _resolve_user_path
    from .lean.request_facts import non_count_scale

    try:
        path = _resolve_user_path(expression)
        if path.with_name(path.name + ".normalization.json").is_file():
            return True
    except (OSError, ValueError):
        pass
    return bool(task and (_NORMALIZED_WORDS.search(task) or non_count_scale(task)))


def log_option_request(plan) -> tuple[str, str, str] | None:
    """The plan card's one-click log step for a normalization plan (2026-12-06, user: no set words to type): "Add
    log2(x+1)" when the plan has none, "Leave out log2(x+1)" when it has one. Returns (label, description, request):
    the request names the plan's own matrix, method, files and next steps, so only the log step changes."""
    decision = plan.decision or {}
    if plan.workflow != "NORMALIZE-EXPRESSION" or not decision.get("normalization_method"):
        return None
    values = {item.field: item.value for item in plan.evidence if item.value}
    if not (matrix := values.get("expression_file") or decision.get("expression_file")):
        return None
    request = f"Normalize the expression matrix expression_file={matrix} normalization_method={decision['normalization_method']}"
    for field in ("groups_file", "gene_lengths_file", "batch_file"):
        if values.get(field):
            request += f" {field}={values[field]}"
    if decision.get("snail_aggregation"):
        request += f" snail_aggregation={decision['snail_aggregation']}"
    provided = next((item for item in plan.evidence if item.field == "output_file" and item.status == "provided"), None)
    if provided is not None:
        request += f" output_file={provided.value}"
    if decision.get("log_transform"):
        label, request = "Leave out log2(x+1)", request + " log_transform=none"
        description = "Plans the same normalization without the log step: the matrix stays on its normalized scale."
    else:
        label, request = "Add log2(x+1)", request + " log_transform=log2p1"
        description = ("Plans the same normalization, then takes log2(x+1) of the normalized values; nothing runs "
                       "until you approve it.")
    from workflow_registry import workflow_name

    for action in [decision.get("then_action"), *(decision.get("later_actions") or [])]:
        if action:
            request += f", then run {workflow_name(action)}"
    request += "." + "".join(f" {name}={value};" for name, value in (decision.get("chain_settings") or {}).items())
    return label, description, request


def unlogged_normalized_input(plan) -> dict | None:
    """The normalization record of the matrix a PANDA, LIONESS-PANDA or PCA / t-SNE / UMAP plan reads, when that
    matrix was normalized here without the log step and the request then did not decline it (2026-12-06: the same
    data must get the same log step whether "normalize, then PANDA" was one request or two)."""
    import json

    from .data.normalization import normalization_record_path
    from .data.paths import _resolve_user_path
    from .log_request import AUTO_LOG_WORKFLOWS

    if plan.workflow not in AUTO_LOG_WORKFLOWS or plan.status == "respond_only":
        return None
    field = "table_file" if plan.workflow == "DIMENSION-REDUCTION" else "expression_file"
    matrix = next((item.value for item in plan.evidence if item.field == field and item.value), None)
    if not matrix:
        return None
    try:
        record = json.loads(normalization_record_path(_resolve_user_path(matrix)).read_text())
    except (OSError, ValueError, RuntimeError):
        return None
    if record.get("log_transform") or record.get("log_choice") == "declined" or not record.get("method"):
        return None
    return record


def _project_path(path: str) -> str:
    from .presentation import _display_path
    from pathlib import Path

    return _display_path(Path(path)) if path.startswith("/") else path


def unlogged_input_line(plan) -> str:
    """The plan line for `unlogged_normalized_input`, or empty."""
    record = unlogged_normalized_input(plan)
    if record is None:
        return ""
    from .log_request import AUTO_LOG_NEXT

    action = (plan.decision or {}).get("action")
    why = AUTO_LOG_NEXT.get(action, "").split(";", 1)[0].removeprefix("added ").removeprefix("because ")
    return (f"- Not log-transformed: this matrix was normalized with {METHOD_LABELS.get(record['method'], record['method'])}"
            f" without log2(x+1). A normalization planned together with {plan.workflow} takes log2(x+1) first"
            + (f" ({why})" if why else "") + ". 'Redo with log2(x+1)' normalizes "
            f"{_project_path(record.get('expression_file', ''))} again and takes log2(x+1), then plans {plan.workflow}.")


def redo_with_log_request(plan) -> str | None:
    """The request 'Redo with log2(x+1)' submits: the same normalization of the same raw matrix with the log step,
    then the plan's workflow with its other input files (and, for PCA / t-SNE / UMAP, its settings)."""
    record = unlogged_normalized_input(plan)
    if record is None or not record.get("expression_file"):
        return None
    request = (f"Normalize the expression matrix expression_file={_project_path(record['expression_file'])} "
               f"normalization_method={record['method']} log_transform=log2p1")
    batch = record.get("batch_correction") or {}
    for field, value in (("groups_file", record.get("groups_file") or batch.get("groups_file")),
                         ("gene_lengths_file", record.get("gene_lengths_file")), ("batch_file", batch.get("batch_file"))):
        if value:
            request += f" {field}={_project_path(value)}"
    decision = plan.decision or {}
    others = [f"{item.field}={item.value}" for item in plan.evidence
              if item.value and item.field in INPUT_ROLE_FIELDS and item.field not in ("expression_file", "table_file")]
    if plan.workflow == "DIMENSION-REDUCTION":
        from .data.dimension_reduction import METHOD_LABELS as DIMRED_LABELS

        method = decision.get("reduction_method") or "pca"
        held = "".join(f" DIMENSION-REDUCTION.{field}={decision[field]};" for field in _DIMRED_SETTINGS
                       if decision.get(field) not in (None, ""))
        held += "".join(f" DIMENSION-REDUCTION.{item};" for item in others if item.startswith("groups_file="))
        return f"{request}, then run {DIMRED_LABELS[method]} (DIMENSION-REDUCTION) on the normalized matrix.{held}"
    return f"{request}, then run {plan.workflow}" + (" with " + " ".join(others) if others else "") + "."
