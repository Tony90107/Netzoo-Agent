import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";

import { makeCard, makeOption, makeView } from "../../test-support/fixtures";
import { emptySession, type SessionState } from "../../transport/session";
import type { TraceEvent } from "../../transport/protocol";
import { Conversation, runImages } from "./Conversation";

const baseTime = Date.parse("2026-10-14T10:00:00.000Z");

function event(sequence: number, node: string, eventType: string, payload: Record<string, unknown> = {}): TraceEvent {
  const at = new Date(baseTime + sequence * 1000).toISOString();
  return {
    schema_version: 1,
    event_id: `event-${sequence}`,
    run_id: "run-1",
    sequence,
    event_type: eventType,
    occurred_at: at,
    recorded_at: at,
    node,
    parent_event_id: null,
    visibility: "shareable",
    payload,
    previous_hash: "",
    event_hash: "",
  };
}

function session(overrides: Partial<SessionState> = {}): SessionState {
  return {
    ...emptySession("session-1"),
    entries: [{ kind: "user", id: 1, text: "Analyze my expression data", at: new Date(baseTime).toISOString() }],
    ...overrides,
  };
}

const callbacks = {
  onAnswer: vi.fn(),
  onSlash: vi.fn(),
  onApprove: vi.fn(),
  onDecline: vi.fn(),
  onCancel: vi.fn(),
};

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => { cleanup(); window.localStorage.clear(); });

/** The folded "Show every step" list, where each step's findings are listed. */
const stepList = (container: HTMLElement) => within(container.querySelector("details.turn-live__steps") as HTMLElement);
/** The turn as shown: step lines, action groups and notes, each as its text. */
const flow = (container: HTMLElement) => [...container.querySelectorAll(".turn-flow > *")].map((item) => item.textContent);
const groups = (container: HTMLElement) => [...container.querySelectorAll(".turn-group")] as HTMLElement[];
const openGroup = (group: HTMLElement) => fireEvent.click(group.querySelector(".turn-group__head") as HTMLElement);

