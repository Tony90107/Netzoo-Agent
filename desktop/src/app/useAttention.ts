/**
 * Tell the person when a turn ends while the window is in the background:
 * the agent is waiting for an answer, a plan is ready to approve, or the run
 * finished or failed. A system notification plus the Dock badge (macOS) or a
 * taskbar flash (Windows); all cleared when the window is focused again.
 *
 * Only in the desktop shell, and only when the window does not have focus:
 * someone watching the run needs no banner.
 */
import { invoke } from "@tauri-apps/api/core";
import { useEffect, useRef } from "react";

import type { SessionState } from "../transport/session";

const STORAGE_KEY = "netzoo.notify";

export function notificationsEnabled(): boolean {
  try { return localStorage.getItem(STORAGE_KEY) !== "off"; } catch { return true; }
}
export function setNotificationsEnabled(on: boolean): void {
  try { localStorage.setItem(STORAGE_KEY, on ? "on" : "off"); } catch { /* Keep the default. */ }
}

const plain = (text: string) => text
  .replace(/```[\s\S]*?```/g, " ")
  .replace(/[#>*_`|[\]]+/g, " ")
  .replace(/\s+/g, " ")
  .trim();

/** What to say once a turn has ended, or null when there is nothing worth a banner. */
export function attentionFor(session: SessionState): { title: string; body: string } | null {
  const last = [...session.entries].reverse().find((entry) => entry.kind === "agent" || entry.kind === "error");
  const said = last ? plain(last.text).slice(0, 160) : "";
  if (last?.kind === "error") return { title: "NetZoo: the turn failed", body: said || last.errorType };
  switch (session.view?.prompt_kind) {
    case "execution_confirmation": return { title: "NetZoo: a plan is ready to approve", body: said || "Review the plan, then approve or decline it." };
    case "clarification":
    case "input_confirmation": return { title: "NetZoo needs your answer", body: said || "The agent is waiting for you." };
    default: break;
  }
  if (session.stopped) return { title: "NetZoo: the session ended", body: said };
  return { title: "NetZoo finished", body: said || "The turn is done." };
}

const inShell = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export function useAttention(session: SessionState | null): void {
  const wasBusy = useRef(false);
  const pending = useRef(false);

  // Clear the badge / flash whenever the person comes back.
  useEffect(() => {
    if (!inShell()) return;
    const clear = () => { void invoke("clear_attention").catch(() => undefined); };
    window.addEventListener("focus", clear);
    return () => window.removeEventListener("focus", clear);
  }, []);

  useEffect(() => {
    if (!session) return;
    if (session.busy) { wasBusy.current = true; pending.current = false; return; }
    if (wasBusy.current) { wasBusy.current = false; pending.current = true; }
    // The turn's view (the next question or plan) arrives just after it
    // finishes; wait for it, so the banner says what is actually being asked.
    if (!pending.current) return;
    const fire = () => {
      if (!pending.current) return;
      pending.current = false;
      if (!inShell() || !notificationsEnabled() || document.hasFocus()) return;
      const note = attentionFor(session);
      if (note) void invoke("notify_attention", note).catch(() => undefined);
    };
    if (session.view || session.stopped) { fire(); return; }
    const timer = setTimeout(fire, 2_000);
    return () => clearTimeout(timer);
  }, [session]);
}
