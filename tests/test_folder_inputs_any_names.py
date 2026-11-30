"""A user's folder is found by what its files hold, whatever the folder and files are called (2026-11-27).

The case that exposed it was SNAIL -> LIONESS-PANDA -> PORCUPINE on data/porcupine-demo-ov, but nothing here may
depend on that folder: every test builds its own folder with names that carry no role word for the matrix.
- SNAIL's matrix is the one of a complete PANDA set whose genes validate against the priors beside it.
- A file whose name says it is a GMT, motif or PPI input is not offered for, or bound to, a step that does not take it.
- A bare file name is read in the one folder the request names when the file is there.
- "demo" or "toy" inside a path or file name is not a demo request.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import netzoo_agent as agent  # noqa: E402
from netzoo_agent_core.interpretation.input_bindings import request_input_bindings  # noqa: E402

VALID = ROOT / "data" / "auto-check-valid"


@pytest.fixture
def cohort(tmp_path, monkeypatch):
    """The user's folder: a count matrix named without "expression", priors, and a gene-set file."""
    folder = tmp_path / "study-demo-2026"  # "demo" in the folder name must not make this a demo request
    folder.mkdir()
    shutil.copy(VALID / "expression.tsv", folder / "cohort_raw.tsv")
    shutil.copy(VALID / "motif.tsv", folder / "tf_motif.tsv")
    shutil.copy(VALID / "ppi.tsv", folder / "string_ppi.tsv")
    (folder / "reactome.gmt").write_text("SET_A\tna\tTP53\tMYC\n", encoding="utf-8")
    # The tests' gene authority is empty and offline, so every gene is "unverified"; the content check stands in for
    # the real one by passing exactly the set whose matrix is the count table (as the app's check does on real IDs).
    import netzoo_agent_core.data.bundles as bundles

    monkeypatch.setattr(bundles, "_inspect_panda_inputs_impl",
                        lambda expression, motif, ppi, mirna="", **_: ("", Path(expression).name == "cohort_raw.tsv", None))
    return folder


def _evidence(task, action):
    decision = agent.TaskDecision(action=action, in_scope=True, should_execute=True, confidence=0.99, reason="x")
    plan = agent.build_workflow_plan(decision, task, profile=agent.UserProfile(profile_id="alice"),
                                     retrieved_episodes=[])
    return {item.field: item for item in plan.evidence}


def test_snail_finds_the_matrix_of_a_validated_set_by_content(cohort):
    evidence = _evidence(f"Normalize the raw counts in {cohort} with SNAIL.", "normalize_expression")
    assert evidence["expression_file"].value.endswith("cohort_raw.tsv")
    assert evidence["expression_file"].status == "discovered"


def test_files_named_for_other_steps_are_not_offered_as_this_steps_inputs(cohort):
    task = (f"Raw counts for 30 tumours; which pathways vary most? The files are in {cohort} "
            "(tf_motif.tsv, string_ppi.tsv, reactome.gmt), with the counts.")
    snail = _evidence(task, "normalize_expression")["expression_file"]
    assert snail.value.endswith("cohort_raw.tsv") and not any(c.endswith((".gmt", "motif.tsv", "ppi.tsv"))
                                                               for c in snail.candidates)
    lioness = _evidence(task, "run_lioness_panda")
    assert not str(lioness["expression_file"].value or "").endswith(".gmt")
    assert lioness["motif_file"].value.endswith(f"{cohort.name}/tf_motif.tsv")


def test_a_bare_name_is_read_in_the_named_folder_only_when_the_file_is_there(cohort):
    bindings = request_input_bindings(f"They are in {cohort} (tf_motif.tsv and string_ppi.tsv).",
                                      ("motif_file", "ppi_file"))
    assert bindings.directory == cohort.resolve()
    assert bindings.values["motif_file"].endswith(f"{cohort.name}/tf_motif.tsv")
    absent = request_input_bindings(f"They are in {cohort} (other_motif.tsv).", ("motif_file",))
    assert absent.values["motif_file"] == "other_motif.tsv"  # not there: left as written, never invented


def test_demo_in_a_folder_name_does_not_bring_in_toy_data(cohort):
    evidence = _evidence(f"Use the files in {cohort}.", "run_panda")
    used = [item.value for item in evidence.values() if item.value]
    assert not any("/data/" in str(value) and "toy" in str(value) for value in used)
    assert evidence["expression_file"].value.endswith("cohort_raw.tsv")


# R15c: before asking for input files, a folder in data/ that answers them is offered (any folder name).
CHAIN = ["NORMALIZE-EXPRESSION", "LIONESS-PANDA", "PORCUPINE"]
FILE_GAPS = ["motif", "ppi", "gmt", "count"]


@pytest.fixture
def workspace(tmp_path, monkeypatch, cohort):
    """A project root whose data/ holds the user's folder under an arbitrary name."""
    import netzoo_agent_core.settings as settings

    data = tmp_path / "root" / "data"
    data.mkdir(parents=True)
    shutil.copytree(cohort, data / "lab-batch-7")
    monkeypatch.setattr(settings, "PROJECT_ROOT", tmp_path / "root")
    monkeypatch.setattr(settings, "TEST_DATA_MODE", False)
    return data