it("shows live source, decision, and tool steps before the answer, then keeps them for review", () => {
  const initial = session({
    busy: true,
    progress: "Checking inputs",
    trace: [
      event(1, "cli", "run.started"),
      event(2, "apply_project_policy", "node.started"),
      event(3, "apply_project_policy", "policy.loaded", { agents_path: "/work/AGENTS.md" }),
      event(4, "classify", "node.started"),
    ],
  });
  const view = render(<Conversation session={initial} {...callbacks} />);
  // One live line says what is happening; every step is folded away; bookkeeping steps stay out of the way.
  expect(screen.getByText("Reading your request…")).toBeTruthy();
  expect(flow(view.container)).toEqual(["Reading your request — to work out which workflow fits what you asked"]);
  expect(stepList(view.container).getByText("Reading your request")).toBeTruthy();
  expect(screen.queryByText("Used project policy: /work/AGENTS.md")).toBeNull();
  expect((view.container.querySelector("details.turn-live__steps") as HTMLDetailsElement).open).toBe(false);
  // The step box says what is happening; the row under it keeps only Interrupt.
  expect(screen.queryByText("Checking inputs")).toBeNull();
  expect(screen.getByText("Interrupt")).toBeTruthy();

  const completed = session({
    busy: false,
    view: makeView(),
    entries: [
      initial.entries[0],
      { kind: "agent", id: 2, text: "Analysis is ready.", at: new Date(baseTime + 13_000).toISOString() },
    ],
    trace: [
      ...initial.trace,
      event(5, "classify", "decision.recorded", { action: "run_panda", reason: "Network inference matches the requested output." }),
      event(6, "plan", "plan.created", { workflow: "PANDA", status: "ready", evidence: [{ field: "expression_file", status: "provided", value: "/work/data/expression.tsv" }] }),
      event(7, "execute_tool", "tool.started", { action: "web_search", purpose: "Retrieve method references", lookup: { query: "PANDA network method" } }),
      event(8, "execute_tool", "tool.completed", { action: "web_search", status: "success", summary: "Sources retrieved", source_refs: [{ title: "Method paper", url: "https://example.org/paper" }] }),
      event(9, "execute_tool", "tool.started", { action: "run_panda", purpose: "Infer a gene network" }),
      event(10, "execute_tool", "tool.completed", { action: "run_panda", status: "success", summary: "Network file created" }),
      event(11, "evaluate", "evaluation.recorded", { status: "completed", reason: "Output validated" }),
      event(12, "cli", "run.finished", { status: "completed" }),
    ],
  });
  view.rerender(<Conversation session={completed} {...callbacks} />);

  // The recorded choice is shown; the model's prose reason is not.
  expect(screen.getByText("Selected Run PANDA")).toBeTruthy();
  expect(screen.queryByText(/Network inference matches/)).toBeNull();
  expect(stepList(view.container).getByText("Ran web search and PANDA")).toBeTruthy();
  expect(screen.getByText("Input · expression_file: /work/data/expression.tsv (provided)")).toBeTruthy();
  expect(screen.getByText("web search started: Retrieve method references")).toBeTruthy();
  expect(screen.getByText("Run PANDA started: Infer a gene network")).toBeTruthy();
  expect(screen.getByText("Tool success: Sources retrieved")).toBeTruthy();
  expect(screen.getAllByText("Search: PANDA network method")).toHaveLength(1); // the step list; its action is folded
  expect(screen.getByText("Tool success: Network file created")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Method paper" }).getAttribute("href")).toBe("https://example.org/paper");
  expect(screen.getByText("Result completed: Output validated")).toBeTruthy();
  const threadText = view.container.querySelector(".thread")?.textContent ?? "";
  expect(threadText.indexOf("Worked")).toBeLessThan(threadText.indexOf("Analysis is ready."));
  // The turn's results stay, a summary closes it, and every step is one click away; opening it sticks.
  expect(view.container.querySelector(".turn-live__summary strong")?.textContent).toMatch(/^Worked .*steps/);
  // Each step opens with its line; what it found is written out; its actions are one folded group.
  expect(flow(view.container)).toEqual([
    "Read your request — to work out which workflow fits what you asked",
    "Built a plan — to find each input the workflow needs",
    "Plan: PANDA · readyexpression_file: data/expression.tsv (provided)",
    "Ran web search and PANDA",
    "Used 2 tools›",
    "Checked the result",
  ]);
  const [tools] = groups(view.container);
  expect(tools.querySelector(".turn-group__actions")).toBeNull();
  openGroup(tools);
  const actions = [...tools.querySelectorAll(".turn-act__title")].map((title) => title.textContent);
  expect(actions).toEqual(["Web search", "Run PANDA"]);
  fireEvent.click(tools.querySelectorAll(".turn-act__head")[1]);
  expect(tools.querySelector(".turn-act__detail")?.textContent).toBe("✓ Network file created");
  expect(view.container.querySelector(".turn-live__now")).toBeNull();
  const card = view.container.querySelector("details.turn-live__steps") as HTMLDetailsElement;
  expect(card.open).toBe(false);
  card.open = true;
  fireEvent(card, new Event("toggle"));
  view.rerender(<Conversation session={{ ...completed, entries: [...completed.entries, { kind: "notice", id: 3, text: "Saved", at: new Date(baseTime + 14_000).toISOString() }] }} {...callbacks} />);
  expect(card.open).toBe(true);
});

it("says it is starting, with the seconds since the message, until the run records its first event", () => {
  const view = render(<Conversation session={session({ busy: true, trace: [] })} {...callbacks} />);
  expect(view.container.querySelector(".thread__progress .turn-live__now-text")?.textContent).toBe("Starting…");
  expect(view.container.querySelector(".thread__progress .turn-live__elapsed")).toBeTruthy();
  // An earlier turn's events (recorded before this message) do not count as this turn starting.
  const earlier = { ...event(1, "cli", "run.finished", { status: "completed" }), occurred_at: new Date(baseTime - 5000).toISOString() };
  view.rerender(<Conversation session={session({ busy: true, trace: [earlier] })} {...callbacks} />);
  expect(view.container.querySelector(".thread__progress .turn-live__now-text")?.textContent).toBe("Starting…");
  // Once the run is running, its own status line takes over and this row keeps only Interrupt.
  view.rerender(<Conversation session={session({ busy: true, trace: [event(2, "cli", "run.started"), event(3, "classify", "node.started")] })} {...callbacks} />);
  expect(view.container.querySelector(".thread__progress .turn-live__now")).toBeNull();
  expect(view.container.querySelector(".turn-live__now-text")?.textContent).toBe("Reading your request…");
});

it("does not turn arbitrary trace payloads into visible model reasoning", () => {
  render(<Conversation session={session({ busy: true, trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "routing.internal_detail", { private_reasoning: "hidden analysis text" }),
  ] })} {...callbacks} />);

  expect(screen.getAllByText("Reading your request")).toHaveLength(2); // the step line + the step list
  expect(screen.queryByText("hidden analysis text")).toBeNull();
});

