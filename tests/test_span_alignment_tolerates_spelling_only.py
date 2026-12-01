"""A quote may be spelled differently from the request. It may not say more.

A request with a transposed letter used to make a correct quote impossible: the
model writes `regulator`, the user typed `regualtor`, nothing matches, and a
reading that was right is discarded whole. Every misspelled trial of a live
round was lost that way.

What makes this hard is that the obvious fix does not work. `network` ->
`regulatory network` is at least as similar as `regualtor` -> `regulator`, so a
similarity threshold loose enough to rescue the typo also admits a qualifier the
user never wrote -- and that qualifier is what picks the capability. The two
axes have to be separated structurally, not by a number.

The separation rests on four things, and each has its own tests below because
losing any one of them turns this into the threshold it was written to avoid:
alignment is word-by-word against a contiguous run, the distance allowed shrinks
with the word, two domain words are never each other's typo, and non-ASCII words
get no tolerance at all.
"""
from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))



#: The reported hard failure, verbatim: `regualtor` and `toosl` are transposed.
PHENOMENON_A = "if i want to get sample specific mi-rna regualtor network, what toosl do i need?"


# --- A1: the failure this exists to fix ---------------------------------------


# --- A2: the negative control, where relaxing could become blindness ----------


# --- A3: alignment only ever adds ---------------------------------------------


# --- A4: two domain words are never each other's typo -------------------------


# --- A5: tolerance is a latin-script idea -------------------------------------


# --- the length rule ----------------------------------------------------------


