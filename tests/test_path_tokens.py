"""Log 191: a folder called `bonobo-toy` does not name BONOBO."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.routing.path_tokens import is_path_token, without_path_tokens  # noqa: E402


@pytest.mark.parametrize("token", [
    "data/bonobo-toy/", "data/bonobo-toy/expression.tsv", "./panda/", "../otter-run/x",
    "/abs/giraffe", "~/cobra/", "prior-puma.tsv", "data/lioness-toy", "results/dragon.tsv.",
])
def test_paths_are_recognised(token):
    assert is_path_token(token)


@pytest.mark.parametrize("token", ["PANDA/PUMA", "TF/gene", "tumor/normal", "and/or", "LIONESS-PANDA", "BONOBO"])
def test_words_joined_by_a_slash_are_not_paths(token):
    assert not is_path_token(token)


def test_path_tokens_are_blanked_and_words_kept():
    text = "Run PANDA/PUMA on (data/bonobo-toy/expression.tsv) and `data/giraffe-toy/`."

    assert without_path_tokens(text) == "Run PANDA/PUMA on ( ) and ` `."