it("explains a method-only run from its recorded routing decisions", () => {
  render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "routing.registry_match_completed", {
      status: "ambiguous",
      hypothesis_actions: ["run_panda", "run_lioness_panda", "run_otter", "run_giraffe"],
      matched_actions: [],
    }),
    event(4, "classify", "routing.selection_conditions_unresolved", {
      candidate_actions: ["run_panda", "run_lioness_panda", "run_otter", "run_giraffe"],
    }),
    event(5, "classify", "routing.intent_classified", { mode: "answer" }),
    event(6, "classify", "llm.completed", { status: "success" }),
    event(7, "classify", "decision.recorded", {
      action: "no_tool",
      reason: "The user is seeking guidance on methods rather than execution.",
    }),
    event(8, "plan", "plan.created", { workflow: "NO-TOOL", status: "respond_only" }),
    event(9, "cli", "run.finished", { status: "completed" }),
  ] })} {...callbacks} />);

  expect(screen.getByText("Candidate workflows: PANDA, LIONESS-PANDA, OTTER, GIRAFFE")).toBeTruthy();
  expect(screen.getByText("Registry result: ambiguous; no workflow selected")).toBeTruthy();
  expect(screen.getByText("The stated preferences did not resolve the workflow choice")).toBeTruthy();
  expect(screen.getByText("Model · 1 call")).toBeTruthy();
  expect(screen.getAllByText("Reply in the conversation; no workflow is run")).toHaveLength(2); // result line + step
  expect(screen.queryByText(/seeking guidance on methods/)).toBeNull();
  expect(screen.getByText("Response path: no workflow execution planned")).toBeTruthy();
});

it("lets the user resize the choice list while preserving room for the conversation", () => {
  const choiceView = makeView({ card: makeCard({ choices: {
    header: "Method",
    question: "Which method fits your study?",
    ordering: "",
    allow_other: true,
    options: [makeOption({ key: "run_panda", label: "PANDA", answer: "Use PANDA" })],
  } }) });
  const current = session({ view: choiceView });
  const view = render(<Conversation session={current} {...callbacks} />);
  const divider = screen.getByRole("separator", { name: /resize choices and conversation/i });
  const slot = view.container.querySelector(".composer-slot") as HTMLDivElement;
  expect(slot.style.height).toBe("320px");
  expect(view.container.querySelector(".thread")).toBeTruthy();

  fireEvent.keyDown(divider, { key: "ArrowUp" });
  expect(slot.style.height).toBe("336px");
  fireEvent(divider, new MouseEvent("pointerdown", { bubbles: true, clientY: 400 }));
  fireEvent(window, new MouseEvent("pointermove", { bubbles: true, clientY: 380 }));
  fireEvent(window, new MouseEvent("pointerup", { bubbles: true }));
  expect(slot.style.height).toBe("356px");
  expect(window.localStorage.getItem("netzoo.layout.choices-height")).toBe("356");

  view.unmount();
  const reopened = render(<Conversation session={current} {...callbacks} />);
  expect((reopened.container.querySelector(".composer-slot") as HTMLDivElement).style.height).toBe("356px");
});

