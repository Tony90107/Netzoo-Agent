"""Closed-menu judgment phase 1: the reader's contract (spec 2026-10-18, section 3.1).

No model calls: the strict wire schema, the menu it is shown, the sentences and numbers code lists for it, the
verbatim-quote check, and the code that turns a wire payload into the `MenuReading` that `decide_menu` reads.
"""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))



def blank_said() -> dict:
    return {"quote": "", "status": "not_stated", "basis": None, "value": None, "values": []}


def said(value, quote, basis="explicit") -> dict:
    return {"quote": quote, "status": "stated", "basis": basis, "value": value, "values": []}


def doubt(values, quote, status="unsure") -> dict:
    return {"quote": quote, "status": status, "basis": None, "value": None, "values": list(values)}


def result(names="nothing", quote="", value=None, kind=None, values=(), outside="") -> dict:
    return {"quote": quote, "names": names, "value": value, "kind": kind, "values": list(values),
            "outside_name": outside}


def number(what="other", layer="unspecified", workflow="unspecified", control="unregistered", alternative=False,
           unit=""):
    return {"unit": unit, "what": what, "layer": layer, "workflow": workflow, "control": control,
            "alternative": alternative}


def sentence(doubt_quote="", about="none", values=(), workflow="unspecified", control="none") -> dict:
    return {"doubt": bool(doubt_quote), "quote": doubt_quote, "about": about, "workflow": workflow,
            "control": control, "values": list(values)}


# --- the schema, the menu and the layout ----------------------------------------------------------------------------

def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _enum_values(node, defs) -> int:
    """Enum values as OpenAI counts them for one schema: every occurrence, with each $ref expanded."""
    if isinstance(node, dict):
        if "$ref" in node:
            return _enum_values(defs[node["$ref"].rsplit("/", 1)[1]], defs)
        return len(node.get("enum", ())) + sum(_enum_values(v, defs) for k, v in node.items() if k != "$defs")
    if isinstance(node, list):
        return sum(_enum_values(v, defs) for v in node)
    return 0


# --- verbatim quotes -----------------------------------------------------------------------------------------------

TASK = ("We have RNA-seq from 64 kidney biopsies and a TF motif prior. I’m not sure whether the samples are "
        "pooled cells or single cells. Build a separate network for each patient.")


# --- wire -> MenuReading -------------------------------------------------------------------------------------------


