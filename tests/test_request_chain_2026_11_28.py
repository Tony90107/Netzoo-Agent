"""A multi-step request runs step after step with its settings and its folder (2026-11-28).

App live 2026-11-27 (SNAIL -> LIONESS-PANDA -> PORCUPINE on the user's chosen folder):
1. settings the request wrote out ("n_permutations=200, max_pathway_size=200, n_cores=8") were read by no one -- the
   lean call returned `settings: []` and the approved confirmation (R18) makes no model call -- so PORCUPINE ran with
   its defaults;
2. after SNAIL ran, LIONESS-PANDA saw only SNAIL's output folder and asked for the motif and PPI priors again, and after
   LIONESS-PANDA nothing offered PORCUPINE;
3. a confirmed file the agent had found, and the session's default output, were labelled "you gave it";
4. "Normalize first" was offered for a matrix a normalization here had already produced.
No test here depends on data/porcupine-demo-ov: folders are built in tmp_path.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from netzoo_agent_core.cli.chain_steps import next_inputs, next_parameters, produced_input, source_folder  # noqa: E402
from netzoo_agent_core.cli.clarification import input_confirmation  # noqa: E402
from confirmation_helpers import confirmation_turn  # noqa: E402
from netzoo_agent_core.cli.follow_up import build_next_turn_prompt, build_workflow_continuation  # noqa: E402
from netzoo_agent_core.contracts import InputEvidence, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.contracts.interaction import ContextualReplyResolution, FollowUpContext  # noqa: E402
from netzoo_agent_core.engine.choices import execution_continuation  # noqa: E402
from netzoo_agent_core.lean.stated_settings import merged, read  # noqa: E402

VALID = ROOT / "data" / "auto-check-valid"
SETTINGS = "Settings: n_permutations=200, max_pathway_size=200, n_cores=8."


def _decision(**fields):
    return TaskDecision(in_scope=True, should_execute=True, confidence=1.0, reason="x", **fields)


# 1. Settings ---------------------------------------------------------------------------------------------------------

def test_written_out_settings_are_read_by_code_in_every_common_form():
    assert {item["setting"]: item["value"] for item in read(SETTINGS, ["PORCUPINE"])} == {
        "PORCUPINE.max_pathway_size": "200", "PORCUPINE.n_permutations": "200", "PORCUPINE.n_cores": "8"}
    prose = read("with 1,000 permutations and max pathway size 200 on 8 CPU cores; scale_data=false",
                 ["PORCUPINE"])
    assert {item["setting"]: item["value"] for item in prose} == {
        "PORCUPINE.n_permutations": "1000", "PORCUPINE.max_pathway_size": "200", "PORCUPINE.n_cores": "8",
        "PORCUPINE.scale_data": "false"}
    assert all(item["quote"] in "with 1,000 permutations and max pathway size 200 on 8 CPU cores; scale_data=false"
               for item in prose)


def test_the_latest_value_and_the_named_workflow_win():
    later = read("Previous NetZoo goal: n_permutations=1000. User follow-up: n_permutations=200", ["PORCUPINE"])
    assert later == [{"setting": "PORCUPINE.n_permutations", "value": "200", "quote": "n_permutations=200"}]
    both = read("SCORPION.n_cores=4 and PORCUPINE.n_cores=8", ["SCORPION", "PORCUPINE"])
    assert {item["setting"]: item["value"] for item in both} == {"SCORPION.n_cores": "4", "PORCUPINE.n_cores": "8"}
    assert read("do not scale the data", ["PORCUPINE"]) == []  # prose booleans stay the model's to read


def test_code_reading_replaces_the_models_and_a_path_read_as_a_setting_is_dropped():
    model = [{"setting": "PORCUPINE.scale_data", "value": "data/x/networks.txt", "quote": "data/x/networks.txt"},
             {"setting": "PORCUPINE.n_cores", "value": "2", "quote": "n_cores=8"}]
    assert merged(model, read("n_cores=8", ["PORCUPINE"])) == [
        {"setting": "PORCUPINE.n_cores", "value": "8", "quote": "n_cores=8"}]


def test_a_misfiled_boolean_setting_is_dropped():
    """Live 2026-12-06: "a KEGG GMT" and "weighted" were read as PORCUPINE.scale_data and shown "from your request"."""
    from netzoo_agent_core.lean import apply_rules

    misfiled = [{"setting": "PORCUPINE.scale_data", "value": "KEGG GMT", "quote": "a KEGG GMT"},
                {"setting": "PORCUPINE.scale_data", "value": "weighted", "quote": "weighted"}]
    stated = [{"setting": "PORCUPINE.scale_data", "value": "false", "quote": "do not scale the edges"},
              {"setting": "PORCUPINE.scale_data", "value": "no scaling", "quote": "no scaling"}]
    assert merged(misfiled + stated, []) == stated
    task = "I have weighted LIONESS networks for 30 patients and a KEGG GMT; which pathways are heterogeneous?"
    raw = {"steps": ["PORCUPINE"], "decision": "DO", "unsure_quote": "", "question": "", "decline_quote": "",
           "settings": misfiled, "sample_count": 30, "sample_count_quote": "30 patients", "reply": "ok"}
    notes = " ".join(apply_rules(task, raw).notes)
    assert "scale_data = True (default)" in notes and "KEGG GMT (from your request)" not in notes


def _lean_run(task, raw):
    from langchain_core.messages import HumanMessage
    from test_lean_graph import FakeClient, Recorder

    from netzoo_agent_core.graph.lean_call import classify_lean

    context = SimpleNamespace(recorder=Recorder(), router_model_name="openai/gpt-4o-mini", router_max_tokens=1200,
                              lean_client=FakeClient(raw))
    result = classify_lean(context, {"messages": [HumanMessage(content=task)], "run_id": "r"}, task)
    return TaskDecision.model_validate(result["decision"])


def _form(**fields):
    base = {"steps": [], "decision": "DO", "unsure_quote": "", "question": "", "decline_quote": "", "settings": [],
            "sample_count": None, "sample_count_quote": "", "reply": "ok"}
    return {**base, **fields}


def test_settings_the_model_missed_are_applied_to_the_run():
    task = ("Run PORCUPINE on the networks in data/x/networks.txt with the pathways in data/x/h.gmt for 40 tumours. "
            + SETTINGS)
    decision = _lean_run(task, _form(steps=["PORCUPINE"]))  # the live reading: settings []
    assert (decision.max_pathway_size, decision.n_permutations, decision.n_cores) == (200, 200, 8)
    notes = decision.core.evidence["lean"]["notes"]
    assert any("max_pathway_size = 200 (from your request)" in note for note in notes)


def test_an_approved_confirmation_keeps_the_runs_settings():
    plan = WorkflowPlan(workflow="PORCUPINE", objective="o", status="needs_input", decision=_decision(
        action="run_porcupine", max_pathway_size=200, n_permutations=200, n_cores=8,
        output_dir="outputs/x").model_dump())
    # Repair phase 3: the confirmed plan's own decision is the turn's; no text holds the settings, no model reads it.
    task, _, decision = confirmation_turn(plan, "y", approved=True, request="Run PORCUPINE with 8 cores.")
    assert "PORCUPINE.n_cores" not in task and "DATA_CONFIRMATION" not in task
    assert (decision.max_pathway_size, decision.n_permutations, decision.n_cores) == (200, 200, 8)


# 2. The chain -------------------------------------------------------------------------------------------------------

THREE = ("Normalize data/x/counts.tsv with SNAIL, then build LIONESS networks and run PORCUPINE with "
         "max_pathway_size=200 and 8 cores.")


def test_a_three_step_request_carries_every_later_step_and_their_settings():
    decision = _lean_run(THREE, _form(steps=["NORMALIZE-EXPRESSION", "LIONESS-PANDA", "PORCUPINE"]))
    assert decision.action == "normalize_expression" and decision.then_action == "run_lioness_panda"
    assert decision.later_actions == ["run_porcupine"] and decision.chain_step == 1
    assert decision.chain_settings == {"PORCUPINE.max_pathway_size": "200", "PORCUPINE.n_cores": "8"}
    notes = decision.core.evidence["lean"]["notes"]
    assert not any("PORCUPINE comes next: ask for it" in note for note in notes)
    assert any("PORCUPINE (a later step) will use max_pathway_size = 200, n_cores = 8" in note for note in notes)


def test_an_analysis_followed_by_another_carries_it_too():
    decision = _lean_run("Build LIONESS networks from data/x/e.tsv with data/x/m.tsv and data/x/p.tsv for 40 samples, "
                         "then run PORCUPINE on them.", _form(steps=["LIONESS-PANDA", "PORCUPINE"]))
    assert decision.action == "run_lioness_panda" and decision.then_action == "run_porcupine"


def test_the_approved_confirmation_carries_the_chain():
    decision = _decision(action="normalize_expression", normalization_method="snail", expression_file="data/a.tsv",
                         output_file="outputs/s/a-snail.tsv", then_action="run_lioness_panda",
                         later_actions=["run_porcupine"], chain_step=1,
                         chain_settings={"PORCUPINE.max_pathway_size": "200"})
    plan = WorkflowPlan(workflow="NORMALIZE-EXPRESSION", objective="o", status="needs_input",
                        decision=decision.model_dump())
    _, _, again = confirmation_turn(plan, "y", approved=True, request=THREE)
    assert again.action == "normalize_expression" and again.normalization_method == "snail"
    assert again.then_action == "run_lioness_panda" and again.later_actions == ["run_porcupine"]
    assert again.chain_settings == {"PORCUPINE.max_pathway_size": "200"}


def test_the_execute_turn_keeps_the_chain():
    decision = _decision(action="run_lioness_panda", then_action="run_porcupine", chain_step=2,
                         chain_settings={"PORCUPINE.n_cores": "8"})
    continuation = execution_continuation("run_lioness_panda", "PREVIOUS_ACTION=run_lioness_panda. Continue.", None,
                                          decision.model_dump())
    assert continuation.parameters == {"then_action": "run_porcupine", "chain_step": 2,
                                       "chain_settings": {"PORCUPINE.n_cores": "8"}}


@pytest.fixture
def chosen(tmp_path, monkeypatch):
    """The user's folder, and a normalized matrix made from its counts elsewhere (as SNAIL writes it)."""
    folder = tmp_path / "my-study"
    folder.mkdir()
    shutil.copy(VALID / "expression.tsv", folder / "counts.tsv")
    shutil.copy(VALID / "motif.tsv", folder / "tf_motif.tsv")
    shutil.copy(VALID / "ppi.tsv", folder / "string_ppi.tsv")
    (folder / "hallmark.gmt").write_text("SET_A\tna\tTP53\tMYC\n", encoding="utf-8")
    session = tmp_path / "outputs" / "sessions" / "abc"
    session.mkdir(parents=True)
    normalized = session / "counts-snail.tsv"
    shutil.copy(VALID / "expression.tsv", normalized)
    normalized.with_name(normalized.name + ".normalization.json").write_text(
        json.dumps({"method": "snail", "expression_file": str(folder / "counts.tsv")}), encoding="utf-8")
    import netzoo_agent_core.data.bundles as bundles

    monkeypatch.setattr(bundles, "_inspect_panda_inputs_impl", lambda *args, **kwargs: ("", True, None))
    monkeypatch.setattr(bundles, "inspect_porcupine_inputs_impl", lambda *args, **kwargs: ("", True))
    return SimpleNamespace(folder=folder, normalized=normalized, session=session)


