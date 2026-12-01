"""How compatible capabilities are ordered once more than one still fits.

Split out of `outcome_matching` when that module passed the reviewable-size
limit, at a real seam rather than a convenient cut. Everything here is a
*preference*: each candidate it orders has already been found compatible, and
what these express is which of them the system leans toward when the request
does not say. `match_requested_outcome` decides separately whether a preference
is allowed to make an answer exact -- keeping that decision away from the
preferences themselves is the reason they live apart.

Nothing outside this module imports them, and nothing here reaches past the
registry and contract types, so it sits below the rest of routing with no cycle.
"""

from __future__ import annotations




__all__: list[str] = []

#: The closed-vocabulary value meaning the request did not decide.
_UNKNOWN = "unknown"


