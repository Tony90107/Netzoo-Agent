"""Deterministic task interpretation and execution authorization."""

from __future__ import annotations

from ..acquisition_intent import explicit_acquisition_request

import re

from workflow_registry import (
    REQUIRED_INPUTS,
)

from ..contracts import TaskDecision
from .request_scope import admissible_request_text

__all__ = [
    "CONTEXT7_LIBRARY_ALIASES",
    "WORKFLOW_INFORMATION_PATTERNS",
    "is_workflow_information_request",
    "has_explicit_execution_request",
    "has_direct_retrieval_request",
    "is_input_preflight_request",
    "requested_operation_kinds",
    "normalize_context7_library",
    "enforce_capability_gate",
]


CONTEXT7_LIBRARY_ALIASES = {
    "context7": "context7",
    "langchain": "langchain",
    "langgraph": "langgraph",
    "netzoo": "netZooPy",
    "netzoopy": "netZooPy",
    "openrouter": "openrouter",
    "panda": "netZooPy",
    "pandas": "pandas",
    "puma": "netZooPy",
    "pydantic": "pydantic",
}


WORKFLOW_INFORMATION_PATTERNS = (
    r"\bif\s+i\s+(?:ask|want|wanted|need|were)\b.*\b(?:run|execute|use|do)\b",
    r"\bwhat\s+(?:input|inputs|file|files|data|parameter|parameters|argument|arguments)\s+"
    r"(?:do|should|must|would|will|can)\s+i\s+(?:need|provide|prepare|give|pass|use)\b",
    r"\bwhat\s+(?:input|inputs|file|files|data|parameter|parameters|argument|arguments)\s+"
    r"(?:does|do)\s+.{0,40}\b(?:need|require|take|accept)\b",
    r"\b(?:what|which)\s+(?:input|inputs|file|files|data|parameter|parameters|argument|arguments)\s+"
    r"(?:is|are)\s+(?:required|needed|necessary)\b",
    r"\bwhat\s+(?:do|should|must|would|will|can)\s+i\s+"
    r"(?:need|provide|prepare|give|pass|use)\b",
    r"\b(?:which|what)\s+(?:input|inputs|file|files|data|parameter|parameters|argument|arguments)\b"
    r".*\b(?:need|required|provide|prepare|format)\b",
    r"\b(?:required|needed|necessary)\s+"
    r"(?:input|inputs|file|files|data|parameter|parameters|argument|arguments)\b",
    r"\binput\s+(?:requirements?|format|schema)\b",
    r"\bhow\s+(?:do|should|can)\s+i\s+(?:run|use|prepare|set\s*up)\b",
    r"\bbefore\s+(?:i\s+)?(?:run|execute|use)\b.*"
    r"\b(?:need|provide|prepare|required|input|format)\b",
    r"(?:如果|假如|若).*?(?:跑|執行|使用|做).*?(?:需要|提供|準備|input|輸入|資料|檔案)",
    r"(?:需要|要|應該).*?(?:提供|準備).*?(?:什麼|哪些|input|輸入|資料|檔案)",
    r"(?:需要哪些|要哪些|需要什麼|要什麼).*?(?:input|輸入|資料|檔案)",
    r"(?:input|輸入|資料|檔案).*?(?:格式|要求|需要哪些|要哪些|應該提供)",
    r"(?:input|輸入).*?(?:是什麼|有哪些)",
    r"怎麼.*?(?:跑|執行|測試|檢查|驗證|使用|準備)",
    r"(?:怎麼|如何).*?(?:做|建立|建構|產生|推論|執行|測試|檢查|驗證|完成)",
    r"\b(?:how|what|which)\b.{0,80}\b(?:run|execute|test|dry[- ]?run|inspect|validate|check)\b",
    r"\bhow\s+(?:do|should|can|would)\s+i\s+"
    r"(?:build|create|make|infer|generate|produce|perform|complete)\b",
)


_EXPLICIT_ADVICE_INTENT = re.compile(
    r"\b(?:advice|advise|recommend(?:ed|s|ing|ation|ations)?|"
    r"suggest(?:ed|s|ing|ion|ions)?)\b|建議|推薦|諮詢",
    re.I,
)