def test_the_data_folder_is_followed_back_through_a_normalized_matrix(chosen):
    assert source_folder(str(chosen.normalized)) == chosen.folder
    assert source_folder(str(chosen.folder / "counts.tsv")) == chosen.folder


def _completed_state(decision, workflow):
    from netzoo_agent_core.contracts import ToolExecutionResult

    plan = WorkflowPlan(workflow=workflow, objective="o", status="ready", decision=decision.model_dump())
    result = ToolExecutionResult(action=decision.action, status="success", summary="ok")
    return {"plan": plan.model_dump(), "tool_results": [result.model_dump()], "evaluation": {"status": "completed"},
            "semantic_goal": {}}


def test_after_snail_the_next_step_gets_the_priors_from_the_users_folder(chosen):
    decision = _decision(action="normalize_expression", normalization_method="snail",
                         expression_file=str(chosen.folder / "counts.tsv"), output_file=str(chosen.normalized),
                         then_action="run_lioness_panda", later_actions=["run_porcupine"], chain_step=1,
                         chain_settings={"PORCUPINE.max_pathway_size": "200"})
    prompt = build_next_turn_prompt(_completed_state(decision, "NORMALIZE-EXPRESSION"))
    assert prompt.kind == "recommended_workflow" and prompt.continuation_action == "run_lioness_panda"
    assert prompt.carried_inputs["expression_file"] == str(chosen.normalized)
    assert prompt.carried_inputs["motif_file"].endswith("my-study/tf_motif.tsv")
    assert prompt.carried_inputs["ppi_file"].endswith("my-study/string_ppi.tsv")
    assert "from the same folder as your data" in prompt.question
    assert prompt.carried_parameters == {"chain_step": 2, "then_action": "run_porcupine",
                                         "chain_settings": {"PORCUPINE.max_pathway_size": "200"}}
    context = FollowUpContext(prior_user_goal="continue", prompt_kind="recommended_workflow", prompt_question="q",
                              continuation_action="run_lioness_panda")
    accepted = ContextualReplyResolution(kind="accept_workflow", reason="continue", selected_action="run_lioness_panda")
    continuation = build_workflow_continuation(prompt, context, accepted, "continue")
    assert continuation.parameters["then_action"] == "run_porcupine"
    assert continuation.parameters["motif_file"].endswith("tf_motif.tsv")