it("names the models a step used, by the part of the request each call read", () => {
  render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "llm.completed", { model: "openai/gpt-4o-mini", role: "semantic_interpreter", total_tokens: 1000, status: "failed" }),
    event(4, "classify", "llm.completed", { model: "openai/gpt-4o-mini", role: "semantic_interpreter", total_tokens: 1200 }),
    event(5, "classify", "llm.completed", { model: "openai/gpt-4o-mini", role: "fact_check", total_tokens: 300 }),
    event(6, "classify", "core.decision", { kind: "ASK", workflows: ["PANDA"] }),
    event(7, "classify", "node.finished", { duration_ms: 4200 }),
    event(8, "cli", "run.paused", { status: "pending" }),
  ] })} {...callbacks} />);

  expect(screen.getByText("gpt-4o-mini · 3 calls (read the request ×2, check the stated facts) · 2,500 tokens · 1 retried")).toBeTruthy();
  expect(screen.getAllByText("Decision: ask you for what is still missing").length).toBeGreaterThan(1);
  expect(screen.getByText("Waiting for you · 4.2 s · 1 step · 3 model calls")).toBeTruthy();
});

it("shows no step box for a run that recorded no steps, such as a resume", () => {
  const view = render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "cli", "run.resumed", { session_id: "session-1" }),
  ] })} {...callbacks} />);

  expect(view.container.querySelector("details.turn-activity")).toBeNull();
});

it("names an input check in words, not by its action name", () => {
  render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "execute_tool", "node.started"),
    event(3, "execute_tool", "tool.started", { action: "inspect_inputs" }),
    event(4, "execute_tool", "tool.completed", { action: "inspect_inputs", status: "failed" }),
    event(5, "execute_tool", "node.finished", { duration_ms: 900 }),
    event(6, "cli", "run.finished", { status: "failed" }),
  ] })} {...callbacks} />);

  expect(screen.getAllByText("Checked the input files")).toHaveLength(2); // the step line + the step list
  expect(groups(document.body)[0].textContent).toBe("Used 1 tool · 1 failed›");
  expect(screen.getByText(/^Failed at "Checked the input files"/)).toBeTruthy();
  expect(screen.getByText("Problem: Check the input files: Failed")).toBeTruthy();
});

it("shows each model call as an entry while it runs, under a status line naming the step", () => {
  const live = (extra: TraceEvent[]) => session({ busy: true, trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "llm.started", { role: "lean", model: "x/particle-1", label: "deciding which workflow fits" }),
    event(4, "classify", "llm.started", { role: "lean", model: "x/particle-1", label: "reading what you want to get" }),
    ...extra,
  ] });
  const view = render(<Conversation session={live([])} {...callbacks} />);
  // While it runs, the running group is open, each call in it with a spinner.
  const entry = (title: string) => [...view.container.querySelectorAll(".turn-act")].find((item) => item.querySelector(".turn-act__title")?.textContent === title);
  expect(groups(view.container)[0].className).toContain("is-running");
  expect(groups(view.container)[0].querySelector(".turn-group__title")?.textContent).toBe("Made 2 model calls");
  expect(entry("Deciding which workflow fits")?.className).toContain("is-running");
  expect(entry("Reading what you want to get")?.className).toContain("is-running");
  expect(view.container.querySelector(".turn-live__now-text")?.textContent).toBe("Reading your request…");

  view.rerender(<Conversation session={live([
    event(5, "classify", "llm.returned", { label: "reading what you want to get", duration_ms: 3200, tokens: 1204 }),
  ])} {...callbacks} />);
  expect(entry("Reading what you want to get")?.className).toContain("is-done");
  expect(entry("Reading what you want to get")?.querySelector(".turn-act__meta")?.textContent).toBe("3.2 s");
  fireEvent.click(entry("Reading what you want to get")!.querySelector(".turn-act__head")!);
  expect(entry("Reading what you want to get")?.querySelector(".turn-act__detail")?.textContent).toBe("Model: particle-13.2 s · 1,204 tokens");
  expect(entry("Deciding which workflow fits")?.className).toContain("is-running");

  // Once the step is done, the group folds; the person can open it again.
  view.rerender(<Conversation session={{ ...live([
    event(5, "classify", "llm.returned", { label: "reading what you want to get", duration_ms: 3200, tokens: 1204 }),
    event(6, "classify", "llm.returned", { label: "deciding which workflow fits", duration_ms: 5100, tokens: 2310 }),
    event(7, "classify", "core.decision", { kind: "DO", basis: "run", workflows: ["PANDA"] }),
    event(8, "classify", "node.finished", { duration_ms: 5200 }),
    event(9, "cli", "run.finished", { status: "completed" }),
  ]), busy: false }} {...callbacks} />);
  expect(flow(view.container)).toEqual([
    "Read your request — to work out which workflow fits what you asked5.2 s",
    "Made 2 model calls›",
    "Decision: prepare a run of PANDA",
  ]);
  expect(view.container.querySelector(".turn-group__actions")).toBeNull();
});

