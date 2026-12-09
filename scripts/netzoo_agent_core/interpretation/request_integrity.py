"""Bounded text checks for omitted request facts, never automatic field repair.

These lexical witnesses are deliberately independent of workflow names and of
the model's filled fields. They are not a complete natural-language parser.
"""
from dataclasses import dataclass
import re


INPUT_PATTERNS = {
    # An exome assay named together with a dataset noun is the mutation matrix a
    # live round expected and the witnesses did not see, leaving the right tool
    # with no declared input. The assay name alone is not enough: "raw WES FASTQ
    # reads" is sequencing output, not a mutation matrix, and a bare \bWES\b
    # claimed it. Vocabulary only; scope is still decided by the clause rules.
    "mutation_matrix": r"\bsomatic mutations?\b|\bmutation (?:matrix|counts)\b|"
                       r"\bWES\s*(?:資料|矩陣)|全外顯子[^,，。]{0,6}(?:資料|矩陣)|"
                       r"\bwhole[- ]exome\b[^.]{0,20}\b(?:mutation|variant)s?\b|"
                       r"DNA\s*突變(?:資料|矩陣)|體細胞突變|突變矩陣|"
                       # Log 246: 「全外顯子DNA突變分佈」 named the data and was unseen.
                       r"全外顯子[^,，。]{0,6}突變|DNA\s*突變(?:分佈|分布|譜)",
    "expression_matrix": r"\bRNA[- ]?Seq\b|\b(?:gene )?expression (?:matrix|data|dataset)\b|"
                         r"(?:基因)?表現量?(?:矩陣|資料)|"
                         # Log 246: "transcript expression" and 「轉錄表現量」 were unseen.
                         r"\btranscript(?:ome|omic)?s?\s+(?:expression|abundance|profiles?|data)\b|"
                         r"\bexpression profiles?\b|轉錄(?:體)?表現量|轉錄(?:組|體)(?:資料|數據)",
}
# Completion is bound to a verb, never to a bare adverb. Scope is decided per
# clause and a history hit overrides a current hit in the same clause, so a bare
# `already` would read "I already have an expression matrix" as history and make
# a declared current input vanish -- this module's scoping is shared with
# `input_mentions`. "I already finished my PANDA run last month" carried none of
# the original markers and was read as a live request to run PANDA.
_HISTORY = re.compile(
    r"\b(?:previously|historical|earlier|past|old)\b"
    r"|\b(?:already|just)\s+(?:ran|run|did|done|finished|completed|performed)\b"
    r"|\b(?:finished|completed)\s+(?:my|our|the|a|an)\b"
    r"|\blast\s+(?:week|month|year|time)\b"
    r"|\bused to\b"
    r"|曾經|之前|先前|過去|剛剛|跑完|上次|當初|已經(?:跑|做|執行|完成|用)",
    re.I,
)
_CURRENT = re.compile(
    r"\b(?:now|currently|current|have|received|this time|this request|this analysis)\b"
    r"|現在|目前|手邊|這份|我有|拿到|給了我|這次|本次|這回|此次",
    re.I,
)
# 也許 / 或許 are the direct equivalents of `might`; the broader 可能 is left
# out because it also frames ordinary questions (是否可能).
_UNCERTAIN = re.compile(r"\b(?:if|hypothetical|might|would obtain|could obtain)\b|假如|假設|如果|尚未|還沒有|也許|或許", re.I)
# `不需要` / `不要` / `不用` / `無需` decline a result the way `not` does. Without
# them “不需要每位病患各自的網路” was read as a *stated* sample-specific request,
# so an explicit aggregate request carried both granularities and lost its
# witness.
_NEGATED = re.compile(r"\b(?:not|without|no)\b|不是|並非|沒有|不含|不需要|不要|不用|無需", re.I)
_OUTPUT = re.compile(r"\b(?:produce[sd]?|generate[sd]?|create[sd]?)\b|產生|生成", re.I)
_PROPOSAL = re.compile(r"\b(?:can|could|should|would)\b|能不能|可以|是否|應該", re.I)
# A modal that governs "which tool do you recommend" is asking about the tool,
# not supposing the data. Without this, "Which workflow would you recommend ...
# from somatic mutation counts?" scoped its own dataset as hypothetical, and the
# run named the right tool while declaring no input at all.
_REQUEST_FRAMING = re.compile(
    r"\b(?:recommend|suggest)\b|\b(?:which|what)\s+(?:workflow|tool|method|pipeline)\b|"
    r"建議|推薦|哪(?:一)?(?:項|個|種)",
    re.I,
)
_EXPLICIT_ADVICE_INTENT = re.compile(
    r"\b(?:advice|advise|recommend(?:ed|s|ing|ation|ations)?|"
    r"suggest(?:ed|s|ing|ion|ions)?)\b|建議|推薦|諮詢",
    re.I,
)
_REGULATORY_ROLE_PAIR = re.compile(
    r"(?P<regulator>\bTFs?\b|\btranscription[- ]factors?\b|"
    r"\bmi(?:cro)?[- ]?RNAs?\b|\bmiR\b|微小核糖核酸|微小RNA|微RNA|轉錄因子)"
    r"(?:\s*(?:-|–|—)?\s*to\s*(?:-|–|—)?\s*|\s*(?:->|[-–—→])\s*|"
    r"\s*(?:regulat(?:e|es|ing)|如何調控|調控|作用於|對)\s*"
    # “microRNAs regulate their target genes” states the same bounded role
    # as “microRNA-to-gene”; keep the possessive target phrase attached to
    # this regulator instead of treating it as an unpaired role mention.
    r"(?:\b(?:their|its|the)\s+target\s+)?|"
    # The noun form: “TF regulation of genes”. Missing it let “both miRNA and
    # TF regulation of genes” reach DRAGON as an exact legacy answer.
    r"\s+regulation\s+of\s+)"
    r"(?P<target>\bgenes?\b|基因)",
    re.I,
)
_COORDINATED_REGULATORY_ROLE_PAIR = re.compile(
    r"\bboth\s+(?P<first>\bTFs?\b|\btranscription\s+factors?\b|"
    r"\bmi(?:cro)?[- ]?RNAs?\b)\s+and\s+"
    r"(?P<second>\bTFs?\b|\btranscription\s+factors?\b|"
    r"\bmi(?:cro)?[- ]?RNAs?\b)\s+regulation\s+of\s+(?P<target>\bgenes?\b)",
    re.I,
)


