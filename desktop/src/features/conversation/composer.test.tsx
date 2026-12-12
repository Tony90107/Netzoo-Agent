import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { makeView } from "../../test-support/fixtures";
import { InputArea } from "./InputArea";
import { MessageActions } from "./Conversation";
import { insertIntoComposer, pathsText, rememberSent } from "./composerBus";
import { findRanges } from "./FindBar";

const box = () => screen.getByRole("textbox") as HTMLTextAreaElement;

function mount() {
  const onAnswer = vi.fn();
  render(<InputArea view={makeView({ prompt_kind: "main" })} busy={false} onAnswer={onAnswer} onApprove={vi.fn()} onDecline={vi.fn()} />);
  return onAnswer;
}

beforeEach(() => { localStorage.clear(); });
afterEach(cleanup);

describe("composer bus", () => {
  it("quotes paths with spaces, one per line", () => {
    expect(pathsText(["data/a.csv", "data/my file.csv"])).toBe('data/a.csv\n"data/my file.csv"');
  });

  it("inserts dropped paths into the box, and Edit replaces its text", () => {
    mount();
    fireEvent.change(box(), { target: { value: "use" } });
    act(() => insertIntoComposer({ text: "data/x.csv" }));
    expect(box().value).toBe("use data/x.csv");
    act(() => insertIntoComposer({ text: "run PANDA", replace: true }));
    expect(box().value).toBe("run PANDA");
  });

  it("keeps text sent while no box is on screen for the next one", () => {
    insertIntoComposer({ text: "waiting text", replace: true });
    mount();
    expect(box().value).toBe("waiting text");
  });

  it("Edit on a sent message puts it back in the box", () => {
    mount();
    render(<MessageActions text="earlier question" editable canEdit />);
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(box().value).toBe("earlier question");
  });
});

describe("message history", () => {
  it("↑ in an empty box recalls earlier messages and ↓ goes back to empty", () => {
    rememberSent("first");
    rememberSent("second");
    mount();
    fireEvent.keyDown(box(), { key: "ArrowUp" });
    expect(box().value).toBe("second");
    fireEvent.keyDown(box(), { key: "ArrowUp" });
    expect(box().value).toBe("first");
    box().setSelectionRange(box().value.length, box().value.length);
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    expect(box().value).toBe("second");
    box().setSelectionRange(box().value.length, box().value.length);
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    expect(box().value).toBe("");
  });

  it("↑ leaves typed text alone, and sending records the message", () => {
    const onAnswer = mount();
    fireEvent.change(box(), { target: { value: "draft" } });
    fireEvent.keyDown(box(), { key: "ArrowUp" });
    expect(box().value).toBe("draft");
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(onAnswer).toHaveBeenCalledWith("draft");
    fireEvent.keyDown(box(), { key: "ArrowUp" });
    expect(box().value).toBe("draft");
  });
});

describe("find in conversation", () => {
  it("finds every case-insensitive match in visible text only", () => {
    const root = document.createElement("div");
    root.innerHTML = `<p>PANDA and panda</p><div class="msg__actions"><button>panda</button></div>
      <details><summary>Panda summary</summary><p>hidden panda</p></details>`;
    document.body.append(root);
    const ranges = findRanges(root, "Panda");
    expect(ranges.map((range) => range.toString())).toEqual(["PANDA", "panda", "Panda"]);
    expect(findRanges(root, "  ")).toEqual([]);
    root.remove();
  });
});
