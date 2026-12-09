"""Inputs by content and the request's chain for all six packages (2026-11-28, second round).

User: the agent should find the right inputs by what the files hold, not only by their names -- a wrongly named file
whose content is right is still used -- and the chain from preparation to result should work for every workflow, not
only for SNAIL -> LIONESS-PANDA -> PORCUPINE.

- Several unnamed roles, or files named for a role that do not fit, are filled from the folder's contents when
  exactly one assignment validates; a tie is left for the user.
- Each finished step hands what it made to the next step that reads it: SNAIL's matrix, SPONGE's priors, LIONESS-PANDA's
  and SCORPION's networks; a preparation step between them keeps the earlier output waiting (SNAIL -> SPONGE ->
  LIONESS-PANDA), and a chain that starts with SPONGE keeps the user's folder for the step after it.
- A fitting folder in data/ is offered for SCORPION plans, for plans whose priors SPONGE builds (only the matrix is
  needed) and for SNAIL alone; bulk, mutation and normalized matrices are not offered where they do not fit.
No test depends on data/porcupine-demo-ov: folders are built in tmp_path.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.data.bundles import _shape_roles, discover_coherent_bundles, looks_single_cell  # noqa: E402

VALID = ROOT / "data" / "auto-check-valid"
PORCUPINE_TOY = ROOT / "data" / "porcupine-toy"


def _copy(folder: Path, pairs: dict[str, Path]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, source in pairs.items():
        shutil.copy(source, folder / name)
    return folder


def _only_bundle(action: str, folder: Path):
    bundles = discover_coherent_bundles(action, folder, {})
    return bundles[0] if len(bundles) == 1 else None


# --- content, not names ---------------------------------------------------------------------------------------------


def test_first_lines_say_which_roles_a_table_can_take():
    assert _shape_roles(VALID / "expression.tsv") == {"expression_file", "cell_expression_file"}
    assert _shape_roles(VALID / "motif.tsv") == {"motif_file", "ppi_file"}
    assert _shape_roles(PORCUPINE_TOY / "lioness_panda_network.txt") == {"sample_network_file"}  # space separated
    assert _shape_roles(PORCUPINE_TOY / "pathways.gmt") == {"pathway_file"}


def test_three_files_with_names_that_say_nothing_are_matched_by_content(tmp_path):
    folder = _copy(tmp_path / "batch", {"a.tsv": VALID / "expression.tsv", "b.tsv": VALID / "motif.tsv",
                                         "c.tsv": VALID / "ppi.tsv"})
    bundle = _only_bundle("run_panda", folder)
    assert bundle is not None
    assert {field: Path(value).name for field, value in bundle.values.items()} == {
        "expression_file": "a.tsv", "motif_file": "b.tsv", "ppi_file": "c.tsv"}
    assert "verified from file contents" in bundle.reason


def test_files_named_for_the_wrong_role_are_used_for_the_role_their_content_fits(tmp_path):
    # The motif prior is saved as ppi.tsv and the PPI as motif.tsv: the names fit, the set does not validate.
    folder = _copy(tmp_path / "swapped", {"expression.tsv": VALID / "expression.tsv",
                                           "ppi.tsv": VALID / "motif.tsv", "motif.tsv": VALID / "ppi.tsv"})
    bundle = _only_bundle("run_lioness_panda", folder) or _only_bundle("run_panda", folder)
    assert bundle is not None
    assert Path(bundle.values["motif_file"]).name == "ppi.tsv"
    assert Path(bundle.values["ppi_file"]).name == "motif.tsv"


def test_porcupine_inputs_without_role_names_or_a_gmt_suffix_are_found(tmp_path):
    folder = _copy(tmp_path / "porc", {"run7.txt": PORCUPINE_TOY / "lioness_panda_network.txt",
                                        "sets.txt": PORCUPINE_TOY / "pathways.gmt"})
    import netzoo_agent_core.settings as settings

    old, settings.TEST_DATA_MODE = settings.TEST_DATA_MODE, True  # toy gene labels (GENE01...)
    try:
        bundle = _only_bundle("run_porcupine", folder)
    finally:
        settings.TEST_DATA_MODE = old
    assert bundle is not None
    assert Path(bundle.values["sample_network_file"]).name == "run7.txt"
    assert Path(bundle.values["pathway_file"]).name == "sets.txt"


def test_two_files_that_both_fit_are_a_choice_never_a_pick(tmp_path):
    folder = _copy(tmp_path / "tie", {"a.tsv": VALID / "expression.tsv", "a2.tsv": VALID / "expression.tsv",
                                       "b.tsv": VALID / "motif.tsv", "c.tsv": VALID / "ppi.tsv"})
    assert _only_bundle("run_panda", folder) is None


def test_a_file_that_fits_no_role_is_never_used(tmp_path):
    folder = _copy(tmp_path / "short", {"a.tsv": VALID / "expression.tsv", "b.tsv": VALID / "motif.tsv"})
    (folder / "c.tsv").write_text("just some notes\nnothing tabular here\n", encoding="utf-8")
    assert _only_bundle("run_panda", folder) is None


def test_a_bulk_matrix_is_never_a_single_cell_matrix_but_a_10x_folder_is(tmp_path):
    assert not looks_single_cell(VALID / "expression.tsv")
    assert looks_single_cell(ROOT / "data" / "scorpion-toy" / "counts_10x")
    sparse = tmp_path / "cells.tsv"
    sparse.write_text("gene\tc1\tc2\tc3\tc4\nTP53\t0\t0\t3\t0\nMYC\t0\t5\t0\t0\n", encoding="utf-8")
    # Phase 6 (2026-12-01): sparse values alone are not cells; the columns must be cells -- listed beside it (cell
    # metadata) or barcode-like.
    assert not looks_single_cell(sparse)
    (tmp_path / "cells_meta.tsv").write_text("cell\tdonor\nc1\td1\nc2\td1\nc3\td2\nc4\td2\n", encoding="utf-8")
    assert looks_single_cell(sparse)
    barcodes = tmp_path / "bc" / "cells.tsv"
    barcodes.parent.mkdir()
    barcodes.write_text("gene\tAAACCTGAGAAACCAT-1\tAAACCTGAGAAACCGC-1\nTP53\t0\t3\nMYC\t0\t0\n", encoding="utf-8")
    assert looks_single_cell(barcodes)
    mutations = tmp_path / "mut.tsv"
    mutations.write_text("gene\ts1\ts2\ts3\nTP53\t0\t1\t0\nMYC\t0\t0\t1\n", encoding="utf-8")
    assert not looks_single_cell(mutations)


# --- the chain, for every handoff the six packages allow -------------------------------------------------------------

import netzoo_agent as agent  # noqa: E402
from netzoo_agent_core.cli.chain_steps import DATA_FOLDER, next_parameters, produced, produced_input  # noqa: E402
from netzoo_agent_core.cli.follow_up import build_next_turn_prompt, build_workflow_continuation  # noqa: E402
from netzoo_agent_core.contracts import ToolExecutionResult, WorkflowPlan  # noqa: E402
from netzoo_agent_core.contracts.interaction import ContextualReplyResolution, FollowUpContext  # noqa: E402


def _decision(**fields):
    return agent.TaskDecision(in_scope=True, should_execute=True, confidence=1.0, reason="x", **fields)


def _completed(decision, workflow):
    plan = WorkflowPlan(workflow=workflow, objective="o", status="ready", decision=decision.model_dump())
    result = ToolExecutionResult(action=decision.action, status="success", summary="ok")
    return build_next_turn_prompt({"plan": plan.model_dump(), "tool_results": [result.model_dump()],
                                   "evaluation": {"status": "completed"}, "semantic_goal": {}})


def _accept(prompt):
    context = FollowUpContext(prior_user_goal="continue", prompt_kind="recommended_workflow", prompt_question="q",
                              continuation_action=prompt.continuation_action)
    resolution = ContextualReplyResolution(kind="accept_workflow", reason="continue",
                                           selected_action=prompt.continuation_action)
    return build_workflow_continuation(prompt, context, resolution, "continue")


@pytest.fixture
def toy_genes(monkeypatch):
    import netzoo_agent_core.settings as settings

    monkeypatch.setattr(settings, "TEST_DATA_MODE", True)  # the toy networks use placeholder gene labels


def test_what_each_step_makes_is_read_from_its_own_fields():
    # 2026-11-30: a table output is also DIMENSION-REDUCTION's table_file
    assert produced(_decision(action="normalize_expression", output_file="o/n.tsv")) == {
        "expression_file": "o/n.tsv", "table_file": "o/n.tsv"}
    assert produced(_decision(action="build_priors", output_dir="o/p")) == {
        "motif_file": "o/p/motif_prior.tsv", "ppi_file": "o/p/ppi_prior.tsv"}
    assert produced(_decision(action="run_scorpion", output_dir="o/s")) == {
        "sample_network_file": "o/s/scorpion_networks.tsv", "table_file": "o/s/scorpion_networks.tsv"}
    assert produced(_decision(action="run_panda", output_file="o/panda.tsv")) == {}  # one aggregate network


def test_after_scorpion_porcupine_gets_its_networks_and_the_gmt_from_the_users_folder(tmp_path, toy_genes):
    folder = tmp_path / "sc-study"
    folder.mkdir()
    (folder / "cells.tsv").write_text("gene\tc1\n", encoding="utf-8")
    shutil.copy(PORCUPINE_TOY / "pathways.gmt", folder / "pathways.gmt")
    out = tmp_path / "session" / "scorpion"
    out.mkdir(parents=True)
    rows = (PORCUPINE_TOY / "lioness_panda_network.txt").read_text(encoding="utf-8").splitlines()
    (out / "scorpion_networks.tsv").write_text("\n".join("\t".join(row.split()) for row in rows) + "\n",
                                               encoding="utf-8")  # SCORPION writes a tab-separated table
    decision = _decision(action="run_scorpion", cell_expression_file=str(folder / "cells.tsv"), output_dir=str(out),
                         then_action="run_porcupine", chain_step=1, chain_settings={"PORCUPINE.n_permutations": "500"})
    prompt = _completed(decision, "SCORPION")
    assert prompt.continuation_action == "run_porcupine"
    assert prompt.carried_inputs["sample_network_file"] == str(out / "scorpion_networks.tsv")
    assert prompt.carried_inputs["pathway_file"].endswith("sc-study/pathways.gmt")
    assert prompt.carried_parameters == {"chain_step": 2, "n_permutations": 500}


def test_snail_then_sponge_then_lioness_keeps_the_matrix_waiting_while_sponge_runs(tmp_path):
    from netzoo_agent_core.cli.follow_up import build_follow_up_context, resolve_next_turn_input

    normalized = str(tmp_path / "counts-snail.tsv")
    snail = _decision(action="normalize_expression", normalization_method="snail", expression_file="data/c.tsv",
                      output_file=normalized, then_action="build_priors", later_actions=["run_lioness_panda"],
                      chain_step=1)
    first = _completed(snail, "NORMALIZE-EXPRESSION")
    assert first.continuation_action == "build_priors" and first.carried_inputs == {}
    assert "as its expression matrix" not in first.question  # SPONGE reads no matrix
    assert first.carried_parameters == {"chain_step": 2, "then_action": "run_lioness_panda",
                                        "chain_settings": {"LIONESS-PANDA.expression_file": normalized}}
    # "continue": SPONGE is planned by the lean call from typed state (ChainNext, stage 2), not as a workflow
    # continuation.
    plan = WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="ready", decision=snail.model_dump())
    context = build_follow_up_context({"plan": plan.model_dump()}, first, "Normalize, build priors, LIONESS.")
    assert context.continuation_action is None
    resolution = ContextualReplyResolution(kind="accept_workflow", reason="continue")
    task = resolve_next_turn_input(first, resolution, "continue")
    assert task.startswith("Continue with the SPONGE-PRIORS step of the request.") and "CHAIN_NEXT" not in task
    assert build_workflow_continuation(first, context, resolution, task) is None
    from netzoo_agent_core.cli.follow_up import chain_next

    sponge = _lean_run(task, [], chain_next(first, resolution, task))
    assert sponge.action == "build_priors" and sponge.then_action == "run_lioness_panda" and sponge.chain_step == 2
    assert sponge.chain_settings == {"LIONESS-PANDA.expression_file": normalized}
    priors = tmp_path / "priors"
    sponge = sponge.model_copy(update={"output_dir": str(priors)})
    second = _completed(sponge, "SPONGE-PRIORS")
    assert second.continuation_action == "run_lioness_panda"
    assert second.carried_inputs == {"motif_file": str(priors / "motif_prior.tsv"),
                                     "ppi_file": str(priors / "ppi_prior.tsv"), "expression_file": normalized}
    assert second.carried_parameters == {"chain_step": 3}
    assert _accept(second).parameters["expression_file"] == normalized


def test_a_chain_that_starts_with_sponge_takes_the_matrix_from_the_users_folder(tmp_path):
    folder = tmp_path / "my-study"
    folder.mkdir()
    shutil.copy(VALID / "expression.tsv", folder / "expression.tsv")
    priors = tmp_path / "priors"
    priors.mkdir()
    shutil.copy(VALID / "motif.tsv", priors / "motif_prior.tsv")
    shutil.copy(VALID / "ppi.tsv", priors / "ppi_prior.tsv")
    sponge = _decision(action="build_priors", output_dir=str(priors), then_action="run_panda", chain_step=1,
                       chain_settings={DATA_FOLDER: str(folder)})
    prompt = _completed(sponge, "SPONGE-PRIORS")
    assert prompt.carried_inputs["expression_file"].endswith("my-study/expression.tsv")
    assert prompt.carried_inputs["motif_file"] == str(priors / "motif_prior.tsv")
    assert prompt.carried_parameters == {"chain_step": 2, "chain_settings": {DATA_FOLDER: str(folder)}}


def test_an_input_waiting_for_a_step_is_only_handed_to_that_step():
    waiting = _decision(action="build_priors", output_dir="o/p", then_action="run_lioness_panda",
                        chain_settings={"LIONESS-PANDA.expression_file": "o/n.tsv", "PORCUPINE.n_cores": "8"})
    assert produced_input(waiting, "run_lioness_panda") == {
        "expression_file": "o/n.tsv", "motif_file": "o/p/motif_prior.tsv", "ppi_file": "o/p/ppi_prior.tsv"}
    assert next_parameters(waiting, "run_lioness_panda") == {"chain_step": 2,
                                                             "chain_settings": {"PORCUPINE.n_cores": "8"}}


# --- the lean decision keeps every preparation step before the analyses ------------------------------------------------

sys.path.insert(0, str(ROOT / "tests"))


def _lean_run(task, steps, chain=None):
    from types import SimpleNamespace

    from langchain_core.messages import HumanMessage
    from test_lean_graph import FakeClient, Recorder

    from netzoo_agent_core.graph.lean_call import classify_lean

    raw = {"steps": steps, "decision": "DO", "unsure_quote": "", "question": "", "decline_quote": "", "settings": [],
           "sample_count": None, "sample_count_quote": "", "reply": "ok"}
    context = SimpleNamespace(recorder=Recorder(), router_model_name="openai/gpt-4o-mini", router_max_tokens=1200,
                              lean_client=FakeClient(raw))
    state = {"messages": [HumanMessage(content=task)], "run_id": "r",
             **({"chain_next": chain.model_dump()} if chain is not None else {})}
    result = classify_lean(context, state, task)
    return agent.TaskDecision.model_validate(result["decision"])


def test_two_preparation_steps_before_the_analysis_are_both_carried():
    decision = _lean_run("Normalize data/x/counts.tsv with SNAIL, build human priors with SPONGE, then build LIONESS "
                         "networks for my 40 tumours.", ["NORMALIZE-EXPRESSION", "SPONGE-PRIORS", "LIONESS-PANDA"])
    assert decision.action == "normalize_expression"
    assert decision.then_action == "build_priors" and decision.later_actions == ["run_lioness_panda"]


def test_the_users_folder_travels_with_a_chain_and_comes_back_after_an_approved_confirmation(tmp_path):
    from confirmation_helpers import confirmation_turn

    folder = tmp_path / "my-study"
    folder.mkdir()
    shutil.copy(VALID / "expression.tsv", folder / "expression.tsv")
    decision = _lean_run(f"Build human priors with SPONGE, then run PANDA. Use the files in {folder}.",
                         ["SPONGE-PRIORS", "PANDA"])
    assert decision.action == "build_priors" and decision.then_action == "run_panda"
    assert decision.chain_settings.get(DATA_FOLDER) == str(folder.resolve())
    plan = WorkflowPlan(workflow="SPONGE-PRIORS", objective="o", status="needs_input", decision=decision.model_dump())
    _, _, again = confirmation_turn(plan, "y", approved=True, request="Build human priors, then run PANDA.")
    assert again.then_action == "run_panda" and again.chain_settings.get(DATA_FOLDER) == str(folder.resolve())


# --- folders offered for every plan of the six -------------------------------------------------------------------------


def _matrix(path: Path, samples: int, genes: int = 30, raw: bool = True) -> Path:
    import random

    rng = random.Random(7)
    lines = ["gene\t" + "\t".join(f"S{i}" for i in range(samples))]
    for gene in range(genes):
        values = [str(rng.randint(0, 5000) * (index + 1)) if raw else f"{rng.random():.3f}"
                  for index in range(samples)]
        lines.append(f"G{gene}\t" + "\t".join(values))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    import netzoo_agent_core.settings as settings

    data = tmp_path / "root" / "data"
    data.mkdir(parents=True)
    monkeypatch.setattr(settings, "PROJECT_ROOT", tmp_path / "root")
    monkeypatch.setattr(settings, "TEST_DATA_MODE", False)
    return data


def test_a_plan_whose_priors_sponge_builds_is_offered_the_folder_with_only_the_matrix(workspace):
    from netzoo_agent_core.lean.local_inputs import FOUND_HEAD, adjust

    (workspace / "cohort-12").mkdir()
    _matrix(workspace / "cohort-12" / "batch_a.tsv", samples=12)
    (workspace / "cohort-12" / "sets.gmt").write_text("SET_A\tna\tG1\tG2\n", encoding="utf-8")
    (workspace / "too-few").mkdir()
    _matrix(workspace / "too-few" / "batch_b.tsv", samples=4)  # under LIONESS's minimum
    steps = ["SPONGE-PRIORS", "LIONESS-PANDA", "PORCUPINE"]
    _gaps, record, question = adjust("Counts; build priors, networks and pathways.", steps, ["count", "gmt", "expression"])
    assert question.startswith(FOUND_HEAD) and [Path(f).name for f in record["offered_folders"]] == ["cohort-12"]
    assert "batch_a.tsv (count matrix, 12 samples)" in question and "sets.gmt" in question


def test_snail_alone_is_offered_raw_counts_and_never_a_normalized_matrix(workspace):
    from netzoo_agent_core.lean.local_inputs import adjust

    (workspace / "raw").mkdir()
    _matrix(workspace / "raw" / "x.tsv", samples=6)
    (workspace / "normalized").mkdir()
    _matrix(workspace / "normalized" / "y.tsv", samples=6, raw=False)
    _gaps, record, _question = adjust("Normalize my counts with SNAIL.", ["NORMALIZE-EXPRESSION"], ["raw"])
    assert [Path(f).name for f in record["offered_folders"]] == ["raw"]


def test_a_scorpion_plan_is_offered_its_single_cell_set_and_never_a_bulk_one(workspace, monkeypatch):
    from netzoo_agent_core.lean.local_inputs import adjust

    shutil.copytree(ROOT / "data" / "scorpion-toy", workspace / "donors")
    bulk = workspace / "bulk"
    bulk.mkdir()
    shutil.copy(VALID / "expression.tsv", bulk / "counts.tsv")
    shutil.copy(VALID / "motif.tsv", bulk / "motif.tsv")
    shutil.copy(VALID / "ppi.tsv", bulk / "ppi.tsv")
    _gaps, record, question = adjust("Single cells from 6 donors.", ["SCORPION"], ["motif", "ppi"])
    assert [Path(f).name for f in record["offered_folders"]] == ["donors"] and "counts_10x (single-cell matrix)" in question


def test_sponge_then_scorpion_needs_cells_a_table_names_or_a_10x_folder(workspace):
    from netzoo_agent_core.lean.local_inputs import adjust

    (workspace / "mutations").mkdir()
    (workspace / "mutations" / "mut.csv").write_text(
        "id,TP53,MYC,KRAS\nTCGA-1,0,3,0\nTCGA-2,0,0,0\nTCGA-3,2,0,0\n", encoding="utf-8")  # sparse, not cells
    (workspace / "cells").mkdir()
    (workspace / "cells" / "m.tsv").write_text("gene\tc1\tc2\tc3\nTP53\t0\t4\t0\nMYC\t0\t0\t2\n",
                                                encoding="utf-8")
    (workspace / "cells" / "meta.tsv").write_text("cell\tdonor\nc1\tA\nc2\tA\nc3\tB\n", encoding="utf-8")
    _gaps, record, _question = adjust("Single cells; build priors with SPONGE, then SCORPION.",
                                      ["SPONGE-PRIORS", "SCORPION"], ["expression", "group_table"])
    assert [Path(f).name for f in record["offered_folders"]] == ["cells"]


def test_snail_alone_finds_the_raw_count_matrix_in_the_named_folder_by_content(tmp_path):
    folder = tmp_path / "lab"
    folder.mkdir()
    _matrix(folder / "batch_2026.tsv", samples=6)
    decision = _decision(action="normalize_expression", normalization_method="snail")
    plan = agent.build_workflow_plan(decision, f"Normalize the counts in {folder} with SNAIL.",
                                     profile=agent.UserProfile(profile_id="alice"), retrieved_episodes=[])
    found = next(item for item in plan.evidence if item.field == "expression_file")
    assert found.value.endswith("lab/batch_2026.tsv") and found.status == "discovered"
    assert "recognised by its contents" in found.reason


def test_a_later_preparation_steps_options_from_the_request_survive_until_it_is_planned(tmp_path):
    from netzoo_agent_core.cli.follow_up import resolve_next_turn_input

    snail = _lean_run("Normalize data/x/counts.tsv with SNAIL, then build human priors with SPONGE for the TFs TP53 "
                      "and MYC, then build LIONESS networks for my 40 tumours.",
                      ["NORMALIZE-EXPRESSION", "SPONGE-PRIORS", "LIONESS-PANDA"])
    assert snail.chain_settings.get("SPONGE-PRIORS.sponge_tf_names") == "TP53,MYC"
    snail = snail.model_copy(update={"output_file": str(tmp_path / "n.tsv")})
    prompt = _completed(snail, "NORMALIZE-EXPRESSION")
    from netzoo_agent_core.cli.follow_up import chain_next

    accept = ContextualReplyResolution(kind="accept_workflow", reason="c")
    task = resolve_next_turn_input(prompt, accept, "continue")
    assert "SPONGE-PRIORS.sponge_tf_names=TP53,MYC;" in task
    sponge = _lean_run(task, [], chain_next(prompt, accept, task))  # the request's words are gone; the option stays
    assert sponge.action == "build_priors" and sponge.sponge_tf_names == ["TP53", "MYC"]
    notes = " ".join(sponge.core.evidence["lean"]["notes"])  # live 2026-11-29: "TFs TP53, MYC, SPONGE-PRIORS"
    assert "TFs TP53, MYC (from your request)" in notes and "SPONGE-PRIORS (from" not in notes
    plan = agent.build_workflow_plan(sponge, task, profile=agent.UserProfile(profile_id="alice"), retrieved_episodes=[])
    assert plan.workflow == "SPONGE-PRIORS" and plan.status in {"ready", "needs_confirmation"}


def test_a_later_snail_keeps_the_method_the_request_named():
    from netzoo_agent_core.graph.lean_call import _prep_options

    assert _prep_options("Build priors with SPONGE, normalize my counts with TMM, then build LIONESS networks.",
                         ["NORMALIZE-EXPRESSION", "LIONESS-PANDA"]) == {
        "NORMALIZE-EXPRESSION.normalization_method": "tmm"}


def test_an_offered_preparation_step_gets_a_continue_button():
    from netzoo_agent_core.contracts.state import NextTurnPrompt
    from netzoo_agent_core.policy import ProjectPolicyLoader
    from netzoo_agent_core.reply_cards.next_steps import next_steps

    prompt = NextTurnPrompt(kind="recommended_workflow", question="The NORMALIZE-EXPRESSION workflow is complete. "
                            "Reply 'continue' to plan SPONGE-PRIORS.", continuation_action="build_priors")
    options = next_steps(prompt, ProjectPolicyLoader(ROOT).load(), outputs=[], has_choices=False)
    button = next(option for option in options if option.key == "continue-build_priors")
    assert (button.label, button.answer, button.resolution) == ("Continue: plan SPONGE-PRIORS", "continue", "command")


def test_a_bare_continue_to_an_offered_preparation_step_needs_no_model_call():
    from netzoo_agent_core.cli.reply_resolution import ContextualReplyResolver

    class Exploding:
        def invoke(self, messages):
            raise AssertionError("no model call for a bare continue to the offered step")

    resolver = ContextualReplyResolver.__new__(ContextualReplyResolver)
    resolver.model, resolver.task_token_budget = Exploding(), 100_000
    context = FollowUpContext(prior_user_goal="g", prompt_kind="recommended_workflow",
                              prompt_question="The NORMALIZE-EXPRESSION workflow is complete. Reply 'continue' to plan "
                                              "SPONGE-PRIORS, ask a follow-up question, or describe another NetZoo goal.")
    result = resolver.resolve(context, "continue", None, None)
    assert result.resolution.kind == "accept_workflow" and result.resolution.selected_action is None


def test_a_later_sponge_the_request_cannot_run_is_asked_about_before_the_first_step_runs():
    unsaid = _lean_run("Normalize data/x/counts.tsv with SNAIL, then build priors with SPONGE, then build LIONESS "
                       "networks for my 40 tumours.", ["NORMALIZE-EXPRESSION", "SPONGE-PRIORS", "LIONESS-PANDA"])
    assert unsaid.action == "no_tool" and unsaid.core.kind == "ASK"  # the organism is asked first, not after SNAIL
    said = _lean_run("Normalize data/x/counts.tsv with SNAIL, then build human priors with SPONGE, then build LIONESS "
                     "networks for my 40 tumours.", ["NORMALIZE-EXPRESSION", "SPONGE-PRIORS", "LIONESS-PANDA"])
    assert said.chain_settings["SPONGE-PRIORS.sponge_blockers"] == "none"


def test_networks_per_group_find_the_table_that_labels_the_cells_by_content(tmp_path, toy_genes):
    folder = tmp_path / "sc"
    shutil.copytree(ROOT / "data" / "scorpion-toy", folder)
    (folder / "cell_metadata.tsv").rename(folder / "annotations_v2.tsv")  # no role word in the name
    (folder / "notes.tsv").write_text("cell\tcomment\nx\ty\n", encoding="utf-8")  # labels no cell of the matrix
    decision = _decision(action="run_scorpion", group_by=["donor"])
    plan = agent.build_workflow_plan(decision, f"Single cells from 3 donors in {folder}. One SCORPION network per "
                                     "donor.", profile=agent.UserProfile(profile_id="alice"), retrieved_episodes=[])
    found = next(item for item in plan.evidence if item.field == "cell_metadata_file")
    assert found.value.endswith("sc/annotations_v2.tsv") and found.status == "discovered"
    assert "group needs a cell_metadata_file" not in (plan.question or "")


# --- live SCORPION -> PORCUPINE, 2026-11-29 ----------------------------------------------------------------------------


def test_approving_the_files_keeps_networks_per_group_and_the_confirmed_cell_table(tmp_path, toy_genes):
    from confirmation_helpers import confirmation_turn, replan

    folder = tmp_path / "sc"
    shutil.copytree(ROOT / "data" / "scorpion-toy", folder)
    task = f"Single cells from 3 donors in {folder}. One SCORPION network per donor, then run PORCUPINE."
    decision = _decision(action="run_scorpion", group_by=["donor"], then_action="run_porcupine", chain_step=1)
    plan = agent.build_workflow_plan(decision, task, profile=agent.UserProfile(profile_id="alice"),
                                     retrieved_episodes=[])
    _, _, again = confirmation_turn(plan, "y", approved=True, request=task)  # the plan's own decision, no model
    assert again.group_by == ["donor"] and again.then_action == "run_porcupine"
    replanned = replan(plan, "y", approved=True, request=task)
    table = next(item for item in replanned.evidence if item.field == "cell_metadata_file")
    assert table.value.endswith("sc/cell_metadata.tsv") and table.status == "selected"


def test_a_file_the_text_labels_for_another_input_is_never_this_steps_input():
    from netzoo_agent_core.planning.evidence import _for_other_step

    text = ("Previous NetZoo goal: Single cells in data/sc, then run PORCUPINE. "
            "SCORPION.cell_metadata_file=data/sc/cell_metadata.tsv; then run PORCUPINE on it.")
    assert _for_other_step("data/sc/cell_metadata.tsv", ["sample_network_file", "pathway_file"], text)
    assert not _for_other_step("data/sc/sets.tsv", ["sample_network_file", "pathway_file"], text)
    assert not _for_other_step("data/sc/cell_metadata.tsv", ["cell_expression_file", "cell_metadata_file"], text)


def test_a_text_setting_is_read_only_from_the_typed_form():
    from netzoo_agent_core.lean.stated_settings import read

    assert read("SCORPION.group_by=donor,region;", ["SCORPION"]) == [
        {"setting": "SCORPION.group_by", "value": "donor,region", "quote": "SCORPION.group_by=donor,region;"}]
    assert read("Build one network per donor with group_by donor please", ["SCORPION"]) == []


def test_snail_reads_a_bare_file_name_in_the_folder_the_request_names(tmp_path):
    from netzoo_agent_core.contracts.normalization import NormalizationChoice
    from netzoo_agent_core.normalization_request import build_normalization_decision

    folder = tmp_path / "cohort"
    folder.mkdir()
    _matrix(folder / "counts_40.tsv", samples=6)
    decision = build_normalization_decision(f"Raw counts from 6 tumours are in {folder} (counts_40.tsv). Normalize "
                                            "them with SNAIL.", "snail", NormalizationChoice(source="named"))
    assert decision.expression_file.endswith("cohort/counts_40.tsv")
    plan = agent.build_workflow_plan(decision, f"Raw counts from 6 tumours are in {folder} (counts_40.tsv). Normalize "
                                     "them with SNAIL.", profile=agent.UserProfile(profile_id="alice"),
                                     retrieved_episodes=[])
    matrix = next(item for item in plan.evidence if item.field == "expression_file")
    assert matrix.value.endswith("cohort/counts_40.tsv") and matrix.status == "provided"  # the user's, not a guess
    from netzoo_agent_core.evaluation.plan_rules import _evidence_contract_failures

    said = f"Raw counts from 6 tumours are in {folder} (counts_40.tsv). Normalize them with SNAIL."
    assert _evidence_contract_failures(plan.evidence, said) == []  # the plan check agrees (live: rejected it)
    assert _evidence_contract_failures(plan.evidence, f"Normalize the counts in {folder} with SNAIL.") != []
    absent = build_normalization_decision(f"Raw counts are in {folder} (other.tsv). Normalize them with SNAIL.",
                                          "snail", NormalizationChoice(source="named"))
    assert absent.expression_file == "other.tsv"  # not there: left as written, never invented


def test_the_then_line_names_what_the_next_step_takes_from_this_one():
    from netzoo_agent_core.evaluation.rendering import render_compact_execution_response

    snail = _decision(action="normalize_expression", normalization_method="snail", expression_file="data/c.tsv",
                      output_file="o/n.tsv", then_action="build_priors", later_actions=["run_lioness_panda"])
    plan = WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="ready", decision=snail.model_dump())
    done = [ToolExecutionResult(action="normalize_expression", status="success", summary="ok")]
    text = render_compact_execution_response(plan, done, None)
    assert "SPONGE-PRIORS next: reply 'continue' to plan it." in text  # live: "SPONGE-PRIORS on the normalized matrix"
    assert "on the normalized matrix" not in text
    lioness = snail.model_copy(update={"then_action": "run_lioness_panda", "later_actions": []})
    plan = plan.model_copy(update={"decision": lioness.model_dump()})
    assert "LIONESS-PANDA on the normalized matrix" in render_compact_execution_response(plan, done, None)
