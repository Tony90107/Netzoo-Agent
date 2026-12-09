"""Whether a request asks for log(x+1) of a normalization's output (2026-12-06, user).

The user does not want to type set words for it. A clause asks for log output when it names the act or the formula
("log2(x+1)", "log-transform", "take the log", "取 log") or when it names a log scale together with a word about the
result ("put the result on a log scale", "I want log2 values", "正規化後轉成 log2"). A clause that only describes the
data ("my data are log2 values") asks for nothing; R8 (`lean.request_facts.non_count_scale`) reads that clause as the
input's scale, and uses `asks_log_output` so it never reads a request for log output as one.

A plain "log" means log2 (user, 2026-12-06); the natural log only when the clause says ln, natural log or log1p.
log10 is not offered: a clause asking for it is `unsupported`, so nothing is added in its place.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .contracts.normalization import log_transform_value

__all__ = ["AUTO_LOG_NEXT", "AUTO_LOG_WORKFLOWS", "LogRequest", "asks_log_output", "log_request"]

#: The steps after a normalization that take log2(x+1) unasked, each with the reason the plan states.
#: 2026-12-06 (user: "it should judge on its own"): PCA, t-SNE and UMAP measure distances on the values, where
#: count-scale values let the most highly expressed genes dominate. PANDA and LIONESS-PANDA too (user, 2026-12-06):
#: PANDA starts from the Pearson co-expression of the matrix (its contract, workflows/panda.yaml), and on the count
#: scale a few very high values can drive a Pearson correlation. Other workflows keep the one-click option; a step
#: that takes its own log (SCORPION's normalize_data) never reads this matrix.
_PEARSON = ("added before {name}: {name} starts from the Pearson co-expression of this matrix, and on the count scale "
            "a few very high values can drive a Pearson correlation; log2(x+1) damps them; say 'no log' to leave it "
            "out")
AUTO_LOG_NEXT = {
    "reduce_dimensions": (
        "added because PCA, t-SNE or UMAP comes next: on the count scale the most highly expressed genes dominate "
        "their distances, and log2(x+1) evens that out; say 'no log' to leave it out"),
    "run_panda": _PEARSON.format(name="PANDA"),
    "run_lioness_panda": _PEARSON.format(name="LIONESS-PANDA"),
}
AUTO_LOG_WORKFLOWS = frozenset({"DIMENSION-REDUCTION", "PANDA", "LIONESS-PANDA"})  # the same steps, by workflow name

_LOG_ACT = re.compile(
    r"(?<![A-Za-z0-9])(?:log(?:2|10)?|ln)\s*\(\s*[^()\n]{0,20}?\+\s*1\s*\)"  # log2(x+1), ln(counts + 1)
    r"|(?<![A-Za-z0-9])log(?:1p|2p1)(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])log(?:2|10)?[- ]?transform(?!ed)(?:ation|s)?"
    r"|\btake\s+(?:the\s+)?(?:natural\s+)?log(?:2|10)?\b|\blog(?:2|10)?\s+(?:it|them)\b"
    r"|取\s*log(?:2|10)?|log(?:2|10)?\s*轉換|取(?:自然)?對數|對數轉換",
    re.I,
)
# Not a folder or file name ("data/log/x.tsv").
_LOG_WORD = re.compile(r"(?<![A-Za-z/._-])(?:log(?:2|10)?|ln)(?![a-z/._-])|對數", re.I)
# Words about what the step should give back, not about the data the user has.
_OUTPUT_CUE = re.compile(
    r"\b(?:then|afterwards?|after\s+(?:that|it|normali[sz]\w*)|results?|resulting|output|"
    r"normali[sz]ed\s+(?:matrix|values|data|counts|expression|table)|want|need|give\s+me|return|put|make|convert|"
    r"turn|end\s+up|so\s+that)\b|之後|然後|結果|輸出|想要|需要|轉成|變成|轉為|換成",
    re.I,
)
# A log of TPM, FPKM, CPM or intensities is the input's scale, never this step's output.
_OTHER_SCALE = re.compile(r"(?<![A-Za-z0-9])(?:TPM|[FR]PKM|CPM)(?![A-Za-z0-9])|intensit|強度", re.I)
_NEGATED = re.compile(
    r"\b(?:do\s*n[o']t|never|without|no|skip|not)\s+(?:\w+\s+){0,3}?(?:log|ln)(?![a-z])"
    r"|(?:不要|不用|不需要|別|勿|不)\s*(?:取|做|進行|轉)?\s*(?:成\s*)?(?:log|對數)",
    re.I,
)
_NATURAL = re.compile(r"(?<![A-Za-z])ln(?![a-z])|log1p|\bnatural[- ]log|\bbase[- ]?e\b|自然對數", re.I)
_BASE_10 = re.compile(r"log10|\bbase[- ]?10\b|以\s*10\s*為底", re.I)
_CLAUSE = re.compile(r"[.;:!?\n，。；：！？]|,\s|、")
_EXPLICIT = re.compile(r"\blog_transform\s*=\s*([\w()+ ]+?)(?=[;,\n]|$)", re.I)


@dataclass(frozen=True)
class LogRequest:
    value: str | None = None  # log2p1 or log1p when asked for
    declined: bool = False  # the request says not to take the log
    unsupported: bool = False  # it asks for a base this step does not take (log10)
    quote: str = ""  # the clause that asks for it or declines it

    @property
    def stated(self) -> bool:
        """The request said something about the log step, so nothing is added on its own."""
        return bool(self.value or self.declined or self.unsupported)


def asks_log_output(clause: str) -> bool:
    """The clause asks for log values of the result, not that the data already are log values."""
    if _OTHER_SCALE.search(clause) or _NEGATED.search(clause):
        return False
    return bool(_LOG_ACT.search(clause) or (_LOG_WORD.search(clause) and _OUTPUT_CUE.search(clause)))


def log_request(task: str) -> LogRequest:
    """What the request says about log(x+1) of the normalized values."""
    if explicit := _EXPLICIT.search(task or ""):
        try:
            value = log_transform_value(explicit.group(1))
        except ValueError:
            value = None
        if value in ("log1p", "log2p1"):
            return LogRequest(value=value, quote=explicit.group(0))
        return LogRequest(declined=value is None, unsupported=value is not None, quote=explicit.group(0))
    for clause in (part.strip() for part in _CLAUSE.split(task or "") if part.strip()):
        if _NEGATED.search(clause) and _LOG_WORD.search(clause):
            return LogRequest(declined=True, quote=clause)
        if not asks_log_output(clause):
            continue
        if _BASE_10.search(clause):
            return LogRequest(unsupported=True, quote=clause)
        return LogRequest(value="log1p" if _NATURAL.search(clause) else "log2p1", quote=clause)
    return LogRequest()
