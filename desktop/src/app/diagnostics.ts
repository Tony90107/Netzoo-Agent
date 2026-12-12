/**
 * What the window says about itself in a diagnostics file: versions, display
 * settings, the connection, and the session's shape and errors. Never the
 * conversation's own text: the messages and replies stay out.
 */
import { SessionState } from "../transport/session";
import { zoomLevel } from "./zoom";

export function windowReport(session: SessionState | null, extra: Record<string, string> = {}): string {
  const lines: string[] = [];
  const add = (key: string, value: unknown) => lines.push(`${key}: ${value === undefined || value === null || value === "" ? "-" : String(value)}`);
  add("user agent", navigator.userAgent);
  add("language", navigator.language);
  add("time zone", Intl.DateTimeFormat().resolvedOptions().timeZone);
  add("screen", `${window.screen?.width}x${window.screen?.height} @${window.devicePixelRatio}x`);
  add("window", `${window.innerWidth}x${window.innerHeight}`);
  add("zoom", zoomLevel());
  for (const [key, value] of Object.entries(extra)) add(key, value);
  if (!session) {
    add("session", "none");
    return lines.join("\n");
  }
  add("session", session.sessionId);
  add("connection", session.connection);
  add("closed reason", session.closedReason);
  add("busy", session.busy);
  add("stopped", session.stopped);
  add("missed events", session.missedEvents);
  add("prompt", session.view?.prompt_kind);
  add("mode", (session.view as { mode?: string } | null)?.mode);
  add("models", session.models ? Object.entries(session.models).map(([role, name]) => `${role}=${name}`).join(", ") : "");
  const counts = session.entries.reduce<Record<string, number>>((all, entry) => ({ ...all, [entry.kind]: (all[entry.kind] ?? 0) + 1 }), {});
  add("messages", Object.entries(counts).map(([kind, count]) => `${kind} ${count}`).join(", "));
  const errors = session.entries.filter((entry) => entry.kind === "error");
  if (errors.length) {
    lines.push("", "errors (last 20):");
    for (const entry of errors.slice(-20)) {
      if (entry.kind !== "error") continue;
      lines.push(`- ${entry.at ?? ""} ${entry.errorType}: ${entry.text.replace(/\s+/g, " ").slice(0, 300)}`);
    }
  }
  if (session.trace.length) {
    lines.push("", `trace events (last 60 of ${session.trace.length}; types and status only):`);
    for (const event of session.trace.slice(-60)) {
      const status = typeof event.payload?.status === "string" ? ` ${event.payload.status}` : "";
      lines.push(`- ${event.occurred_at} ${event.run_id ?? ""} ${event.event_type}${status}`);
    }
  }
  return lines.join("\n");
}