def test_after_lioness_porcupine_is_offered_with_its_networks_the_gmt_and_its_settings(chosen):
    networks = chosen.session / "lioness.tsv"
    networks.write_text("tf gene 1 2\n", encoding="utf-8")
    decision = _decision(action="run_lioness_panda", expression_file=str(chosen.normalized),
                         lioness_output=str(networks), then_action="run_porcupine", chain_step=2,
                         chain_settings={"PORCUPINE.max_pathway_size": "200", "PORCUPINE.n_cores": "8"})
    assert produced_input(decision, "run_porcupine") == {"sample_network_file": str(networks)}
    prompt = build_next_turn_prompt(_completed_state(decision, "LIONESS-PANDA"))
    assert prompt.kind == "recommended_workflow" and prompt.continuation_action == "run_porcupine"
    assert prompt.carried_inputs["sample_network_file"] == str(networks)
    assert prompt.carried_inputs["pathway_file"].endswith("my-study/hallmark.gmt")
    assert prompt.carried_parameters == {"chain_step": 3, "max_pathway_size": 200, "n_cores": 8}


def test_a_folder_whose_files_do_not_fit_leaves_the_inputs_to_the_user(chosen, monkeypatch):
    import netzoo_agent_core.data.bundles as bundles

    monkeypatch.setattr(bundles, "_inspect_panda_inputs_impl", lambda *args, **kwargs: ("bad", False, None))
    decision = _decision(action="normalize_expression", expression_file=str(chosen.folder / "counts.tsv"),
                         output_file=str(chosen.normalized), then_action="run_lioness_panda")
    assert next_inputs(decision, "run_lioness_panda", {"expression_file": "n.tsv"}) == {"expression_file": "n.tsv"}
    assert next_parameters(decision, "run_lioness_panda") == {"chain_step": 2}


