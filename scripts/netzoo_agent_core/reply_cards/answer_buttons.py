"""The ASK card's buttons (answer-buttons-2026-10-31): the core's one question as `ReplyChoices`, built from the same
pending question the binder reads (`engine.answer_buttons.buttons`), with the row for the user's own answer."""
from __future__ import annotations

from ..engine.answer_buttons import buttons, buttons_mode
from .contracts import MAX_OPTIONS, ReplyChoices, ReplyOption

__all__ = ["ask_choices", "folder_offer_choices"]


def ask_choices(core) -> ReplyChoices | None:
    """The buttons of an ASK call's single question, or None (flag off, no closed answers, or several questions)."""
    from ..engine.task_updates import _pending
    from .phrases import clip

    if buttons_mode() != "on" or core is None or core.kind != "ASK" or len(core.facts) != 1:
        return None
    asked = [question for question in _pending(core.model_dump(mode="json")) if question.status == "asked"]
    found = buttons(asked[0]) if len(asked) == 1 else []
    if not found or len(found) > MAX_OPTIONS:
        return None
    options = [ReplyOption(key=f"answer-{index}", label=clip(label, 80), answer=clip(answer, 600))
               for index, (_value, label, answer) in enumerate(found, 1)]
    return ReplyChoices(header="Answer", question=clip(asked[0].question, 400), options=options, allow_other=True,
                        ordering="In the order the question names them.")


def folder_offer_choices(core) -> ReplyChoices | None:
    """R15c (2026-11-27, user): the lean question that offers one folder in data/ gets a button to use it; the row for
    the user's own answer takes other paths. The click sends "yes", which `lean.local_inputs.with_chosen_folder` turns
    into "yes, use the files in <folder>". An offer of several folders gets one button per folder, each naming it (a
    bare "yes" there would answer several things at once); any other lean question gets none."""
    from ..lean.local_inputs import chosen_folder, offered_folders
    from .phrases import clip

    if core is None or core.kind != "ASK" or len(core.facts) != 1:
        return None
    question = core.facts[0].question
    if folder := chosen_folder(question, "yes"):
        return ReplyChoices(header="Answer", question=clip(question.splitlines()[-1], 400),
                            options=[ReplyOption(key="answer-1", label=clip(f"Yes, use {folder}", 80), answer="yes")],
                            allow_other=True, ordering="The one folder found; type your own paths instead if you prefer.")
    # 2026-11-28: several folders fit; each gets a button that names its folder ("use the files in data/x"), which the
    # next reading takes as a named folder. Not when the offer also asks something else: one click cannot answer both.
    folders = offered_folders(question)
    if len(folders) < 2 or "Also tell me:" in question:
        return None
    return ReplyChoices(header="Folder", question=clip(question.splitlines()[-1], 400),
                        options=[ReplyOption(key=f"answer-{index}", label=clip(f"Use {folder}", 80),
                                             answer=f"use the files in {folder}")
                                 for index, folder in enumerate(folders, start=1)],
                        allow_other=True, ordering="The folders found in data/, in the order listed; type your own "
                                                   "paths instead if you prefer.")
