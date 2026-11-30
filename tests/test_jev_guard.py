"""The Jev guard (jev-shadow-2026-10-27/PLAN-FRESH.md): off by default, only turns an action into a question."""

from __future__ import annotations

import sys
from concurrent.futures import Future
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.contracts.core_decision import ClarifyNeed, CoreDecision  # noqa: E402
from netzoo_agent_core.graph import jev_guard_call  # noqa: E402
from netzoo_agent_core.interpretation.ask_facts import ask_reply  # noqa: E402

TASK = ("Run PANDA on expr.tsv with motif.tsv and ppi.tsv. I can't remember whether expr.tsv is the filtered "
        "export or the raw counts. Save it to out.tsv.")


def do(kind="DO", basis="run"):
    return CoreDecision(kind=kind, basis=basis, workflows=["PANDA"])


def read(kind, confidence=0.9, **extra):
    return {"kind": kind, "confidence": confidence, **extra}


def clarify():
    return ClarifyNeed(question="Which result?")


def done(value):
    future = Future()
    future.set_result(value)
    return future


def failed(exc):
    future = Future()
    future.set_exception(exc)
    return future


@pytest.fixture
def events(monkeypatch):
    seen = []
    monkeypatch.setattr(jev_guard_call, "record_event", lambda *a: seen.append(a[4]))
    return seen


def test_the_guard_is_off_by_default(monkeypatch, events):
    monkeypatch.setenv("NETZOO_JEV_GUARD", "off")
    assert jev_guard_call.start_jev(TASK) is None
    core = do()
    assert jev_guard_call.apply_jev_guard(None, {}, None, core, TASK, done(read("ASK"))) is core
    assert events == []


@pytest.mark.parametrize("kind", ["DO", "DECLINE"])
def test_jev_never_makes_an_action(kind):
    for system in ("ASK", "CLARIFY", "UNCHECKED"):
        core = do(system, "fact_agent")
        assert jev_guard_call.guarded_core(core, read(kind, 1.0), clarify)[0] is core
    core = do("DO" if kind == "DECLINE" else "DECLINE")
    assert jev_guard_call.guarded_core(core, read(kind, 1.0), clarify)[0] is core


def test_a_question_from_the_system_is_never_changed():
    core = do("ASK", "fact_agent")
    assert jev_guard_call.guarded_core(core, read("CLARIFY"), clarify)[0] is core


def test_an_unsure_jev_changes_nothing():
    core = do()
    after, action = jev_guard_call.guarded_core(core, read("CLARIFY", 0.69), clarify)
    assert after is core and action == "agrees_or_unsure"


def test_a_confident_clarify_turns_an_action_into_the_clarify_view():
    after, action = jev_guard_call.guarded_core(do("DECLINE", "full_gap"), read("CLARIFY"), clarify)
    assert (after.kind, after.basis, action) == ("CLARIFY", "jev_goal", "clarify")
    assert after.clarify.question == "Which result?" and after.workflows == []
    assert after.evidence["jev_guard"]["kind_before"] == "DECLINE"


def test_a_clarify_view_that_cannot_be_built_leaves_the_call():
    core = do()
    after, action = jev_guard_call.guarded_core(core, read("CLARIFY"), lambda: 1 / 0)
    assert after is core and action == "clarify_failed"


def test_an_ask_quotes_the_users_own_sentence_and_claims_no_outcome():
    sentence = jev_guard_call.request_sentences(TASK)[1]
    after, action = jev_guard_call.guarded_core(
        do(), read("ASK", sentence=sentence, sentence_confidence=0.8, about="which_file"), clarify)
    assert (after.kind, after.basis, action) == ("ASK", "jev_fact", "ask")
    fact = after.facts[0]
    assert fact.user_quote == sentence and fact.user_quote in TASK
    assert fact.contract_quote == "" and fact.outcomes == {} and not fact.if_yes and not fact.if_no
    reply = ask_reply(after)
    assert sentence.rstrip(". ") in reply and "Which of the files do you have?" in reply


@pytest.mark.parametrize("extra", [{}, {"sentence": None, "sentence_confidence": 0.9},
                                   {"sentence": "x", "sentence_confidence": 0.5}])
def test_an_ask_without_a_confident_sentence_leaves_the_call(extra):
    core = do()
    after, action = jev_guard_call.guarded_core(core, read("ASK", **extra), clarify)
    assert after is core and action == "no_sentence"


def test_sentences_are_verbatim():
    assert all(part in TASK for part in jev_guard_call.request_sentences(TASK))
    assert len(jev_guard_call.request_sentences(TASK)) == 3


def test_shadow_records_and_keeps_the_call(monkeypatch, events):
    monkeypatch.setenv("NETZOO_JEV_GUARD", "shadow")
    core = do()
    after = jev_guard_call.apply_jev_guard(None, {}, None, core, TASK, done(read("CLARIFY")))
    assert after is core
    monkeypatch.setattr(jev_guard_call, "guarded_core", lambda c, r, f, a=(): (do("CLARIFY", "jev_goal"), "clarify"))
    jev_guard_call.apply_jev_guard(None, {}, None, core, TASK, done(read("CLARIFY")))
    assert events[-1]["would_have"]["kind"] == "CLARIFY" and events[-1]["mode"] == "shadow"