# This is intentionally workflow-independent.  It only recognizes an
# imperative request to perform work now; it must not select a workflow or
# interpret the scientific result.  Information questions are filtered first
# so phrases such as "how do I run" remain advisory.
EXPLICIT_EXECUTION_PATTERNS = (
    r"(?:^|[，,。！？!?;；\n])\s*(?:請|幫我|替我|我要|我想(?:要)?|please\s+)?"
    r"(?:直接\s*)?(?:執行|跑|試跑|測試|檢查|驗證|分析)(?:\b|(?=[A-Za-z0-9]))",
    r"(?:^|[，,。！？!?;；\n])\s*(?:請|幫我|替我|我要|我想(?:要)?)?"
    r"(?:用|使用)[^，,。！？!?;；\n]{1,400}?(?:執行|跑|試跑|測試|檢查|驗證|分析)(?:\b|(?=[A-Za-z0-9]))",
    r"(?:^|[,.!?;\n])\s*(?:(?:please|can you|could you)\s+|"
    r"i\s+(?:want|need)\s+to\s+)?(?:directly\s+)?"
    r"(?:run|execute|perform|test|dry[- ]?run|inspect|validate|check)\b",
    # Asking where to write the results asks for them now (2026-11-10: "Find which pathways vary ... Save the results
    # to tmp/run" was read as a question, so PORCUPINE was only described). A location with a folder is required.
    r"(?:^|[,.!?;\n])\s*(?:please\s+|and\s+)?(?:save|write|store|put|output)\s+(?:the\s+|all\s+|my\s+)?"
    r"(?:results?|outputs?|networks?|them|it)\s+(?:to|in|into|under)\s+[\"'`]?[^\s\"'`]*[/\\]",
    r"(?:結果|輸出)?\s*(?:存到|儲存到|存在|輸出到|寫到)\s*[^\s，,。]*[/\\]",
)


# Input preflight is an inspection request, not a workflow contract question or
# an authorization to run an analysis.  Keep this deliberately narrow: a
# concrete input binding plus an explicit validation/preflight marker is
# required, so ordinary questions such as ``PANDA 需要哪些輸入？`` remain
# informational.  Markers are read in the authority-bearing text only, and
# declining an analysis ("不要執行分析") is not a marker: refusing one operation
# never asks for another (diagnostics F2).
_INPUT_PREFLIGHT_MARKER_PATTERNS = (
    r"\binput\s+preflight\b",
    r"\bpreflight\b",
    # The English counterpart of 檢查輸入/驗證檔案 below.
    r"\b(?:check|validate|verify|inspect)\b.{0,24}\b(?:inputs?|files?)\b",
    r"(?:輸入|檔案|資料).{0,12}(?:預檢|檢查|驗證)",
    r"(?:預檢|檢查|驗證).{0,12}(?:輸入|檔案|資料)",
    r"(?:只|僅)\s*(?:回報|返回|報告).{0,16}(?:輸入|檔案|基因|gene).{0,16}(?:結果|驗證|檢查|authority)",
    r"\b(?:gene\s+authority|authority\s+lookup)\b",
)
_INPUT_PREFLIGHT_BINDING_PATTERN = re.compile(
    r"\b(?:expression_file|motif_file|ppi_file)\s*(?:=|:|：)",
    flags=re.IGNORECASE,
)

_DIRECT_RETRIEVAL_ACTION_PATTERN = re.compile(
    r"\b(?:web[- ]?search|context7)\b", flags=re.IGNORECASE
)
_DIRECT_RETRIEVAL_QUERY_PATTERN = re.compile(
    r"(?:搜尋|查詢|查找|查網路|上網|search|lookup|look\s+up|query)",
    flags=re.IGNORECASE,
)


def is_input_preflight_request(task: str) -> bool:
    """Return whether *task* explicitly requests input-only validation.

    The marker and binding requirements are intentionally independent of the
    LLM's selected action.  This lets a deterministic boundary repair a
    ``no_tool``/workflow-contract classification without inferring a
    scientific outcome or silently treating a normal requirements question as
    executable work.
    """
    if not _INPUT_PREFLIGHT_BINDING_PATTERN.search(task):
        return False
    admissible = admissible_request_text(task)
    return any(
        re.search(pattern, admissible, flags=re.IGNORECASE | re.DOTALL)
        for pattern in _INPUT_PREFLIGHT_MARKER_PATTERNS
    )