it("words a decision by how the methods deliver, calling only a run a run", () => {
  const decided = (payload: Record<string, unknown>) => session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "core.decision", payload),
    event(4, "classify", "node.finished", { duration_ms: 10 }),
    event(5, "cli", "run.finished", { status: "completed" }),
  ] });
  const view = render(<Conversation session={decided({ kind: "DO", basis: "results_given", workflows: ["LIONESS-PANDA", "LIONESS-PUMA"] })} {...callbacks} />);
  expect(screen.getAllByText("Decision: LIONESS-PANDA, LIONESS-PUMA can give what you asked for").length).toBeGreaterThan(1);
  view.rerender(<Conversation session={decided({ kind: "DO", basis: "run", workflows: ["PANDA"] })} {...callbacks} />);
  expect(screen.getAllByText("Decision: prepare a run of PANDA").length).toBeGreaterThan(1);
});

it("shows what the request was understood as, with the words each value rests on", () => {
  render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "routing.semantic_interpretation_accepted", { reading: [{
      operation: "infer", artifact_type: "regulatory_network", granularity: "sample_specific", regulator_types: ["tf"],
      stated: [{ dimension: "granularity", value: "sample_specific", quote: "one regulatory network per sample" },
        { dimension: "operation", value: "infer", quote: "want one regulatory network" },
        { dimension: "input_artifact", value: "expression_matrix", quote: "expression matrix" }],
      inferred: [{ dimension: "regulator_type", value: "tf" }], unresolved: [],
    }] }),
    event(4, "classify", "node.finished", { duration_ms: 10 }),
    event(5, "cli", "run.finished", { status: "completed" }),
  ] })} {...callbacks} />);

  expect(screen.getAllByText("Understood: a regulatory network, one per sample, regulators: TFs")).toHaveLength(2);
  // Written out between the groups, with the words each value rests on (and again in the step list).
  expect(screen.getAllByText(/“one regulatory network per sample” → one per sample/)).toHaveLength(2);
  expect(screen.getAllByText(/Not stated, inferred: regulators: TFs/)).toHaveLength(2);
  expect(screen.getAllByText(/“want one regulatory network” → you want to build it/)).toHaveLength(2);
  expect(screen.getAllByText(/“expression matrix” → input: an expression matrix/)).toHaveLength(2);
});