# 3. Labels ----------------------------------------------------------------------------------------------------------

def test_confirmed_found_files_are_chosen_and_default_outputs_stay_defaults():
    from netzoo_agent_core.evaluation.plan_rules import _evidence_contract_failures

    plan = WorkflowPlan(workflow="PORCUPINE", objective="o", status="needs_input", evidence=[
        InputEvidence(field="sample_network_file", status="discovered", value="/work/data/x/net.txt", reason="found"),
        InputEvidence(field="pathway_file", status="provided", value="data/x/h.gmt", reason="named"),
        InputEvidence(field="output_dir", status="defaulted", value="outputs/sessions/abc", reason="default")],
        decision=_decision(action="run_porcupine", output_dir="outputs/sessions/abc").model_dump())
    confirmation = input_confirmation(plan, "y", approved=True).model_dump()
    assert confirmation["selected"] == ["sample_network_file"] and confirmation["defaulted"] == ["output_dir"]
    chosen = InputEvidence(field="sample_network_file", status="selected", value="/work/data/x/net.txt", reason="ok")
    # The plan check accepts "you chose it" on the engine's record of the answer, for that very file only.
    assert _evidence_contract_failures([chosen], "yes", confirmation=confirmation) == []
    assert _evidence_contract_failures([chosen], "yes") != []
    other = chosen.model_copy(update={"value": "/work/data/x/other.txt"})
    assert _evidence_contract_failures([other], "yes", confirmation=confirmation) != []


