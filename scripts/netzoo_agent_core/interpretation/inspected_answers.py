"""Replies for advice drawn from a named folder's file contents (Log 154)."""

from __future__ import annotations


__all__ = ["above_closing",]

_NOT_INSPECTED = "No files were inspected and no analysis ran."


def above_closing(text: str, block: str) -> str:
    """`block` as its own paragraph above the closing one.

    The closing paragraph may begin with another closing sentence ("This is
    workflow guidance only; ..."); splitting it put an added paragraph
    between the two (Test 6, 2026-10-03).
    """
    paragraphs = text.split("\n\n")
    closing = next((i for i, part in enumerate(paragraphs) if _NOT_INSPECTED in part), None)
    if closing is None:
        return text + "\n\n" + block
    return "\n\n".join([*paragraphs[:closing], block, *paragraphs[closing:]])