it("gives each check its finding and basis, and leaves out a not-available with no basis", () => {
  render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "classify", "node.started"),
    event(3, "classify", "routing.capability_checked", { check: { requirements: [
      { kind: "result", quote: "one network per sample", status: "available", delivered_by: ["lioness_panda.per_sample_networks"] },
      { kind: "result", quote: "predict drug response", status: "not_available", not_by: ["outcome_prediction"] },
      { kind: "result", quote: "something unsettled", status: "not_available" },
      { kind: "context", quote: "my lab data", status: "not_checked" },
    ] } }),
    event(4, "classify", "core.fact_check", { candidates: ["LIONESS-PANDA"], accepted: [],
      rejected: [{ rule: "R1 the check did not read these words as the user being unsure" }, { rule: "R1 the check did not read these words as the user being unsure" }] }),
    event(5, "classify", "core.jev_guard", { action: "agrees_or_unsure", jev: { kind: "DO", confidence: 0.84 } }),
    event(6, "classify", "core.decision", { kind: "ASK", basis: "jev_link", workflows: ["PANDA"],
      facts: [{ question: "Did you mean PANDA's result?", contract_quote: "Infer an aggregate TF-to-gene regulatory network with PANDA." }] }),
    event(7, "classify", "node.finished", { duration_ms: 10 }),
    event(8, "cli", "run.paused", { status: "pending" }),
  ] })} {...callbacks} />);

  expect(screen.getByText(/“one network per sample” → LIONESS-PANDA \(per sample networks\)/)).toBeTruthy();
  expect(screen.getByText(/“predict drug response” → not available: no workflow does outcome prediction/)).toBeTruthy();
  expect(screen.queryByText(/something unsettled/)).toBeNull();
  expect(screen.queryByText(/my lab data/)).toBeNull();
  expect(screen.getByText(/Methods weighed: LIONESS-PANDA/)).toBeTruthy();
  expect(screen.getByText(/2 possible questions not asked: the check did not read these words as the user being unsure/)).toBeTruthy();
  expect(screen.getByText("Independent check: decision kept; it read the request as DO (84%)")).toBeTruthy();
  expect(screen.getAllByText(/Will ask: “Did you mean PANDA's result\?”/)).toHaveLength(2); // under the decision + step list
  expect(screen.getAllByText(/Rule: “Infer an aggregate TF-to-gene regulatory network with PANDA.”/)).toHaveLength(2);
});

it("lists a tool's problems, outputs and log under it", () => {
  render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "execute_tool", "node.started"),
    event(3, "execute_tool", "tool.started", { action: "run_panda" }),
    event(4, "execute_tool", "tool.completed", { action: "run_panda", status: "success", summary: "Network written",
      errors: [], artifacts: ["outputs/panda.tsv"], log_file: ".netzoo/logs/run_panda-1.log" }),
    event(5, "execute_tool", "node.finished", { duration_ms: 1200 }),
    event(6, "cli", "run.finished", { status: "completed" }),
  ] })} {...callbacks} />);

  expect(screen.getAllByText(/Output: outputs\/panda.tsv/)).toHaveLength(1); // the step list; its action is folded
  expect(screen.getByText(/Log: .netzoo\/logs\/run_panda-1.log/)).toBeTruthy();
  openGroup(groups(document.body)[0]);
  fireEvent.click(document.querySelector(".turn-act__head")!);
  expect(document.querySelector(".turn-act__detail")?.textContent)
    .toBe("✓ Network writtenOutput: outputs/panda.tsvLog: .netzoo/logs/run_panda-1.log");
});