# 4. Normalize first --------------------------------------------------------------------------------------------------

def test_normalize_first_is_not_offered_for_normalized_or_non_count_data(chosen):
    from netzoo_agent_core.normalization_request import _already_normalized

    assert _already_normalized(str(chosen.normalized), "")
    assert _already_normalized("x.tsv", "My TPM matrix is in data/x.")
    assert _already_normalized("x.tsv", "The counts were already normalized.")
    assert not _already_normalized(str(chosen.folder / "counts.tsv"), "Raw counts from 40 tumours.")


def test_several_offered_folders_each_get_a_button():
    from netzoo_agent_core.reply_cards.answer_buttons import folder_offer_choices

    question = ("I found files in data/ that fit this plan:\n- data/a: x.tsv (count matrix, 40 samples)\n"
                "- data/b: y.tsv (count matrix, 12 samples)\nReply with the folder to use, or give the paths of "
                "your own files.")
    card = folder_offer_choices(SimpleNamespace(kind="ASK", facts=[SimpleNamespace(question=question)]))
    assert [(option.label, option.answer) for option in card.options] == [
        ("Use data/a", "use the files in data/a"), ("Use data/b", "use the files in data/b")]
    asking_more = question + "\nAlso tell me:\n- the organism"
    assert folder_offer_choices(SimpleNamespace(kind="ASK", facts=[SimpleNamespace(question=asking_more)])) is None


def test_a_bare_continue_to_the_offered_next_step_is_that_step_without_a_model_call():
    from netzoo_agent_core.cli.reply_resolution import ContextualReplyResolver

    class Exploding:
        def invoke(self, messages):
            raise AssertionError("no model call for a bare yes to the offered step")

    resolver = ContextualReplyResolver.__new__(ContextualReplyResolver)
    resolver.model, resolver.task_token_budget = Exploding(), 100_000
    context = FollowUpContext(prior_user_goal="g", prompt_kind="recommended_workflow",
                              prompt_question="Reply 'continue' to plan LIONESS-PANDA", continuation_action="run_lioness_panda",
                              expected_field="expression_file")
    for reply in ("continue", "Continue.", "yes", "繼續"):
        result = resolver.resolve(context, reply, None, None)
        assert result.resolution.kind == "accept_workflow"
        assert result.resolution.selected_action == "run_lioness_panda"


def test_porcupine_gets_the_default_output_folder_like_the_other_folder_writing_workflows():
    import netzoo_agent as agent

    decision = TaskDecision(action="run_porcupine", in_scope=True, should_execute=True, confidence=0.99, reason="x")
    plan = agent.build_workflow_plan(decision, "Run PORCUPINE on data/x/net.txt with data/x/h.gmt.",
                                     profile=agent.UserProfile(profile_id="alice"), retrieved_episodes=[])
    output = next(item for item in plan.evidence if item.field == "output_dir")
    assert output.status == "defaulted" and output.value
    assert "output_dir" not in plan.missing_inputs