# A request that names both granularities while saying it has not chosen one.
# Each part is required in the same sentence, so "not sure which tool" alone,
# or a sentence naming one granularity, never qualifies.
_UNDECIDED = re.compile(
    r"\b(?:not|haven't|hasn't|have\s+not|has\s+not)\s+(?:yet\s+)?decided\b|"
    r"\bundecided\b|\bnot\s+sure\s+(?:whether|if)\b|"
    r"還沒(?:有)?決定|尚未決定|不確定(?:要|是)",
    re.I,
)
_AGGREGATE_ALTERNATIVE = re.compile(
    r"\bcohort\b|\baggregate\b|\bshared\b|\bone\s+(?:[\w-]+\s+){0,3}network\b|"
    r"整群|群體|共用|整體",
    re.I,
)
_SAMPLE_ALTERNATIVE = re.compile(
    r"\bper[- ](?:sample|patient|subject|person|individual)\b|"
    r"\b(?:each|every)\s+(?:sample|patient|subject|person|individual)\b|"
    r"\bsample[- ]specific\b|每位|每個|各自",
    re.I,
)


@dataclass(frozen=True)
class InputMention:
    artifact: str
    status: str
    text_span: str


@dataclass(frozen=True)
class RegulatoryRoleMention:
    regulator_type: str
    target_type: str
    entity_types: tuple[str, str]
    text_span: str


def _scoped_clauses(task: str):
    """A comma alone does not end a historical scope."""
    for sentence in re.split(r"[。！？!?;；\n]|\.(?:\s|$)", task):
        scope = "current"
        for clause in re.split(r"[,，]|(?=\b(?:now|currently|but)\b|現在|目前|但現在)", sentence, flags=re.I):
            if _HISTORY.search(clause):
                scope = "historical"
            elif _CURRENT.search(clause):
                scope = "current"
            yield clause, scope


