"""What namespace a column of identifiers is in, read from the values alone (no gene database lookup).

Split out of tables.py (2026-12-07), which every input check reads through; tables.py re-exports both names.
"""

from __future__ import annotations

import re

__all__ = ["_identifier_namespace", "_namespace_union"]

_ENSEMBL_GENE = re.compile(r"^ENS[A-Z0-9]*G[0-9]+(?:\.[0-9]+)?(?:_PAR_Y)?$", re.I)  # GENCODE Y copy
_ENSEMBL_TRANSCRIPT = re.compile(r"^ENS[A-Z0-9]*T[0-9]+(?:\.[0-9]+)?(?:_PAR_Y)?$", re.I)
_SYMBOL_LIKE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
# High enough that a genuinely mixed file stays opaque, low enough that a
# handful of spreadsheet-mangled labels do not disable the whole axis.
_DOMINANT_NAMESPACE_RATIO = 0.9
_DOMINANT_NAMESPACE_MIN_IDENTIFIERS = 10


def _identifier_namespace(values: object) -> str:
    """Infer a conservative identifier namespace from observed values.

    This is intentionally a namespace observation, not an online gene database
    lookup. Numeric IDs may be Entrez IDs, and symbol-like IDs may belong to a
    non-human organism or a project-local namespace.
    """
    identifiers = [str(value).strip() for value in values if str(value).strip()]
    if not identifiers:
        return "unknown"
    if all(_ENSEMBL_GENE.fullmatch(value) for value in identifiers):
        return "ensembl_gene"
    if all(_ENSEMBL_TRANSCRIPT.fullmatch(value) for value in identifiers):
        return "ensembl_transcript"
    if all(value.isdigit() for value in identifiers):
        return "numeric_identifier"
    if all(_SYMBOL_LIKE.fullmatch(value) for value in identifiers):
        return "symbol_like"
    if any(
        _ENSEMBL_GENE.fullmatch(value) or _ENSEMBL_TRANSCRIPT.fullmatch(value)
        for value in identifiers
    ):
        return "mixed_ensembl"
    # A real expression matrix routinely carries a few corrupted labels -- the
    # classic case is a spreadsheet rewriting MARCH7 or SEPT9 as a date serial.
    # Treating the whole axis as unresolvable because of them means the other
    # thousand genes go unverified and the corrupted ones are never named. Keep
    # the dominant namespace so each outlier is reported on its own merits.
    symbol_like = sum(
        1 for value in identifiers if _SYMBOL_LIKE.fullmatch(value)
    )
    if (
        len(identifiers) >= _DOMINANT_NAMESPACE_MIN_IDENTIFIERS
        and symbol_like / len(identifiers) >= _DOMINANT_NAMESPACE_RATIO
    ):
        return "symbol_like"
    return "opaque"


def _namespace_union(*namespaces: str) -> str:
    values = {value for value in namespaces if value and value != "unknown"}
    if not values:
        return "unknown"
    return next(iter(values)) if len(values) == 1 else "mixed"
