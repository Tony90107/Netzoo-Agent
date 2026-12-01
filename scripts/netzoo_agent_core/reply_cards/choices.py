"""The question a reply asks, as ordered options.

Every builder here takes its candidates from the same typed decision and the
same registry helpers the reply renderer used, so a card never offers a
workflow the text did not. Options are ordered by, in turn:

1. a recommendation grounded in what the request stated -- the only option
   ever marked ``Recommended``;
2. how many typed dimensions of the request (regulators, scale, result) the
   workflow's registered output misses -- an option that misses none while
   every other misses one is marked ``Best match``;
3. whether it needs an input the request left out;
4. registry order.

Anything related that cannot run here is returned separately as unavailable,
with the reason, never mixed into the options.
"""

from __future__ import annotations



from .phrases import clip

__all__ = [
]

# Three wrapped terminal lines: what you get, how it differs, when to pick it.
_DESCRIPTION_LIMIT = 200


def describe(parts, ranks=None) -> str:
    """Short fragments joined by ' · ' within a budget, shown in the order given.

    Fragments are kept in priority order: `ranks` (lower first, one per part),
    else the order given. A fragment that does not fit is skipped, and a
    shorter one after it may still fit.
    """
    texts = [" ".join((part or "").split()).rstrip(".") for part in parts]
    order = sorted(range(len(texts)), key=lambda i: (ranks[i] if ranks else 0, i))
    kept: list[int] = []
    for index in order:
        part = texts[index]
        if not part:
            continue
        if sum(len(texts[i]) + 3 for i in kept) + len(part) <= _DESCRIPTION_LIMIT:
            kept.append(index)
        elif not kept:
            texts[index] = clip(part, _DESCRIPTION_LIMIT)
            kept.append(index)
    return " · ".join(texts[i][:1].upper() + texts[i][1:] for i in sorted(kept))


_REGULATOR_LABELS = {
    ("tf",): "Transcription factors only",
    ("mirna",): "miRNAs only",
    ("mirna", "tf"): "Both TFs and miRNAs",
}


