"""Whether a refusal has a verified reason (couldn't-match-2026-11-18).

`wanted` says when a DECLINE has no verified reason (a full gap, or every declined part a layer-2 line); its card
then says what was checked rather than "cannot". The general-knowledge background paragraph the older routing path
wrote beside such a refusal went with that path (architecture repair 4.4, 2026-11-30).
"""

from __future__ import annotations


__all__ = [ "wanted"]

def wanted(core) -> bool:
    """A DECLINE with no verified reason: a full gap, or every declined part a layer-2 line."""
    from .reason_layers import is_unmatched

    if core is None or core.kind != "DECLINE":
        return False
    if core.basis == "full_gap":
        return True
    if core.basis == "lean":  # the lean decider: only an R2/R3/R5 refusal has a verified reason
        return not ((core.evidence or {}).get("lean") or {}).get("verified")
    return bool(core.declined) and all(is_unmatched(part.line or "") for part in core.declined)


