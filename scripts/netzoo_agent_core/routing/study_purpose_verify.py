"""Deterministic verification of a model-proposed study purpose (Log 355).

Log 341: offered a list of conditions, the model quoted the request's goal
sentence for whichever it chose, the control request included. Log 354: the
same happens with study purposes -- unverified, the model's conclusions were
wrong 129 times in 387 proposals, mostly "regulator_change" for any request
naming TFs. A proposal therefore stands only on its own quote:

- the quote is in the request;
- it contains a cue word for the value it supports (the lists are loose: they
  reject a generic goal sentence, they do not decide the value);
- the cue is not negated before or after it in its clause, and is not "cause"
  as a noun (the word witnesses' _negated, PN and CN);
- "predict the target genes" is network inference, not prediction;
- a regulator change needs a regulator noun and a change ("regulatory
  network" names none);
- groups need a contrast, and a paired design is not two data types from the
  same samples or a technical pairing (paired-end reads, batches);
- Log 357 (b'): "the same" alone does not make two data types a design --
  only a time point or a condition does ("paired RNA-seq and methylation from
  the same resections" is one condition); and groups are not groups when the
  sentence splits the same individuals between the conditions ("organoids from
  10 donors were each split into an IL-22 well and a vehicle well");
- Log 361: a technical term (paired-end reads, omics layers, normalization,
  batches, lanes, litters, sites) vetoes a design only when it is what the
  quote pairs or groups, not when it stands beside a real design;
- Log 359 (b''): a quote that sets out to show a cause supports no other
  conclusion ("show that immune co-expression changes drive motor neuron
  loss" is not a group difference), and an individual change needs a change,
  an extreme or a ranking besides the individuals ("each subject's network
  built so the team can browse them" asks for none);
- a group difference needs a verified design.

What survives is the StudyPurpose the reply layer reads; nothing here selects,
ranks or removes a workflow.
"""

from __future__ import annotations

import re


__all__ = []

_I = re.I


def _locate(task: str, quote: str) -> tuple[int, int] | None:
    """(start, end) of the quote in the request, ignoring case and spacing, or None."""
    quote = quote.strip().strip('"“”').strip()
    if not quote:
        return None
    index = task.find(quote)
    if index >= 0:
        return index, index + len(quote)
    pattern = r"\s+".join(re.escape(word) for word in quote.split())
    match = re.search(pattern, task, _I)
    return (match.start(), match.end()) if match else None


