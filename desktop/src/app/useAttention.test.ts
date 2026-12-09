import { expect, it } from "vitest";

import { emptySession } from "../transport/session";
import { attentionFor } from "./useAttention";

it("says what the finished turn is waiting for", () => {
  const base = { ...emptySession("s"), entries: [{ kind: "agent" as const, id: 1, text: "## Plan\nRun **PANDA** on lung." }] };
  expect(attentionFor({ ...base, view: { prompt_kind: "execution_confirmation" } as never }))
    .toEqual({ title: "NetZoo: a plan is ready to approve", body: "Plan Run PANDA on lung." });
  expect(attentionFor({ ...base, view: { prompt_kind: "clarification" } as never })?.title).toBe("NetZoo needs your answer");
  expect(attentionFor({ ...base, view: { prompt_kind: "main" } as never })?.title).toBe("NetZoo finished");
  expect(attentionFor({ ...base, entries: [...base.entries, { kind: "error", id: 2, errorType: "Timeout", text: "" }] }))
    .toEqual({ title: "NetZoo: the turn failed", body: "Timeout" });
});
