/**
 * A session as a report: Markdown to save, or the same text rendered for the
 * print dialog (PDF). Only what the session recorded goes in; nothing is
 * summarised or rewritten.
 */
import type { Transcript } from "./files";
import type { Entry } from "./session";

export type SessionDocument = {
  sessionId: string;
  name?: string;
  title?: string;
  notes?: string;
  tags?: string[];
  models?: Record<string, string>;
  outputs?: string[];
  turns: { who: "You" | "NetZoo" | "Note" | "Error"; text: string; label?: string }[];
  truncated?: boolean;
};

export function documentFromEntries(sessionId: string, entries: Entry[], meta: Omit<SessionDocument, "sessionId" | "turns">): SessionDocument {
  const turns = entries.flatMap((entry): SessionDocument["turns"] => {
    if (entry.kind === "user") return entry.action === "message" || entry.action === undefined ? [{ who: "You", text: entry.text }] : [{ who: "Note", text: entry.text }];
    if (entry.kind === "agent") return [{ who: "NetZoo", text: entry.text }];
    if (entry.kind === "notice") return [{ who: "Note", text: entry.text }];
    return [{ who: "Error", text: entry.text, label: entry.errorType }];
  });
  return { sessionId, turns, ...meta };
}

export function documentFromTranscript(transcript: Transcript): SessionDocument {
  return {
    sessionId: transcript.session_id,
    name: transcript.name,
    title: transcript.title,
    notes: transcript.notes,
    tags: transcript.tags,
    models: transcript.models,
    outputs: transcript.outputs,
    truncated: transcript.truncated,
    turns: transcript.messages.map((message) => ({ who: message.role === "user" ? "You" : "NetZoo", text: message.content })),
  };
}

const quote = (text: string) => text.split("\n").map((line) => (line ? `> ${line}` : ">")).join("\n");

export function sessionMarkdown(doc: SessionDocument, exportedAt = new Date()): string {
  const heading = doc.name?.trim() || doc.title?.trim() || `Session ${doc.sessionId}`;
  const models = Object.entries(doc.models ?? {}).map(([role, model]) => `${role}: ${model}`).join(", ");
  const facts = [
    `- Session: \`${doc.sessionId}\``,
    doc.name && doc.title ? `- First request: ${doc.title}` : "",
    models ? `- Model: ${models}` : "",
    doc.tags?.length ? `- Tags: ${doc.tags.join(", ")}` : "",
    `- Exported: ${exportedAt.toISOString().replace("T", " ").slice(0, 16)} UTC`,
  ].filter(Boolean);
  const parts = [`# ${heading}`, facts.join("\n")];
  if (doc.notes?.trim()) parts.push(`## Notes\n\n${doc.notes.trim()}`);
  if (doc.truncated) parts.push("_Long runs are compacted when they are saved, so this is what the agent kept rather than every turn._");
  parts.push("## Conversation");
  for (const turn of doc.turns) {
    if (turn.who === "You") parts.push(`### You\n\n${quote(turn.text)}`);
    else if (turn.who === "NetZoo") parts.push(`### NetZoo\n\n${turn.text}`);
    else if (turn.who === "Error") parts.push(`**Error${turn.label ? ` (${turn.label})` : ""}:** ${turn.text}`);
    else parts.push(`_${turn.text}_`);
  }
  if (doc.outputs?.length) parts.push(`## Outputs\n\n${doc.outputs.map((path) => `- \`${path}\``).join("\n")}`);
  return `${parts.join("\n\n")}\n`;
}

/** A file-name stem: the session's name, else its id. */
export function exportStem(doc: SessionDocument): string {
  return `netzoo-${(doc.name?.trim() || doc.sessionId).replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50) || doc.sessionId}`;
}
