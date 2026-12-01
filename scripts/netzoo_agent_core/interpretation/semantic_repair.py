"""Bounded reviewer diagnostics, never a shortcut around semantic validation."""
from collections.abc import Mapping



def semantic_payload(result):
    """Keep invalid function arguments for review, transiently and without logging."""
    if not isinstance(result, dict) or "parsed" not in result:
        return result, None
    raw = result.get("raw")
    if result.get("parsed") is not None:
        return result["parsed"], raw
    calls = getattr(raw, "tool_calls", None) or []
    # Type-check every raw provider value before indexing it, so a malformed
    # tool call stays a reported decoding failure rather than a TypeError.
    if len(calls) == 1 and isinstance(calls[0], Mapping) and isinstance(calls[0].get("args"), Mapping):
        return calls[0]["args"], raw
    error = result.get("parsing_error")
    if isinstance(error, BaseException):
        raise error
    raise ValueError("Semantic structured output could not be decoded")