def is_workflow_information_request(task: str) -> bool:
    """Return True when the user asks how/what to prepare, not to run now."""
    normalized = task.casefold()
    return any(
        re.search(pattern, normalized, flags=re.IGNORECASE | re.DOTALL)
        for pattern in WORKFLOW_INFORMATION_PATTERNS
    )


def has_explicit_advice_intent(task: str) -> bool:
    """Return True when the user explicitly asks for advice or a recommendation."""
    return _EXPLICIT_ADVICE_INTENT.search(task) is not None


def has_explicit_execution_request(task: str) -> bool:
    """Return whether the task explicitly asks the agent to perform work now.

    This narrow signal is separate from workflow matching.  It is used only to
    reconcile a model's request-mode reading when the user used an imperative
    execution phrase such as ``請試跑`` or ``please run``.
    """
    if is_workflow_information_request(task):
        return False
    admissible = admissible_request_text(task)
    return any(
        re.search(pattern, admissible, flags=re.IGNORECASE | re.DOTALL)
        for pattern in EXPLICIT_EXECUTION_PATTERNS
    )


def has_direct_retrieval_request(task: str) -> bool:
    """Recognize an imperative Websearch/Context7 request.

    Retrieval is a direct tool operation even when the request does not use a
    workflow verb such as ``run`` or ``execute``.  Informational questions are
    excluded so ``How do I use WEB-SEARCH?`` remains guidance-only, and a
    forbidding or quoted mention is not a request: ``Do not use WEB-SEARCH``
    used to select the search it forbids (diagnostics F1).
    """
    admissible = admissible_request_text(task)
    return (
        not is_workflow_information_request(task)
        and bool(_DIRECT_RETRIEVAL_ACTION_PATTERN.search(admissible))
        and bool(_DIRECT_RETRIEVAL_QUERY_PATTERN.search(admissible))
    )


def requested_operation_kinds(task: str) -> tuple[str, ...]:
    """Operation kinds the request positively asks for now, in authority-bearing text."""
    kinds = []
    if has_explicit_execution_request(task):
        kinds.append("run")
    if is_input_preflight_request(task):
        kinds.append("inspect")
    if has_direct_retrieval_request(task):
        kinds.append("retrieve")
    # Acquisition keeps its own whole-request reading: it already refuses any
    # negation or mixed operation (acquisition_intent).
    if explicit_acquisition_request(task) and not is_workflow_information_request(task):
        kinds.append("acquire")
    return tuple(kinds)


def normalize_context7_library(library_name: str | None) -> str | None:
    """Map router output to an allow-listed project dependency."""
    if not library_name:
        return None
    normalized = library_name.casefold().replace("-", "").replace("_", "").strip()
    exact_match = CONTEXT7_LIBRARY_ALIASES.get(normalized)
    if exact_match:
        return exact_match

    # Structured-output models sometimes return labels such as
    # "netZooPy (PANDA/PUMA)" instead of the bare package name.
    for alias in (
        "context7",
        "langchain",
        "langgraph",
        "openrouter",
        "pydantic",
        "pandas",
        "netzoopy",
        "netzoo",
        "puma",
        "panda",
    ):
        if alias in normalized:
            return CONTEXT7_LIBRARY_ALIASES[alias]
    return None


def enforce_capability_gate(
    decision: TaskDecision, user_task: str | None = None
) -> TaskDecision:
    """Apply non-semantic safety checks to an LLM-owned routing selection."""
    if decision.action == "no_tool":
        decision.should_execute = False
        return decision

    if decision.action == "query_context7":
        decision.library_name = normalize_context7_library(decision.library_name)
        # Never let model-generated IDs bypass the library allow-list.
        decision.library_id = None
        if decision.library_name is None:
            return decision.model_copy(
                update={
                    "action": "no_tool",
                    "should_execute": False,
                    "clarification_question": (
                        "Which supported library should be used for the documentation lookup?"
                    ),
                }
            )

    missing = [
        field_name
        for field_name in REQUIRED_INPUTS[decision.action]
        if not getattr(decision, field_name)
    ]
    missing = sorted(set([*decision.missing_inputs, *missing]))

    # Action membership is schema-enforced. Missing fields are planner evidence,
    # not a reason to reinterpret the user's intent or change the selected tool.
    decision.missing_inputs = missing
    decision.should_execute = True
    return decision