def test_a_folder_answering_every_file_gap_is_offered_and_yes_chooses_it(workspace):
    from netzoo_agent_core.lean.local_inputs import FOUND_HEAD, adjust, with_chosen_folder

    gaps, record, question = adjust("Counts from 30 tumours; which pathways vary?", CHAIN, FILE_GAPS)
    assert gaps == FILE_GAPS and question.startswith(FOUND_HEAD)
    assert "lab-batch-7" in question and "cohort_raw.tsv" in question and "reactome.gmt" in question
    assert "Use this folder? Reply yes, or give the paths of your own files." in question
    assert with_chosen_folder(question, "yes").endswith(f"use the files in {record['offered_folders'][0]}")
    assert with_chosen_folder(question, "No, my files are elsewhere") == "No, my files are elsewhere"
    assert with_chosen_folder("Do you have a GMT file?", "yes") == "yes"  # no offer, nothing chosen


def test_the_folder_named_in_the_reply_answers_the_file_gaps_from_its_files(workspace):
    from netzoo_agent_core.lean.local_inputs import adjust

    gaps, record, question = adjust(f"Counts; use the files in {workspace / 'lab-batch-7'}", CHAIN, [*FILE_GAPS, "groups"])
    assert gaps == ["groups"] and question is None  # files answer the file gaps; the rest is still asked
    assert set(record["answered_by_files"]) == set(FILE_GAPS)


def test_two_fitting_folders_are_a_choice_and_a_bare_yes_picks_neither(workspace):
    from netzoo_agent_core.lean.local_inputs import adjust, with_chosen_folder

    shutil.copytree(workspace / "lab-batch-7", workspace / "lab-batch-8")
    _gaps, record, question = adjust("Counts; which pathways vary?", CHAIN, FILE_GAPS)
    assert len(record["offered_folders"]) == 2 and "Reply with the folder to use" in question
    assert with_chosen_folder(question, "yes") == "yes"


def test_a_folder_without_a_gene_set_file_is_not_offered_for_porcupine(workspace):
    from netzoo_agent_core.lean.local_inputs import adjust

    (workspace / "lab-batch-7" / "reactome.gmt").unlink()
    assert adjust("Counts; which pathways vary?", CHAIN, FILE_GAPS) == (FILE_GAPS, None, None)


def test_shipped_toy_folders_are_never_offered_in_planning_mode():
    from netzoo_agent_core.data.discovery import is_shipped_data
    from netzoo_agent_core.lean.local_inputs import adjust

    _gaps, record, _question = adjust("Run PORCUPINE on my networks", ["PORCUPINE"], ["gmt", "per_sample"])
    assert not any(is_shipped_data(folder) for folder in (record or {}).get("offered_folders", []))


def test_a_folder_or_another_steps_file_is_never_the_normalization_matrix(cohort):
    from netzoo_agent_core.normalization_request import _request_paths

    goal = "Previous NetZoo goal: Raw counts from 30 tumours.\nUser follow-up: "
    assert "expression_file" not in _request_paths(goal + f"yes, use the files in {cohort}")
    assert _request_paths(goal + f"in {cohort} (tf_motif.tsv, reactome.gmt) and cohort_raw.tsv") == {
        "expression_file": "cohort_raw.tsv"}
    assert _request_paths("Normalize /data/counts.tsv with SNAIL") == {"expression_file": "/data/counts.tsv"}


def test_the_one_folder_offer_gets_a_use_it_button_and_nothing_else_does():
    from netzoo_agent_core.contracts.core_decision import CoreDecision, FactQuestion
    from netzoo_agent_core.lean.local_inputs import FOUND_HEAD
    from netzoo_agent_core.reply_cards.answer_buttons import folder_offer_choices

    def ask(question):
        return CoreDecision(kind="ASK", basis="lean", workflows=CHAIN, facts=[FactQuestion(question=question,
                                                                                            workflows=CHAIN)])

    one = f"{FOUND_HEAD}\n- data/lab-batch-7: cohort_raw.tsv (count matrix, 3 samples)\nUse this folder? Reply yes, or give the paths of your own files."
    choices = folder_offer_choices(ask(one))
    assert [(o.label, o.answer) for o in choices.options] == [("Yes, use data/lab-batch-7", "yes")]
    assert choices.allow_other  # the user's own paths
    two = one.replace("\nUse this folder?", "\n- data/lab-batch-8: other.tsv (count matrix, 3 samples)\nUse this folder?")
    # 2026-11-28: several folders get one button each, naming its folder (a bare "yes" would not say which).
    assert [(o.label, o.answer) for o in folder_offer_choices(ask(two)).options] == [
        ("Use data/lab-batch-7", "use the files in data/lab-batch-7"),
        ("Use data/lab-batch-8", "use the files in data/lab-batch-8")]
    assert folder_offer_choices(ask("Before anything runs, please tell me:\n- a TF-motif prior (do you have one?)")) is None