def input_mentions(task: str) -> tuple[InputMention, ...]:
    """Retain temporal scope across comma clauses, resetting at sentence ends."""
    mentions = []
    for clause, scope in _scoped_clauses(task):
        for artifact, pattern in INPUT_PATTERNS.items():
            for match in re.finditer(pattern, clause, re.I):
                prefix = clause[:match.start()]
                status = scope
                if _UNCERTAIN.search(prefix):
                    status = "uncertain"
                elif _NEGATED.search(prefix):
                    status = "negated"
                elif _OUTPUT.search(prefix):
                    status = "proposed_output"
                elif (
                    _PROPOSAL.search(prefix)
                    and not _CURRENT.search(prefix)
                    and not _REQUEST_FRAMING.search(prefix)
                ):
                    status = "uncertain"
                mentions.append(InputMention(artifact, status, match.group()))
    return tuple(mentions)


# Log 321: a role the clause then calls insufficient is the alternative the
# user rejects, not the one asked for: "A TF-gene network alone misses the
# post-transcriptional layer" narrowed a TF and miRNA request to TF only.
_INSUFFICIENT_AFTER = re.compile(
    r"\b(?:alone|by\s+itself|on\s+its\s+own)\b|"
    r"\b(?:miss(?:es|ed)?|lacks?|ignor(?:es|ed)|overlook(?:s|ed)?|leaves?\s+out|fails?\s+to|"
    r"(?:is|are|was|were)\s+not\s+enough|(?:isn't|aren't)\s+enough|(?:is|are)\s+insufficient|"
    r"would\s+(?:miss|average\s+away|lose|ignore))\b|單獨|不足|遺漏|忽略|漏掉",
    re.I,
)


def _rejected_role(clause: str, match) -> bool:
    return bool(_NEGATED.search(clause[:match.start()]) or _INSUFFICIENT_AFTER.search(clause[match.end():]))


def regulatory_role_mentions(task: str) -> tuple[RegulatoryRoleMention, ...]:
    """Return only explicit current regulator-to-target role phrases."""
    mentions = []
    for clause, scope in _scoped_clauses(task):
        if scope != "current":
            continue
        coordinated = []
        for match in _COORDINATED_REGULATORY_ROLE_PAIR.finditer(clause):
            if _rejected_role(clause, match):
                continue
            coordinated.append(match.span())
            for group in ("first", "second"):
                regulator = _normalize_regulator(match.group(group))
                mentions.append(RegulatoryRoleMention(
                    regulator_type=regulator,
                    target_type="gene",
                    entity_types=(regulator, "gene"),
                    text_span=match.group(0),
                ))
        for match in _REGULATORY_ROLE_PAIR.finditer(clause):
            if any(start <= match.start() and match.end() <= end for start, end in coordinated):
                continue
            if _rejected_role(clause, match):
                continue
            regulator = _normalize_regulator(match.group("regulator"))
            mentions.append(RegulatoryRoleMention(
                regulator_type=regulator,
                target_type="gene",
                entity_types=(regulator, "gene"),
                text_span=match.group(0),
            ))
    return tuple(mentions)


def _normalize_regulator(regulator_text: str) -> str:
    regulator_text = regulator_text.casefold()
    return "tf" if (
        regulator_text.startswith("tf")
        or regulator_text.startswith("transcription")
        or regulator_text == "轉錄因子"
    ) else "mirna"


def has_explicit_advice_intent(task: str) -> bool:
    """Whether the request explicitly asks for advice or a recommendation."""
    return _EXPLICIT_ADVICE_INTENT.search(task) is not None


def granularity_left_open(task: str) -> bool:
    """Whether one sentence names both granularities and says neither is chosen."""
    return any(
        _UNDECIDED.search(sentence)
        and _AGGREGATE_ALTERNATIVE.search(sentence)
        and _SAMPLE_ALTERNATIVE.search(sentence)
        for sentence in re.split(r"[。！？!?;；\n]|\.(?:\s|$)", task)
    )
