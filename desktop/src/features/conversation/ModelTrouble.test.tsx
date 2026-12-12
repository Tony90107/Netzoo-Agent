import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TraceEvent } from "../../transport/protocol";
import { emptySession, SessionSocket, type Entry } from "../../transport/session";
import { findTrouble, ModelTrouble, troubleReason } from "./ModelTrouble";

afterEach(cleanup);

const FREE = "nvidia/nemotron-3.5-super-vl:free";

function event(event_type: string, payload: Record<string, unknown>, at: string, run_id = "r1"): TraceEvent {
  return { event_type, payload, occurred_at: at, run_id } as unknown as TraceEvent;
}

const sent: Entry = { kind: "user", id: 1, text: "Build PANDA networks", action: "message", at: "2026-12-12T10:00:00Z" };
const unread = [
  event("lean.failed", { model: FREE, attempt: 1, error: "RateLimitError: Error code: 429 - free-models-per-day" }, "2026-12-12T10:00:02Z"),
  event("lean.failed", { model: FREE, attempt: 2, error: "RateLimitError: Error code: 429 - free-models-per-day" }, "2026-12-12T10:00:06Z"),
  event("core.decision", { kind: "UNCHECKED", evidence: { lean: { unread: true } } }, "2026-12-12T10:00:06Z"),
];

describe("model trouble", () => {
  it("names the cause in plain words", () => {
    expect(troubleReason("RateLimitError: 429 free-models-per-day", FREE)).toMatch(/free quota is used up/);
    expect(troubleReason("RateLimitError: Error code: 429 upstream", FREE)).toMatch(/free model is busy/);
    expect(troubleReason("NotFoundError: Error code: 404", FREE)).toMatch(/no longer serves/);
    expect(troubleReason("APITimeoutError: Request timed out.", FREE)).toMatch(/in time/);
    expect(troubleReason("ValidationError: 1 validation error", FREE)).toMatch(/not in the form/);
  });

  it("finds the failed turn, and lets it go once the message was sent again", () => {
    const trouble = findTrouble(unread, [sent], "");
    expect(trouble).toMatchObject({ model: FREE, text: "Build PANDA networks", runId: "r1" });
    const again: Entry = { ...sent, id: 2, at: "2026-12-12T10:01:00Z" };
    expect(findTrouble(unread, [sent, again], "")).toBeNull();
  });

  it("stays quiet after a turn that was read", () => {
    const read = [event("core.decision", { kind: "DO", evidence: {} }, "2026-12-12T10:00:06Z")];
    expect(findTrouble(read, [sent], FREE)).toBeNull();
  });

  it("offers the paid model only for a free one, and never switches by itself", () => {
    const onRetry = vi.fn();
    const trouble = findTrouble(unread, [sent], "")!;
    render(<ModelTrouble trouble={trouble} paidModel="particle-ai/particle-1" onRetry={onRetry} />);
    expect(onRetry).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Retry with Particle 1 \(paid\)/ }));
    expect(onRetry).toHaveBeenCalledWith("Build PANDA networks", "particle-ai/particle-1");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("offers only another try on a paid model", () => {
    const trouble = { runId: "r2", model: "particle-ai/particle-1", reason: "x", text: "t" };
    render(<ModelTrouble trouble={trouble} paidModel="particle-ai/particle-1" onRetry={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /paid/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("retrying on another model", () => {
  const config = { token: "t", port: 1, baseUrl: "http://x", socketUrl: "ws://x" };
  function harness() {
    let state = emptySession("s");
    const socket = new SessionSocket(config, "s", (apply) => { state = apply(state); });
    const sentFrames: { type: string; payload: Record<string, unknown> }[] = [];
    (socket as unknown as { socket: unknown }).socket = { send: (raw: string) => sentFrames.push(JSON.parse(raw)) };
    let seq = 0;
    const receive = (type: string, payload: Record<string, unknown>) =>
      (socket as unknown as { receive: (raw: string) => void }).receive(JSON.stringify({ v: 1, type, session_id: "s", seq: ++seq, payload }));
    return { socket, sentFrames, receive, state: () => state };
  }

  it("sends the message only after the switch landed", () => {
    const { socket, sentFrames, receive } = harness();
    socket.retryOn("particle-ai/particle-1", "Build PANDA networks");
    expect(sentFrames.map((frame) => frame.type)).toEqual(["set_model"]);
    receive("model_changed", { models: { response: "particle-ai/particle-1" } });
    expect(sentFrames.map((frame) => frame.type)).toEqual(["set_model", "answer"]);
    expect(sentFrames[1].payload.text).toBe("Build PANDA networks");
  });

  it("drops the message when the switch is refused", () => {
    const { socket, sentFrames, receive } = harness();
    socket.retryOn("openai/gpt-4o", "Build PANDA networks");
    receive("error", { error_type: "ModelNotAllowed", message: "not allowed" });
    receive("model_changed", { models: { response: "x" } });
    expect(sentFrames.map((frame) => frame.type)).toEqual(["set_model"]);
  });
});