it("finds the images a run's successful tools wrote, and shows them under the run", async () => {
  const trace = [
    event(1, "cli", "run.started"),
    event(2, "execute", "tool.completed", { status: "success", artifacts: ["/work/outputs/run/pca.png", "outputs/run/table.tsv", "outputs/run/pca.png"] }),
    event(3, "execute", "tool.completed", { status: "dry_run", artifacts: ["outputs/run/planned.png"] }),
    event(4, "execute", "tool.completed", { status: "success", superseded: true, artifacts: ["outputs/run/old.png"] }),
    event(5, "execute", "tool.completed", { status: "success", artifacts: ["../secret.png", "outputs/run/umap.JPG"] }),
    event(6, "cli", "run.finished", { status: "completed" }),
  ];
  expect(runImages(trace, "run-1")).toEqual(["outputs/run/pca.png", "outputs/run/umap.JPG"]);
  expect(runImages(trace, "run-2")).toEqual([]);

  const fetchMock = vi.fn(async () => new Response(new Blob([new Uint8Array([137, 80, 78, 71])], { type: "image/png" })));
  vi.stubGlobal("fetch", fetchMock);
  const onOpenOutputs = vi.fn();
  try {
    render(<Conversation {...callbacks} session={session({ trace })} onOpenOutputs={onOpenOutputs}
      config={{ token: "t", port: 1, baseUrl: "http://daemon", socketUrl: "ws://daemon" }} />);
    expect(await screen.findByRole("img", { name: "pca.png" })).toBeTruthy();
    expect(String((fetchMock.mock.calls[0] as unknown[])[0])).toBe("http://daemon/v1/files/image?path=outputs%2Frun%2Fpca.png");
    fireEvent.click(screen.getByRole("button", { name: /umap\.JPG/ }));
    expect(onOpenOutputs).toHaveBeenCalledWith(["outputs/run/umap.JPG"]);
  } finally {
    vi.unstubAllGlobals();
  }
});

it("opens a running command to its newest output line, then folds it to the command and the end of its output", () => {
  const base = [
    event(1, "cli", "run.started"),
    event(2, "execute_tool", "node.started"),
    event(3, "execute_tool", "tool.started", { action: "run_panda" }),
    event(4, "execute_tool", "file.read", { label: "expression", path: "data/expr.tsv", rows: 1000, columns: 50 }),
    event(5, "execute_tool", "tool.command", { command: "python -m panda --e data/expr.tsv", cwd: "work", dry_run: false }),
    event(6, "execute_tool", "tool.output", { line: "iteration 3 hamming 0.02", stream: "stdout" }),
  ];
  const view = render(<Conversation session={session({ busy: true, trace: base })} {...callbacks} />);
  const tool = () => view.container.querySelector(".turn-act")!;
  // While it runs: the group and the command are open, the newest line it printed under the command.
  expect(groups(view.container)[0].querySelector(".turn-group__title")?.textContent).toBe("Ran 1 command");
  expect(tool().className).toContain("is-running");
  expect(tool().querySelector(".turn-act__detail")?.textContent)
    .toBe("Read data/expr.tsv (1,000 rows × 50 columns)in work$ python -m panda --e data/expr.tsviteration 3 hamming 0.02");
  expect(view.container.querySelector(".turn-live__now-text")?.textContent).toBe("Running PANDA…");

  view.rerender(<Conversation session={session({ busy: false, view: makeView(), trace: [...base,
    event(7, "execute_tool", "tool.exited", { exit_code: 0, duration_ms: 2500, output: "iteration 3 hamming 0.02\nconverged", errors: "", timed_out: false }),
    event(8, "execute_tool", "tool.completed", { action: "run_panda", status: "success", summary: "Network built", artifacts: ["outputs/panda.tsv"] }),
    event(9, "execute_tool", "node.finished", { duration_ms: 3000 }),
    event(10, "cli", "run.finished", { status: "completed" }),
  ] })} {...callbacks} />);
  expect(flow(view.container)).toEqual(["Ran PANDA3.0 s", "Ran 1 command›"]);
  expect(tool()).toBeNull();
  openGroup(groups(view.container)[0]);
  expect(tool().className).toContain("is-done");
  expect(tool().querySelector(".turn-act__meta")?.textContent).toBe("2.5 s");
  fireEvent.click(tool().querySelector(".turn-act__head")!);
  expect(tool().querySelector(".turn-cmd__line")?.textContent).toBe("$ python -m panda --e data/expr.tsv");
  expect(tool().querySelector(".turn-cmd__output")?.textContent).toBe("iteration 3 hamming 0.02\nconverged");
  expect(tool().querySelector(".turn-act__lines")?.textContent).toBe("✓ Network builtOutput: outputs/panda.tsv");
  expect(view.container.querySelector(".turn-live__summary")?.textContent).toContain("Outputs: outputs/panda.tsv");
  expect(view.container.querySelector(".turn-live__now")).toBeNull();
});

