/**
 * What to do when the model could not answer a turn.
 *
 * The lean decider tries its model twice; when both calls fail the turn ends with "the model could not read your
 * request" and nothing is chosen or run (graph/lean_call._unread). On a free OpenRouter model that is usually the
 * shared daily quota, a busy free endpoint or a retired one. This card says which, from the recorded `lean.failed`
 * errors, and offers the two ways on: send the same message again, or switch this conversation to a paid model and
 * send it there. Nothing switches or spends on its own (2026-12-12, user: free by default, paid only by hand).
 */
import { useState } from "react";

import type { TraceEvent } from "../../transport/protocol";
import type { Entry } from "../../transport/session";
import { entryTimestamp } from "../../transport/session";
import { pickerLabel } from "../sessions/ModelSwitch";

export type Trouble = {
  /** The run whose decision could not be read; a card is dismissed per run. */
  runId: string;
  model: string;
  reason: string;
  /** The message to send again. */
  text: string;
};

/** Plain words for a failed model call, from the error text the daemon recorded. */
export function troubleReason(error: string, model: string): string {
  const free = model.endsWith(":free");
  if (/free-models-per-day/i.test(error)) {
    return "today's free quota is used up (1000 requests a day, shared by every free model; it resets at 00:00 UTC, 08:00 in Taiwan)";
  }
  if (/\b429\b|RateLimit/i.test(error)) {
    return free ? "the free model is busy (its provider is limiting requests right now)" : "the provider is limiting requests right now";
  }
  if (/\b404\b|NotFound|No endpoints found/i.test(error)) return "OpenRouter no longer serves this model";
  if (/\b402\b|insufficient credits|PaymentRequired/i.test(error)) return "the OpenRouter account is out of credits";
  if (/Timeout/i.test(error)) return "it did not answer in time";
  if (/Validation|JSON|KeyError|tool call/i.test(error)) return "its answer was not in the form NetZoo reads";
  return "the call failed";
}

/** The last turn's trouble, if its decision could not be read and nothing was sent since. */
export function findTrouble(trace: TraceEvent[], entries: Entry[], model: string): Trouble | null {
  const decision = [...trace].reverse().find((event) => event.event_type === "core.decision");
  if (!decision) return null;
  const evidence = (decision.payload.evidence ?? {}) as { lean?: { unread?: boolean } };
  if (decision.payload.kind !== "UNCHECKED" || !evidence.lean?.unread) return null;
  const failures = trace.filter((event) => event.run_id === decision.run_id && event.event_type === "lean.failed");
  const last = failures.at(-1);
  const failedModel = String(last?.payload.model ?? model ?? "");
  const decidedAt = Date.parse(decision.occurred_at) || 0;
  const users = entries.filter((entry) => entry.kind === "user" && (entry.action ?? "message") === "message");
  const sent = users.at(-1);
  if (!sent || sent.kind !== "user") return null;
  // A message sent after the failed decision is already the retry.
  if ((Date.parse(entryTimestamp(sent) ?? "") || 0) > decidedAt) return null;
  return {
    runId: decision.run_id,
    model: failedModel,
    reason: troubleReason(String(last?.payload.error ?? ""), failedModel),
    text: sent.text,
  };
}

export function ModelTrouble({
  trouble,
  paidModel,
  onRetry,
}: {
  trouble: Trouble;
  /** The paid model to offer, or "" when none is set up. */
  paidModel: string;
  /** Send the message again, on `model` when it differs from the conversation's. */
  onRetry: (text: string, model?: string) => void;
}) {
  const [dismissed, setDismissed] = useState<string | null>(null);
  if (dismissed === trouble.runId) return null;
  const free = trouble.model.endsWith(":free");
  const name = trouble.model ? pickerLabel(trouble.model) : "The model";
  return (
    <div className="trouble" role="status">
      <div className="trouble__text">
        <strong>{name} could not answer:</strong> {trouble.reason}. Nothing was chosen or run.
        {free && paidModel ? <> You can send the same message again, or switch this conversation to a paid model.</> : null}
      </div>
      <div className="trouble__actions">
        {free && paidModel ? (
          <button className="btn btn--primary btn--small" type="button"
            title={`Switch this conversation to ${paidModel}, which bills your OpenRouter account, and send the message again`}
            onClick={() => { setDismissed(trouble.runId); onRetry(trouble.text, paidModel); }}>
            Retry with {pickerLabel(paidModel)} (paid)
          </button>
        ) : null}
        <button className="btn btn--small" type="button"
          onClick={() => { setDismissed(trouble.runId); onRetry(trouble.text); }}>
          {free ? "Try the free model again" : "Try again"}
        </button>
        <button className="btn btn--quiet btn--small" type="button" onClick={() => setDismissed(trouble.runId)}>
          Dismiss
        </button>
      </div>
    </div>
  );
}
