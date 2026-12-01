"""Deterministic routing when the configured provider cannot respond."""

from __future__ import annotations



__all__: list[str] = []


def _is_fatal_exception(error: BaseException) -> bool:
    return isinstance(error, (KeyboardInterrupt, SystemExit, GeneratorExit))