it("shows a command that failed by its exit code, and one prepared but not run as such", () => {
  const view = render(<Conversation session={session({ busy: false, view: makeView(), trace: [
    event(1, "cli", "run.started"),
    event(2, "execute_tool", "node.started"),
    event(3, "execute_tool", "tool.started", { action: "run_panda" }),
    event(4, "execute_tool", "tool.command", { command: "python a.py", cwd: "", dry_run: false }),
    event(5, "execute_tool", "tool.exited", { exit_code: 2, duration_ms: 100, output: "", errors: "No such file", timed_out: false }),
    event(6, "execute_tool", "tool.command", { command: "python b.py", cwd: "", dry_run: true }),
    event(7, "execute_tool", "tool.completed", { action: "run_panda", status: "failed", summary: "Command failed" }),
    event(8, "execute_tool", "node.finished", { duration_ms: 300 }),
    event(9, "cli", "run.finished", { status: "failed" }),
  ] })} {...callbacks} />);
  const [group] = groups(view.container);
  expect(group.querySelector(".turn-group__title")?.textContent).toBe("Ran 2 commands · 1 failed");
  openGroup(group);
  fireEvent.click(group.querySelector(".turn-act__head")!);
  const commands = [...group.querySelectorAll(".turn-cmd")].map((command) => command.textContent);
  expect(commands).toEqual(["$ python a.pyNo such fileExit code 2", "Prepared, not run$ python b.py"]);
});

it("folds many files read in a row into one entry", () => {
  const reads = Array.from({ length: 120 }, (_, index) => event(3 + index, "classify", "file.read",
    { label: "expression", path: `data/set-${index % 22}/file-${index % 66}.tsv`, rows: 5, columns: 2 }));
  const view = render(<Conversation session={session({ busy: true, trace: [
    event(1, "cli", "run.started"), event(2, "classify", "node.started"), ...reads] })} {...callbacks} />);
  const [group] = groups(view.container);
  expect(group.querySelector(".turn-group__title")?.textContent).toBe("Read 66 files");
  const actions = group.querySelectorAll(".turn-act");
  expect(actions).toHaveLength(1);
  expect(actions[0].querySelector(".turn-act__title")?.textContent).toBe("Read 66 files in 22 folders");
  fireEvent.click(actions[0].querySelector(".turn-act__head")!);
  const files = [...actions[0].querySelectorAll(".turn-act__files li")].map((item) => item.textContent);
  expect(files).toHaveLength(41);
  expect(files[0]).toBe("Read data/set-0/file-0.tsv (5 rows × 2 columns)");
  expect(files[40]).toBe("…and 26 more");
});

it("shows files looked at before a model call as their own entry, and times the call", () => {
  const view = render(<Conversation session={session({ busy: true, trace: [
    event(1, "cli", "run.started"),
    event(2, "plan", "node.started"),
    event(3, "plan", "file.read", { label: "preview", path: "data/toy/expr.txt", preview: true }),
    event(4, "plan", "file.read", { label: "preview", path: "data/toy/motif.txt", preview: true }),
    event(5, "llm", "llm.started", { role: "input_content_mapper", label: "matching file contents to inputs" }),
    event(6, "plan", "llm.completed", { role: "input_content_mapper", duration_ms: 3420, total_tokens: 8173 }),
    event(7, "plan", "file.read", { label: "expression", path: "data/toy/expr.txt", rows: 10, columns: 3 }),
  ] })} {...callbacks} />);
  const [group] = groups(view.container);
  expect(group.querySelector(".turn-group__title")?.textContent).toBe("Looked at 2 files, made 1 model call, read 1 file");
  const actions = [...group.querySelectorAll(".turn-act")].map((action) =>
    [action.querySelector(".turn-act__title")?.textContent, action.querySelector(".turn-act__meta")?.textContent]);
  expect(actions).toEqual([
    ["Looked at 2 files", ""],
    ["Matching file contents to inputs", "3.4 s"],
    ["Read data/toy/expr.txt", ""],
  ]);
});
