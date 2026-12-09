/**
 * ⌘K / Ctrl+K: type to run an action or jump to a saved session.
 *
 * Actions come from the window (so the palette can never do something the
 * toolbar could not); sessions come from the same history search the sidebar
 * uses. Nothing here sends a message to the agent.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import { DaemonConfig } from "../../transport/daemon";
import { SessionSummary, listSessions } from "../../transport/files";

export type PaletteCommand = {
  id: string;
  label: string;
  group: string;
  /** Shortcut shown on the right, already written for this platform. */
  hint?: string;
  /** Extra words that should find this command. */
  keywords?: string;
  run: () => void;
};

/** Every word typed must appear in the label or keywords, in any order. */
export function matches(query: string, text: string): boolean {
  const haystack = text.toLowerCase();
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((word) => haystack.includes(word));
}

const sessionLabel = (session: SessionSummary) => session.name || session.auto_title || session.title || session.session_id;

/** "5 min ago", "3 h ago", "2 d ago": enough to tell same-named sessions apart. */
export function ago(updatedAt: number, now = Date.now()): string {
  const minutes = Math.max(0, Math.round((now - updatedAt * 1000) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`;
  return `${Math.round(minutes / (60 * 24))} d ago`;
}

export function CommandPalette({ config, commands, currentId, onOpenSession, onClose }: {
  config: DaemonConfig | null;
  commands: PaletteCommand[];
  currentId?: string;
  onOpenSession: (sessionId: string) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);

  useEffect(() => { input.current?.focus(); }, []);

  useEffect(() => {
    if (!config) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      listSessions(config, { query: query.trim() }, controller.signal)
        .then((page) => setSessions(page.sessions.slice(0, 8)))
        .catch(() => undefined);
    }, 120);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [config, query]);

  const items = useMemo<PaletteCommand[]>(() => {
    const actions = commands.filter((command) => matches(query, `${command.label} ${command.keywords ?? ""} ${command.group}`));
    const found = sessions.map((session) => ({
      id: `session-${session.session_id}`,
      label: sessionLabel(session),
      group: "Sessions",
      hint: session.session_id === currentId ? "Current" : ago(session.updated_at),
      run: () => onOpenSession(session.session_id),
    }));
    return [...actions, ...found];
  }, [commands, sessions, query, currentId, onOpenSession]);

  useEffect(() => { setActive(0); }, [query]);
  useEffect(() => {
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  const choose = (item: PaletteCommand | undefined) => {
    if (!item) return;
    onClose();
    item.run();
  };

  let lastGroup = "";
  return (
    <div className="palette__backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <input
          ref={input}
          className="palette__input"
          type="text"
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-list"
          aria-activedescendant={items[active] ? `palette-${items[active].id}` : undefined}
          aria-label="Type a command or session name"
          placeholder="Type a command or search sessions…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") { event.preventDefault(); onClose(); }
            else if (event.key === "ArrowDown") { event.preventDefault(); setActive((value) => Math.min(value + 1, items.length - 1)); }
            else if (event.key === "ArrowUp") { event.preventDefault(); setActive((value) => Math.max(value - 1, 0)); }
            else if (event.key === "Enter" && !event.nativeEvent.isComposing) { event.preventDefault(); choose(items[active]); }
          }}
        />
        <ul id="palette-list" ref={list} className="palette__list" role="listbox" aria-label="Commands">
          {items.length === 0 ? <li className="palette__empty">No matching command or session</li> : null}
          {items.map((item, index) => {
            const header = item.group !== lastGroup ? item.group : null;
            lastGroup = item.group;
            return [
              header ? <li key={`group-${header}`} className="palette__group" role="presentation">{header}</li> : null,
              <li
                key={item.id}
                id={`palette-${item.id}`}
                data-index={index}
                role="option"
                aria-selected={index === active}
                className={`palette__item${index === active ? " is-active" : ""}`}
                onMouseMove={() => setActive(index)}
                onMouseDown={(event) => { event.preventDefault(); choose(item); }}
              >
                <span className="palette__label">{item.label}</span>
                {item.hint ? <kbd className="palette__hint">{item.hint}</kbd> : null}
              </li>,
            ];
          })}
        </ul>
      </div>
    </div>
  );
}
