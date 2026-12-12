/**
 * Find in the conversation (⌘F / Ctrl+F): every match is marked, the current
 * one is scrolled to, Enter / Shift+Enter step through them, Esc closes.
 *
 * Marks use the CSS Custom Highlight API, which paints ranges without
 * touching the DOM React owns. Where it is missing the bar still counts and
 * scrolls to each match.
 */
import { RefObject, useEffect, useRef, useState } from "react";

const ALL = "netzoo-find";
const CURRENT = "netzoo-find-current";
export const FIND_FOCUS = "netzoo-find-focus";

type HighlightRegistry = { set: (name: string, value: unknown) => void; delete: (name: string) => void };
const registry = (): HighlightRegistry | null =>
  (globalThis as { CSS?: { highlights?: HighlightRegistry } }).CSS?.highlights ?? null;
const HighlightClass = (): (new (...ranges: Range[]) => unknown) | null =>
  (globalThis as { Highlight?: new (...ranges: Range[]) => unknown }).Highlight ?? null;

/** Text the person can see: not the message buttons, not inside a closed disclosure. */
function visibleText(node: Node): boolean {
  const parent = node.parentElement;
  if (!parent) return false;
  if (parent.closest(".msg__actions, [aria-hidden='true'], script, style")) return false;
  const closed = parent.closest("details:not([open])");
  if (closed && !parent.closest("summary")) return false;
  return true;
}

/** Ranges of every case-insensitive occurrence of `query` within one text node at a time. */
export function findRanges(root: HTMLElement | null, query: string): Range[] {
  const needle = query.trim().toLocaleLowerCase();
  if (!root || !needle) return [];
  const ranges: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const haystack = (node.nodeValue ?? "").toLocaleLowerCase();
    if (!haystack.includes(needle) || !visibleText(node)) continue;
    for (let at = haystack.indexOf(needle); at !== -1; at = haystack.indexOf(needle, at + needle.length)) {
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at + needle.length);
      ranges.push(range);
      if (ranges.length >= 2000) return ranges;
    }
  }
  return ranges;
}

function clearMarks() {
  registry()?.delete(ALL);
  registry()?.delete(CURRENT);
}

export function FindBar({ root, onClose }: { root: RefObject<HTMLElement>; onClose: () => void }) {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<Range[]>([]);
  const [current, setCurrent] = useState(0);
  const [version, setVersion] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  /** Scroll only when the person moved, not when new messages re-ran the search. */
  const jump = useRef(false);

  useEffect(() => {
    const focus = () => { input.current?.focus(); input.current?.select(); };
    focus();
    window.addEventListener(FIND_FOCUS, focus);
    return () => { window.removeEventListener(FIND_FOCUS, focus); clearMarks(); };
  }, []);

  // New messages and expanded details change what there is to find.
  useEffect(() => {
    const node = root.current;
    if (!node || typeof MutationObserver === "undefined") return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const observer = new MutationObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(() => setVersion((value) => value + 1), 250);
    });
    observer.observe(node, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["open"] });
    return () => { observer.disconnect(); clearTimeout(timer); };
  }, [root]);

  useEffect(() => {
    const found = findRanges(root.current, query);
    setMatches(found);
    setCurrent((index) => (found.length === 0 ? 0 : Math.min(index, found.length - 1)));
  }, [query, version, root]);

  useEffect(() => {
    const names = registry();
    const Highlight = HighlightClass();
    if (names && Highlight) {
      names.set(ALL, new Highlight(...matches.filter((_, index) => index !== current)));
      if (matches[current]) names.set(CURRENT, new Highlight(matches[current]));
      else names.delete(CURRENT);
    }
    if (jump.current && matches[current]) {
      jump.current = false;
      matches[current].startContainer.parentElement?.scrollIntoView?.({ block: "center" });
    }
  }, [matches, current]);

  const step = (direction: 1 | -1) => {
    if (matches.length === 0) return;
    jump.current = true;
    setCurrent((index) => (index + direction + matches.length) % matches.length);
  };

  const label = !query.trim() ? "" : matches.length === 0 ? "No matches" : `${current + 1} of ${matches.length}${matches.length >= 2000 ? "+" : ""}`;

  return (
    <div className="findbar" role="search">
      <input
        ref={input}
        className="findbar__input"
        type="search"
        value={query}
        placeholder="Find in conversation"
        aria-label="Find in conversation"
        onChange={(event) => { jump.current = true; setCurrent(0); setQuery(event.target.value); }}
        onKeyDown={(event) => {
          if (event.key === "Escape") { event.preventDefault(); onClose(); }
          else if (event.key === "Enter" && !event.nativeEvent.isComposing) { event.preventDefault(); step(event.shiftKey ? -1 : 1); }
        }}
      />
      <span className="findbar__count" aria-live="polite">{label}</span>
      <button type="button" className="findbar__button" aria-label="Previous match" disabled={matches.length === 0} onClick={() => step(-1)}>‹</button>
      <button type="button" className="findbar__button" aria-label="Next match" disabled={matches.length === 0} onClick={() => step(1)}>›</button>
      <button type="button" className="findbar__button" aria-label="Close find" onClick={onClose}>×</button>
    </div>
  );
}