def test_on_applies_the_guard(monkeypatch, events):
    monkeypatch.setenv("NETZOO_JEV_GUARD", "on")
    monkeypatch.setattr(jev_guard_call, "guarded_core", lambda c, r, f, a=(): (do("CLARIFY", "jev_goal"), "clarify"))
    assert jev_guard_call.apply_jev_guard(None, {}, None, do(), TASK, done(read("CLARIFY"))).kind == "CLARIFY"


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_a_failed_jev_call_leaves_the_call_and_says_so(monkeypatch, events, mode):
    monkeypatch.setenv("NETZOO_JEV_GUARD", mode)
    core = do()
    assert jev_guard_call.apply_jev_guard(None, {}, None, core, TASK, failed(TimeoutError())) is core
    assert events[-1]["status"] == "not_run:TimeoutError"


def test_no_key_fails_inside_the_future(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        jev_guard_call._read(TASK)


def test_the_registry_lists_every_workflow():
    text = jev_guard_call.registry_text()
    # 18 since 2026-11-30: DIMENSION-REDUCTION (PCA, t-SNE, UMAP on any table)
    assert sum(line.startswith("- ") for line in text.splitlines()) == 18 and "LIONESS-DRAGON" in text


def test_the_registry_lists_the_two_preparation_steps():
    # jev-guard-tools 2026-11-19: without these lines Jev read SPONGE and SNAIL requests as DECLINE (dev bank r1).
    lines = jev_guard_call.registry_text().splitlines()
    sponge = next(line for line in lines if line.startswith("- SPONGE "))
    snail = next(line for line in lines if line.startswith("- NORMALIZE-EXPRESSION "))
    assert "human genes only" in sponge and "internet access" in sponge and "PANDA" in sponge
    assert "SCORPION" in sponge and "genome_assembly default hg38" in sponge
    assert "SNAIL (PySNAIL)" in snail and "snail/rle/tmm/quantile/fpkm" in snail and "PANDA" in snail
    assert all("preparation step, not a network workflow" in line for line in (sponge, snail))


def test_an_unreachable_jev_fails_inside_the_future(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("NETZOO_JEV_URL", "http://127.0.0.1:9/decisions")
    with pytest.raises(OSError):
        jev_guard_call._read(TASK)


def test_a_sentence_already_asked_in_the_task_is_not_asked_again():
    sentence = jev_guard_call.request_sentences(TASK)[1]
    state = {"pending": [{"what": "jev:which_file", "user_quote": sentence}], "facts": []}
    core = do()
    ask = read("ASK", sentence=sentence, sentence_confidence=0.9, about="which_file")
    after, action = jev_guard_call.guarded_core(core, ask, clarify, jev_guard_call.asked_sentences(state))
    assert after is core and action == "already_asked"
    other = {"pending": [{"what": "dimension:count", "user_quote": sentence}]}  # not Jev's question: still asked
    assert jev_guard_call.guarded_core(core, ask, clarify, jev_guard_call.asked_sentences(other))[1] == "ask"
    assert jev_guard_call.asked_sentences(None) == set()


# ANSWERS.md: the contract line a Jev question quotes, and the user's answer read against it.

def _question(contract="An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff"):
    return {"what": "jev:data_property", "status": "asked", "question": "Before I go ahead ...",
            "user_quote": "I can't remember whether it is the raw matrix or the COBRA matrix.",
            "workflows": ["LIONESS-PANDA"], "labels": {"contract": contract}}


def test_contract_lines_are_verbatim_contract_text():
    lines = jev_guard_call.contract_lines(("LIONESS-PANDA",))
    text = " ".join((jev_guard_call.WORKFLOWS / "lioness-panda.yaml").read_text().split())
    assert lines and all(name == "LIONESS-PANDA" and " ".join(line.split()) in text for name, line in lines)


def test_a_failed_answer_declines_with_both_verbatim_quotes_and_says_nothing_of_other_workflows():
    from netzoo_agent_core.interpretation.core_views import decline_reply

    answer = "It's the COBRA adjusted co-expression matrix."
    after, action = jev_guard_call.answered_core(do(), _question(), answer, {"answer": "fails", "confidence": 0.9})
    assert (after.kind, after.basis, action) == ("DECLINE", "jev_answer", "declined")
    reply = decline_reply(after, "options line")
    assert answer.rstrip(".") in reply and "not a direct LIONESS handoff" in reply
    assert "No registered workflow" not in reply and "options line" not in reply


@pytest.mark.parametrize("judged", [{"answer": "meets", "confidence": 1.0}, {"answer": "unclear", "confidence": 1.0},
                                    {"answer": "fails", "confidence": 0.69}, {"answer": "not_run:X", "confidence": 0}])
def test_anything_but_a_confident_fail_leaves_the_call(judged):
    core = do()
    assert jev_guard_call.answered_core(core, _question(), "yes", judged)[0] is core


def test_only_a_do_is_declined_by_an_answer():
    for kind in ("ASK", "CLARIFY", "DECLINE", "UNCHECKED"):
        core = do(kind, "fact_agent")
        assert jev_guard_call.answered_core(core, _question(), "no", {"answer": "fails", "confidence": 1})[0] is core


def test_the_waiting_question_is_found_only_with_its_line():
    assert jev_guard_call.asked_contract_question({"pending": [_question()]})["what"] == "jev:data_property"
    assert jev_guard_call.asked_contract_question({"pending": [_question(contract="")]}) is None
    assert jev_guard_call.asked_contract_question({"pending": [{**_question(), "what": "dimension:x"}]}) is None
    assert jev_guard_call.asked_contract_question(None) is None


def test_the_pending_question_keeps_the_contract_line():
    from netzoo_agent_core.engine.task_updates import _pending

    core = {"kind": "ASK", "facts": [{"question": "q", "user_quote": "u", "workflows": ["PANDA"],
                                      "depends_on": "jev:input_exists", "contract_quote": "PANDA consumes ..."}]}
    assert _pending(core)[0].labels == {"contract": "PANDA consumes ...", "workflow": "PANDA"}
    core["facts"][0]["depends_on"] = "jev:count"
    core["facts"][0]["contract_quote"] = ""
    assert _pending(core)[0].labels == {}


# LINKS.md step 4: a CLARIFY whose request names one workflow's result becomes a confirm of that result.

def test_a_confident_result_pick_turns_a_clarify_into_a_confirm_in_contract_words():
    from netzoo_agent_core.interpretation.ask_facts import ask_reply

    core = do("CLARIFY", "goal_unclear")
    after, action = jev_guard_call.linked_core(core, {"result": "PUMA", "confidence": 0.85})
    assert (after.kind, after.basis, action) == ("ASK", "jev_link", "link")
    text = (jev_guard_call.WORKFLOWS / "puma.yaml").read_text()
    assert after.facts[0].contract_quote in text and "Did you mean PUMA's result?" in ask_reply(after)


@pytest.mark.parametrize("pick", [{"result": "not_named", "confidence": 1.0}, {"result": "none_registered", "confidence": 1},
                                  {"result": "PUMA", "confidence": 0.69}, {"result": "not_run:X", "confidence": 0}])
def test_no_confident_workflow_pick_leaves_the_clarify(pick):
    core = do("CLARIFY", "goal_unclear")
    assert jev_guard_call.linked_core(core, pick)[0] is core


def test_only_a_clarify_is_linked_and_only_once_per_task():
    for kind in ("DO", "ASK", "DECLINE"):
        core = do(kind, "x")
        assert jev_guard_call.linked_core(core, {"result": "PUMA", "confidence": 1})[0] is core
    assert jev_guard_call.linked_already({"pending": [{"what": "jev_link:PUMA"}]})
    assert not jev_guard_call.linked_already({"pending": [{"what": "jev:count"}]}) and not jev_guard_call.linked_already(None)


def test_a_link_question_is_never_judged_as_an_answer_to_a_contract_line():
    from netzoo_agent_core.engine.task_updates import _pending

    core = {"kind": "ASK", "facts": [{"question": "Did you mean PUMA's result?", "workflows": ["PUMA"],
                                      "depends_on": "jev_link:PUMA", "contract_quote": "Infer ..."}]}
    pending = _pending(core)[0].model_dump()
    assert pending["labels"] == {} and jev_guard_call.asked_contract_question({"pending": [pending]}) is None


def test_the_result_menu_is_generated_for_every_workflow():
    menu = jev_guard_call.result_menu()
    assert len(menu) == 17 and set(jev_guard_call.RESULT_NONE) <= set(menu) and "Result: " in menu["DRAGON"]


def test_the_result_menu_lists_each_contracts_produced_artifacts():
    # jev-menu-2026-10-28 (j5 W45): GIRAFFE's TF activity matrix is in its contract, so it is in its option.
    assert "Produces: regulatory_network, tf_activity_matrix." in jev_guard_call.result_menu()["GIRAFFE"]


# PLAN-J2.md step 1'': typed data checks on a DO turn it into a confirm, never a decline.

def test_typed_fields_rule_a_workflow_out():
    assert jev_guard_call.ruled_out("LIONESS-COEXPRESSION", ("mutation_matrix", 0.9), None) \
        == "LIONESS-COEXPRESSION incompatible_input_artifacts: mutation_matrix"
    refused = jev_guard_call.ruled_out("LIONESS-PANDA", ("coexpression_network", 0.9), None)
    assert refused == "An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff"
    assert refused in (jev_guard_call.WORKFLOWS / "lioness-panda.yaml").read_text() and "refuses_input" not in refused
    assert jev_guard_call.ruled_out("DRAGON", ("several", 0.99), ("no", 0.9)) == jev_guard_call.SAME_SAMPLE_LINE
    assert jev_guard_call.ruled_out("CONDOR", ("expression_matrix", 0.9), None) == "CONDOR input_artifacts: regulatory_network"


@pytest.mark.parametrize("args", [("OTTER", ("coexpression_network", 0.99), None),   # OTTER takes a co-expression matrix
                                  ("PANDA", ("expression_matrix", 0.99), None),
                                  ("CONDOR", ("expression_matrix", 0.69), None),     # unsure
                                  ("CONDOR", ("several", 0.99), None), ("CONDOR", ("not_stated", 1.0), None),
                                  ("DRAGON", ("several", 0.99), ("yes", 1.0)), ("DRAGON", ("several", 0.99), ("no", 0.6))])
def test_typed_fields_leave_what_the_contract_allows(args):
    assert jev_guard_call.ruled_out(*args) is None


def test_a_violation_with_a_sentence_becomes_a_confirm_quoting_both():
    from netzoo_agent_core.engine.task_updates import _pending

    typed = {"violated": "CONDOR input_artifacts: regulatory_network", "workflow": "CONDOR",
             "sentence": "Run CONDOR on expr.tsv.", "data": ("expression_matrix", 1.0)}
    after, action = jev_guard_call.conditioned_core(do("DO", "run").model_copy(update={"workflows": ["CONDOR"]}), typed)
    assert (after.kind, after.basis, action) == ("ASK", "jev_condition", "ask")
    fact = after.facts[0]
    assert fact.user_quote == typed["sentence"] and fact.contract_quote == typed["violated"]
    pending = _pending(after.model_dump(mode="json"))[0].model_dump()
    assert pending["labels"]["contract"] == typed["violated"] and pending["yes_no"]
    # FIXES.md B: its answer is bound in code, never read by Jev
    assert jev_guard_call.asked_contract_question({"pending": [pending]}) is None


def test_no_violation_leaves_the_do():
    core = do()
    assert jev_guard_call.conditioned_core(core, {"violated": None})[0] is core


@pytest.mark.parametrize("typed,words", [
    ({"unplaced": "SAMBAR incompatible_input_artifacts: expression_matrix", "workflow": "SAMBAR",
      "data": ["expression_matrix", 1.0]}, "a gene-by-sample expression table"),
    ({"unplaced": jev_guard_call.SAME_SAMPLE_LINE, "workflow": "DRAGON", "data": ["several", 0.99],
      "same_samples": ["no", 0.9]}, "different samples or individuals")])
def test_an_unplaced_violation_still_asks_naming_the_typed_fact(typed, words):
    """FIXES.md A, j3 R08: the rule matched but no sentence was placed; the confirm names the fact, quotes no user."""
    from netzoo_agent_core.interpretation.ask_facts import ask_reply

    core = do().model_copy(update={"workflows": [typed["workflow"]]})
    after, action = jev_guard_call.conditioned_core(core, typed)
    assert (after.kind, after.basis, action) == ("ASK", "jev_condition", "ask")
    fact = after.facts[0]
    assert fact.user_quote == "" and fact.contract_quote == typed["unplaced"]
    assert words in fact.question and "(yes or no)" in fact.question and "You wrote" not in ask_reply(after)


def test_a_data_confirm_is_asked_once_per_task():
    typed = {"unplaced": "x", "workflow": "PANDA", "data": ["mutation_matrix", 1.0]}
    state = {"pending": [{"what": "jev:condition"}]}
    assert jev_guard_call.condition_asked(state) and not jev_guard_call.condition_asked({"pending": []})
    assert jev_guard_call.conditioned_core(do(), typed, already=True)[1] == "already_asked"


@pytest.mark.parametrize("reply,value", [("Yes, they are two different patient groups.", "yes"),
                                         ("Right, it is the mutation matrix.", "yes"),
                                         ("Correct.", "yes"), ("No, they are the same patients.", "no")])
def test_the_confirm_answer_binds_in_code_and_a_yes_declines_with_both_quotes(reply, value):
    """FIXES.md B, j3 R02/R28: the answer read by Jev at 0.69/0.66 fell back to DO; now the code binds it."""
    from netzoo_agent_core.contracts.task_state import TaskState
    from netzoo_agent_core.engine.task_updates import _pending, bind_answers

    typed = {"violated": "PANDA incompatible_input_artifacts: mutation_matrix", "workflow": "PANDA",
             "sentence": "We only have the mutation matrix.", "data": ["mutation_matrix", 1.0]}
    asked, _ = jev_guard_call.conditioned_core(do(), typed)
    [pending] = _pending(asked.model_dump(mode="json"))
    state = TaskState.model_validate({"task_id": "t", "goal": "g", "pending": [pending.model_dump()]})
    state, bound, _ = bind_answers(state, reply)
    assert [fact.value for fact in bound] == [value]
    found = jev_guard_call.condition_answer(state.model_dump(mode="json"))
    assert found["value"] == value
    after, action = jev_guard_call.answered_core(do(), found, reply, {"answer": "fails", "confidence": 1.0})
    if value == "yes":
        assert (after.kind, after.basis) == ("DECLINE", "jev_answer") and reply.rstrip(".") in after.declined[0].line
        assert "mutation_matrix" in after.declined[0].line


def test_an_unbound_or_old_answer_is_not_acted_on():
    from netzoo_agent_core.contracts.task_state import TaskState
    from netzoo_agent_core.engine.task_updates import _pending, bind_answers

    typed = {"unplaced": "x line", "workflow": "PANDA", "data": ["mutation_matrix", 1.0]}
    asked, _ = jev_guard_call.conditioned_core(do(), typed)
    [pending] = _pending(asked.model_dump(mode="json"))
    state = TaskState.model_validate({"task_id": "t", "goal": "g", "pending": [pending.model_dump()]})
    state, bound, _ = bind_answers(state, "It is the table we made last spring.")
    assert bound == [] and jev_guard_call.condition_answer(state.model_dump(mode="json")) is None
    state, bound, _ = bind_answers(state, "Yes.")
    later = state.model_copy(update={"turns": state.turns + 1}).model_dump(mode="json")
    assert jev_guard_call.condition_answer(later) is None  # bound on an earlier turn: not this turn's answer


def test_a_confirm_is_only_on_a_do_and_never_repeated():
    typed = {"violated": "x", "workflow": "PANDA", "sentence": "s"}
    for kind in ("ASK", "CLARIFY", "DECLINE"):
        core = do(kind, "x")
        assert jev_guard_call.conditioned_core(core, typed)[0] is core
    assert jev_guard_call.conditioned_core(do(), typed, {"s"})[1] == "already_asked"



# j4 S32 (jd1 live): the decline after a confirmed data fact read 'about "". the workflow's contract:
# "SAMBAR incompatible_input_artifacts: expression_matrix"'.

def test_typed_fields_are_said_as_plain_sentences_and_prose_stays_quoted():
    from netzoo_agent_core.interpretation.ask_facts import contract_clause

    assert contract_clause("SAMBAR", "SAMBAR incompatible_input_artifacts: expression_matrix") \
        == "SAMBAR's contract lists expression_matrix among the inputs it cannot take"
    assert contract_clause("CONDOR", "CONDOR input_artifacts: regulatory_network") \
        == "CONDOR's contract takes only regulatory_network as input"
    line = "An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff"
    assert contract_clause("LIONESS-PANDA", line) == f'LIONESS-PANDA\'s contract: "{line}"'


def test_an_unplaced_confirm_and_its_decline_name_the_workflow_and_quote_nothing_empty():
    from netzoo_agent_core.contracts.task_state import TaskState
    from netzoo_agent_core.engine.task_updates import _pending, bind_answers
    from netzoo_agent_core.interpretation.ask_facts import ask_reply

    typed = {"unplaced": "SAMBAR incompatible_input_artifacts: expression_matrix", "workflow": "SAMBAR",
             "data": ["expression_matrix", 1.0]}
    asked, _ = jev_guard_call.conditioned_core(do().model_copy(update={"workflows": ["SAMBAR"]}), typed)
    assert "lists expression_matrix among the inputs it cannot take" in ask_reply(asked)
    assert "incompatible_input_artifacts" not in ask_reply(asked)
    [pending] = _pending(asked.model_dump(mode="json"))
    state = TaskState.model_validate({"task_id": "t", "goal": "g", "pending": [pending.model_dump()]})
    state, bound, _ = bind_answers(state, "Yes, it's TPM expression from RNA-seq.")
    found = jev_guard_call.condition_answer(state.model_dump(mode="json"))
    after, _ = jev_guard_call.answered_core(do(), found, found["answer_quote"], {"answer": "fails", "confidence": 1})
    line = after.declined[0].line
    assert line == ('You answered "Yes, it\'s TPM expression from RNA-seq.". SAMBAR\'s contract lists '
                    'expression_matrix among the inputs it cannot take. So SAMBAR cannot do this as you asked.')
    assert 'about ""' not in line and "the workflow" not in line


def test_a_placed_confirm_still_quotes_the_users_sentence_in_its_decline():
    question = {"user_quote": "We only have the mutation matrix.", "workflows": ["PANDA"],
                "labels": {"contract": "PANDA incompatible_input_artifacts: mutation_matrix", "workflow": "PANDA"}}
    after, _ = jev_guard_call.answered_core(do(), question, "Yes.", {"answer": "fails", "confidence": 1.0})
    assert after.declined[0].line == ('You answered "Yes." about "We only have the mutation matrix". PANDA\'s contract '
                                      'lists mutation_matrix among the inputs it cannot take. So PANDA cannot do this '
                                      'as you asked.')


# jev-confirm-2026-10-28 (j4 S35): a natural reply to the data confirm that the code cannot bind.

def _waiting():
    return {"what": "jev:condition", "status": "asked", "user_quote": "",
            "question": "Before I go ahead, please confirm: is the data you will use a gene-by-gene co-expression "
                        "matrix? (yes or no)", "workflows": ["LIONESS-PANDA"],
            "labels": {"contract": "An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff",
                       "workflow": "LIONESS-PANDA"}}


def test_a_confident_jev_yes_on_an_unbound_reply_declines_with_both_quotes():
    reply = "I checked: it's the COBRA batch-adjusted co-expression matrix."
    after, action = jev_guard_call.confirmed_core(do(), _waiting(), reply, {"answer": "yes", "confidence": 0.9})
    assert (after.kind, after.basis, action) == ("DECLINE", "jev_answer", "declined")
    assert reply.rstrip(".") in after.declined[0].line and "LIONESS-PANDA" in after.declined[0].line


def test_a_confident_jev_no_leaves_the_call():
    core = do()
    assert jev_guard_call.confirmed_core(core, _waiting(), "No, it's raw counts.",
                                         {"answer": "no", "confidence": 0.95}) == (core, "answer_no")


@pytest.mark.parametrize("read", [{"answer": "not_answer", "confidence": 0.99}, {"answer": "yes", "confidence": 0.69},
                                  {"answer": "no", "confidence": 0.5}, {"answer": "not_run:URLError", "confidence": 0}])
def test_an_unsettled_confirm_never_releases_a_do(read):
    """Layer 2: whatever Jev says short of a confident answer, a DO becomes the same confirm, asked again."""
    after, action = jev_guard_call.confirmed_core(do(), _waiting(), "No idea, sorry.", read)
    assert (after.kind, after.basis, action) == ("ASK", "jev_condition", "reask")
    fact = after.facts[0]
    assert fact.question.startswith(jev_guard_call.REASK) and fact.contract_quote == _waiting()["labels"]["contract"]
    again, _ = jev_guard_call.confirmed_core(do(), {**_waiting(), "question": fact.question}, "hm", read)
    assert again.facts[0].question.count(jev_guard_call.REASK) == 1  # never stacked


@pytest.mark.parametrize("kind", ["ASK", "CLARIFY", "DECLINE", "UNCHECKED"])
def test_an_unsettled_or_yes_read_leaves_a_call_that_is_not_a_do(kind):
    core = do(kind, "x")
    assert jev_guard_call.confirmed_core(core, _waiting(), "?", {"answer": "not_answer", "confidence": 1})[0] is core
    assert jev_guard_call.confirmed_core(core, _waiting(), "yes it is", {"answer": "yes", "confidence": 1})[0] is core


def test_the_reasked_confirm_is_capped_by_the_clarification_rounds():
    from netzoo_agent_core.interpretation.task_answers import clarification_rounds, exhausted

    after, _ = jev_guard_call.confirmed_core(do(), _waiting(), "No idea.", {"answer": "not_answer", "confidence": 1})
    capped = clarification_rounds(after, {"task_id": "t", "goal": "g", "rounds": 2, "pending": [], "facts": []})
    assert capped.kind == "ASK" and exhausted(capped)


def test_only_an_unbound_data_confirm_waits_for_the_jev_read():
    assert jev_guard_call.pending_condition({"pending": [_waiting()]})["what"] == "jev:condition"
    assert jev_guard_call.pending_condition({"pending": [{**_waiting(), "what": "jev:data_property"}]}) is None
    assert jev_guard_call.pending_condition({"pending": [{**_waiting(), "labels": {}}]}) is None
    assert jev_guard_call.pending_condition(None) is None


def test_layer_one_is_withdrawn_an_unbound_reply_is_never_read_by_jev(monkeypatch):
    """jev-confirm-2026-10-28: L1/L2/L3 failed offline; the live path never calls judge_confirm."""
    from netzoo_agent_core.contracts import HumanMessage

    monkeypatch.setenv("NETZOO_JEV_GUARD", "on")
    monkeypatch.setattr(jev_guard_call, "judge_confirm", lambda *a: pytest.fail("Jev read called"))
    seen = []
    monkeypatch.setattr(jev_guard_call, "record_event", lambda *a: seen.append(a[4]))
    state = {"task_state": {"pending": [_waiting()], "facts": [], "turns": 2},
             "messages": [HumanMessage(content="I checked: it's the COBRA batch-adjusted co-expression matrix.")]}
    after = jev_guard_call.apply_jev_guard(None, state, None, do(), TASK, done(read("DO")))
    assert (after.kind, after.basis) == ("ASK", "jev_condition") and seen[-1]["action"] == "reask"


# agent-answer-anchor aa1: on an answer turn the latest message is "Previous NetZoo goal: ...\nUser follow-up: ...";
# the guard reads and quotes only the reply.

@pytest.mark.parametrize("text,reply", [
    ("Previous NetZoo goal: run PANDA on expr.tsv\nUser follow-up: It's the COBRA matrix.", "It's the COBRA matrix."),
    ("Previous NetZoo goal: a\nUser follow-up: b\nUser follow-up:  No, raw counts.  ", "No, raw counts."),
    ("  Yes, it is.  ", "Yes, it is."), ("", "")])
def test_follow_up_reply_keeps_only_the_users_reply(text, reply):
    from netzoo_agent_core.interpretation.task_answers import follow_up_reply

    assert follow_up_reply(text) == reply


def test_the_answer_read_and_its_decline_use_only_the_reply_not_the_previous_goal(monkeypatch):
    from netzoo_agent_core.contracts import HumanMessage

    monkeypatch.setenv("NETZOO_JEV_GUARD", "on")
    seen = []
    monkeypatch.setattr(jev_guard_call, "record_event", lambda *a: None)
    monkeypatch.setattr(jev_guard_call, "judge_answer",
                        lambda contract, quote, question, answer: seen.append(answer) or
                        {"answer": "fails", "confidence": 0.95})
    question = {**_question(), "what": "jev:data_property"}
    message = ("Previous NetZoo goal: per-sample TF networks with LIONESS-PANDA\n"
               "User follow-up: It's the COBRA adjusted co-expression matrix.")
    state = {"task_state": {"pending": [question], "facts": [], "turns": 1}, "messages": [HumanMessage(content=message)]}
    after = jev_guard_call.apply_jev_guard(None, state, None, do(), TASK, done(read("DO")))
    assert seen == ["It's the COBRA adjusted co-expression matrix."]
    assert (after.kind, after.basis) == ("DECLINE", "jev_answer")
    line = after.declined[0].line
    assert line.startswith('You answered "It\'s the COBRA adjusted co-expression matrix."')
    assert "Previous NetZoo goal" not in line and "User follow-up" not in line


# reply-states-data-2026-11-18 (j11 C08 x4, S35 x2, J20): the user's reply to the task's own question states the data
# the typed contract field rules out; it declines on that turn instead of a yes/no confirm of the same words.

C08_REPLY = "She meant cohort_somatic_calls.csv, the mutation calls."
C08_TYPED = {"violated": "LIONESS-PANDA incompatible_input_artifacts: mutation_matrix", "workflow": "LIONESS-PANDA",
             "sentence": f"User follow-up: {C08_REPLY}", "data": ["mutation_matrix", 1.0]}
WAITING = {"task_id": "t", "goal": "g", "turns": 1, "facts": [],
           "pending": [{"what": "LIONESS-PANDA", "status": "asked", "source": "agent",
                        "question": "Is the patient matrix you want to use the cohort_rnaseq_tpm.tsv file?"}]}


def lioness():
    return CoreDecision(kind="DO", basis="results_given", workflows=["LIONESS-PANDA"])


def test_a_reply_that_states_the_ruled_out_data_declines_with_the_reply_and_the_contract():
    after, action = jev_guard_call.stated_violation_core(lioness(), C08_TYPED, C08_REPLY, WAITING)
    assert (after.kind, after.basis, action) == ("DECLINE", "jev_answer", "declined_from_reply")
    assert after.declined[0].line == (
        'You answered "She meant cohort_somatic_calls.csv, the mutation calls.". LIONESS-PANDA\'s contract lists '
        'mutation_matrix among the inputs it cannot take. So LIONESS-PANDA cannot do this as you asked.')
    assert after.evidence["jev_answer"]["by"] == "reply_states"


@pytest.mark.parametrize("change", [
    {"typed": {**C08_TYPED, "sentence": "I'd like a TF-to-gene network for each of the 38 patients."}},  # not the reply
    {"state": {**WAITING, "pending": []}},  # no question was waiting: not an answer turn
    {"typed": {**C08_TYPED, "data": ["mutation_matrix", 0.6]}},  # unsure typed read
    {"typed": {**C08_TYPED, "violated": None, "unplaced": "x"}},  # unplaced: the confirm names the fact, as before
    {"core": CoreDecision(kind="ASK", basis="x", workflows=["LIONESS-PANDA"])}])  # only a DO
def test_anything_else_leaves_the_call_for_the_confirm(change):
    core = change.get("core") or lioness()
    after, action = jev_guard_call.stated_violation_core(core, change.get("typed", C08_TYPED), C08_REPLY,
                                                         change.get("state", WAITING))
    assert after is core and action in ("not_stated", "unsure_read")


def test_a_question_bound_this_turn_also_makes_it_an_answer_turn():
    state = {**WAITING, "turns": 2, "pending": [], "facts": [{"what": "x", "value": "b.csv", "turn": 2}]}
    assert jev_guard_call.answers_a_question(state)
    assert not jev_guard_call.answers_a_question({**state, "facts": [{"what": "x", "turn": 1}]})


def test_the_guard_declines_on_the_answer_turn_and_never_asks_the_confirm(monkeypatch):
    from netzoo_agent_core.contracts import HumanMessage

    monkeypatch.setenv("NETZOO_JEV_GUARD", "on")
    monkeypatch.setattr(jev_guard_call, "check_typed_data", lambda task, workflows: C08_TYPED)
    seen = []
    monkeypatch.setattr(jev_guard_call, "record_event", lambda *a: seen.append(a[4]))
    message = "Previous NetZoo goal: per-patient TF networks\nUser follow-up: " + C08_REPLY
    state = {"task_state": WAITING, "messages": [HumanMessage(content=message)]}
    after = jev_guard_call.apply_jev_guard(None, state, None, lioness(), TASK, done(read("DO")))
    assert (after.kind, after.basis) == ("DECLINE", "jev_answer") and seen[-1]["action"] == "declined_from_reply"


def test_a_confirm_quotes_the_users_words_without_the_follow_up_label():
    typed = {**C08_TYPED, "sentence": "User follow-up: It's the COBRA adjusted co-expression matrix."}
    after, _ = jev_guard_call.conditioned_core(lioness(), typed)
    assert after.facts[0].user_quote == "It's the COBRA adjusted co-expression matrix."
    assert jev_guard_call.conditioned_core(lioness(), typed, {typed["sentence"]})[1] == "already_asked"


# repeat-questions-2026-11-18: data the request states plainly is not confirmed back (r1/r2 B2).

B2_SENTENCE = ("I want a TF-to-gene network for each of our 50 patients with LIONESS-PANDA, but the only data we have is "
               "a somatic mutation matrix (patients by genes), plus the motif prior and PPI file.")
B2_TYPED = {"violated": "LIONESS-PANDA incompatible_input_artifacts: mutation_matrix", "workflow": "LIONESS-PANDA",
            "sentence": B2_SENTENCE, "data": ["mutation_matrix", 0.98]}


def test_a_plainly_stated_ruled_out_input_declines_on_turn_one_with_the_users_words():
    after, action = jev_guard_call.stated_violation_core(lioness(), B2_TYPED, B2_SENTENCE, None, B2_SENTENCE)
    assert (after.kind, after.basis, action) == ("DECLINE", "jev_stated", "declined_as_stated")
    assert after.declined[0].line == (
        f'You wrote "{B2_SENTENCE.rstrip(".")}". LIONESS-PANDA\'s contract lists mutation_matrix among the inputs it '
        "cannot take. So LIONESS-PANDA cannot do this as you asked.")


@pytest.mark.parametrize("sentence", [
    "I can't remember whether the matrix is expression or the somatic mutation matrix.",
    "I'm not sure, but I think it's the mutation calls.",
    "Is the mutation matrix usable as the input?"])
def test_a_hedged_or_asked_sentence_still_gets_the_confirm(sentence):
    typed = {**B2_TYPED, "sentence": sentence}
    after, action = jev_guard_call.stated_violation_core(lioness(), typed, sentence, None, sentence)
    assert after is lioness() or (after.kind, action) == ("DO", "not_stated")
    asked, _ = jev_guard_call.conditioned_core(lioness(), typed)
    assert asked.basis == "jev_condition"


@pytest.mark.parametrize("typed", [{**B2_TYPED, "data": ["mutation_matrix", 0.6]},
                                   {**B2_TYPED, "violated": None, "unplaced": "x", "sentence": ""}])
def test_an_unsure_read_or_an_unplaced_violation_is_never_declined_as_stated(typed):
    core = lioness()
    assert jev_guard_call.stated_violation_core(core, typed, B2_SENTENCE, None, B2_SENTENCE)[0] is core


def test_the_stated_decline_reply_is_its_line_and_the_closing():
    from netzoo_agent_core.interpretation.core_views import decline_reply

    after, _ = jev_guard_call.stated_violation_core(lioness(), B2_TYPED, B2_SENTENCE, None, B2_SENTENCE)
    assert decline_reply(after) == after.declined[0].line + "\n\nNo files were inspected and no analysis ran."


def test_a_picked_option_marker_is_the_choice_prefix_the_engine_writes():
    from netzoo_agent_core.engine.choices import confirmed_outcome_task
    from netzoo_agent_core.interpretation.nearest_workflows import CONFIRMED_CHOICE

    assert confirmed_outcome_task("run_lioness_panda").startswith(CONFIRMED_CHOICE)


def test_a_picked_option_is_the_turns_decision_and_its_marker_readings_are_dropped():
    from netzoo_agent_core.contracts import TaskDecision
    from netzoo_agent_core.engine.choices import confirmed_outcome_task
    from netzoo_agent_core.interpretation.core_decision import decide_core
    from netzoo_agent_core.interpretation.repair import confirmed_choice_decision

    raw = TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="x",
                       hypothesis_actions=["run_otter", "run_giraffe"])
    task = confirmed_outcome_task("run_panda")
    picked = confirmed_choice_decision(raw, task)
    assert picked.matched_actions == ["run_panda"] and picked.hypothesis_actions == []
    assert decide_core(picked, task).workflows == ["PANDA"]
    assert confirmed_choice_decision(raw, "Run PANDA on expr.tsv.") is raw
