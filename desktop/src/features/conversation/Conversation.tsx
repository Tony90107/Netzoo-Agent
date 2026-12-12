/**
 * The conversation thread plus whatever the agent is currently asking for.
 */
import { Fragment, ReactNode, useEffect, useRef, useState } from "react";

import { DaemonConfig } from "../../transport/daemon";
import { isImagePath, readSettings } from "../../transport/files";
import { TraceEvent } from "../../transport/protocol";
import { Entry, entryTimestamp, SessionState } from "../../transport/session";
import { FigureStrip } from "../files/OutputImage";
import { outputPath } from "../timeline/results";
import { Splitter, usePaneSize } from "../../app/Splitter";
import { buildRuns, type ActivityRun } from "../timeline/model";
import { Markdown } from "./Markdown";
import { InputArea } from "./InputArea";
import { ModeSwitch } from "./ModeSwitch";
import { ReplyCardView } from "./ReplyCardView";
import { seconds, TurnActivity, useElapsed } from "./TurnActivity";
import { insertIntoComposer } from "./composerBus";
import { FindBar } from "./FindBar";
import { findTrouble, ModelTrouble } from "./ModelTrouble";

function BubbleBody({ entry }: { entry: Entry }) {
  if (entry.kind === "error") {
    return (
      <div className="bubble bubble--error">
        <div className="bubble__label">{entry.errorType}</div>
        <div className="bubble__body"><Markdown>{entry.text}</Markdown></div>
      </div>
    );
  }
  return (
    <div className={`bubble bubble--${entry.kind}${entry.kind === "agent" && entry.card?.headline ? " bubble--card" : ""}`}>
      <div className={`bubble__body${entry.kind === "user" ? " bubble__body--plain" : ""}`}>
        {entry.kind === "user"
          ? entry.text
          : entry.kind === "agent" && entry.card
            ? <ReplyCardView card={entry.card} text={entry.text} />
            : <Markdown>{entry.text}</Markdown>}
      </div>
    </div>
  );
}

/** Copy on every message; Edit on a message the person typed, which puts it back in the box to change and send again. */
export function MessageActions({ text, editable, canEdit }: { text: string; editable: boolean; canEdit: boolean }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }).catch(() => undefined);
  };
  return (
    <div className="msg__actions">
      <button type="button" className="msg__action" onClick={copy} aria-label="Copy message">{copied ? "Copied" : "Copy"}</button>
      {editable ? (
        <button
          type="button"
          className="msg__action"
          disabled={!canEdit}
          title={canEdit
            ? "Put this message back in the box to change it and send it again. The earlier reply stays in the session."
            : "Available when the agent is waiting for your message."}
          onClick={() => insertIntoComposer({ text, replace: true })}
        >
          Edit
        </button>
      ) : null}
    </div>
  );
}

function Bubble({ entry, canEdit }: { entry: Entry; canEdit: boolean }) {
  const own = entry.kind === "user";
  return (
    <div className={`msg msg--${own ? "user" : "other"}`}>
      <BubbleBody entry={entry} />
      <MessageActions text={entry.text} editable={own && (entry.action ?? "message") === "message"} canEdit={canEdit} />
    </div>
  );
}

/** Images a run's successful tools wrote, as project-relative outputs/ paths. */
export function runImages(trace: TraceEvent[], runId: string): string[] {
  const paths = trace
    .filter((event) => event.run_id === runId && event.event_type === "tool.completed" && event.payload?.status === "success" && event.payload?.superseded !== true)
    .flatMap((event) => Array.isArray(event.payload.artifacts) ? event.payload.artifacts : [])
    .filter((item): item is string => typeof item === "string")
    .map(outputPath)
    .filter((path): path is string => path !== null && isImagePath(path));
  return [...new Set(paths)];
}

type Props = {
  session: SessionState;
  /** Lets result images show as thumbnails under the run that wrote them. */
  config?: DaemonConfig;
  onAnswer: (text: string) => void;
  onSlash: (command: string) => void;
  onApprove: (planHash: string) => void;
  onDecline: () => void;
  onCancel: () => void;
  onOpenOutputs?: (paths: string[]) => void;
  /** A row under the input box (the model picker), as in Claude Code's composer. */
  composerFooter?: ReactNode;
  /** The find-in-conversation bar (⌘F / Ctrl+F). */
  findOpen?: boolean;
  onCloseFind?: () => void;
  /** Send a message again after the model could not answer, on another model when one is given. */
  onRetry?: (text: string, model?: string) => void;
};

export function Conversation({
  session,
  onAnswer,
  onSlash,
  onApprove,
  onDecline,
  onCancel,
  onOpenOutputs,
  composerFooter,
  config,
  findOpen = false,
  onCloseFind,
  onRetry,
}: Props) {
  const tail = useRef<HTMLDivElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const composerSlot = useRef<HTMLDivElement>(null);
  const followTail = useRef(true);
  const [choicesHeight, setChoicesHeight] = usePaneSize("choices-height", 320, 190, 1000);
  const hasChoices = !session.busy && session.view?.prompt_kind === "main" &&
    Boolean(session.view.card?.choices?.options.some((option) => option.available));
  const runs = buildRuns(session.trace);
  const items: ({ kind: "entry"; entry: Entry; at: number; order: number } | { kind: "run"; run: ActivityRun; at: number; order: number })[] = [
    ...session.entries.map((entry, order) => ({ kind: "entry" as const, entry, at: Date.parse(entryTimestamp(entry) ?? "") || 0, order })),
    ...runs.map((run, order) => ({ kind: "run" as const, run, at: Date.parse(run.startedAt) || 0, order })),
  ];
  items.sort((left, right) => left.at - right.at || (left.kind === "entry" ? 0 : 1) - (right.kind === "entry" ? 0 : 1) || left.order - right.order);

  useEffect(() => {
    if (followTail.current) tail.current?.scrollIntoView({ behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "end" });
  }, [session.entries.length, session.trace.length, session.busy, session.view]);

  // Edit needs a free-text box to land in: the main prompt, not a running turn or an approval.
  const paidModel = usePaidModel(config);
  const trouble = session.busy || session.stopped ? null
    : findTrouble(session.trace, session.entries, session.models?.router ?? "");
  const canEdit = !session.busy && !session.stopped && (session.view?.prompt_kind ?? "main") === "main";

  return (
    <section className="pane pane--wide">
      {findOpen ? <FindBar root={thread} onClose={onCloseFind ?? (() => undefined)} /> : null}
      <div className="thread" ref={thread} data-findable onScroll={(event) => {
        const node = event.currentTarget;
        followTail.current = node.scrollHeight - node.scrollTop - node.clientHeight < 100;
      }}>
        {session.entries.length === 0 && !session.busy ? (
          <div className="thread__empty">
            <strong className="thread__empty-title">What would you like to explore?</strong>
            <span>Describe a NetZoo goal, or ask how a workflow works.</span>
            <span>Nothing runs until you approve a plan.</span>
          </div>
        ) : null}
        {items.map((item) => item.kind === "entry"
          ? <Bubble key={`entry-${item.entry.id}`} entry={item.entry} canEdit={canEdit} />
          : <Fragment key={`run-${item.run.id}`}>
            <TurnActivity run={item.run} busy={session.busy && item.run.id === runs.at(-1)?.id} incomplete={session.missedEvents} />
            {config ? <FigureStrip config={config} paths={runImages(session.trace, item.run.id)} onOpen={(path) => onOpenOutputs?.([path])} /> : null}
          </Fragment>)}
        {trouble && onRetry ? <ModelTrouble trouble={trouble} paidModel={paidModel} onRetry={onRetry} /> : null}
        {session.busy ? (
          <div className="thread__progress">
            {/* While a step box is live it already says what is happening; this row keeps only Interrupt. */}
            {runs.at(-1)?.status === "Running" ? null : <BusyLine session={session} />}
            <button
              className="btn btn--quiet btn--small"
              type="button"
              // Interrupting ends the session, the same way Ctrl-C does in the
              // terminal. Say so here rather than surprising someone with it.
              title="Stop this turn. Nothing unfinished is reported as completed, and the session ends."
              onClick={onCancel}
            >
              Interrupt
            </button>
          </div>
        ) : null}
        <div ref={tail} />
      </div>

      {hasChoices ? <Splitter
        orientation="horizontal"
        className="splitter--composer"
        label="Resize choices and conversation: drag or use arrow keys"
        onDelta={(delta) => setChoicesHeight((composerSlot.current?.getBoundingClientRect().height || choicesHeight) - delta)}
      /> : null}
      <div
        ref={composerSlot}
        className={`composer-slot${hasChoices ? " composer-slot--resizable" : ""}`}
        style={hasChoices ? { height: choicesHeight } : undefined}
      >
        {session.stopped ? (
          <div className="composer composer--busy">This session has ended.</div>
        ) : session.view || session.busy ? (
          <InputArea
            // A null view while busy is the locked state; InputArea reads busy first.
            view={session.view ?? ({ prompt_kind: "main" } as never)}
            busy={session.busy}
            onAnswer={onAnswer}
            onApprove={onApprove}
            onDecline={onDecline}
            onOpenOutputs={onOpenOutputs}
          />
        ) : (
          <div className="composer composer--busy">Connecting…</div>
        )}
        {!session.stopped ? <div className="composer__footer">
          <ModeSwitch
            mode={session.view?.mode}
            disabled={session.busy || session.stopped || !session.view}
            onSelect={onSlash}
          />
          {composerFooter}
        </div> : null}
      </div>
    </section>
  );
}

/**
 * The status line while the turn has no running step to name: from sending a message until its run records its
 * first event it says "Starting…", with the seconds since the message was sent, in the turn view's own style, so
 * the line does not change shape when the steps begin.
 */
function BusyLine({ session }: { session: SessionState }) {
  const sent = [...session.entries].reverse().find((entry) => entry.kind === "user");
  const sentAt = sent ? entryTimestamp(sent) ?? "" : "";
  const last = session.trace.at(-1);
  const starting = !last || !sentAt || Date.parse(last.occurred_at) < Date.parse(sentAt);
  const elapsed = useElapsed(sentAt, true);
  return (
    <span className="turn-live__now" aria-live="polite">
      <span className="turn-live__star" aria-hidden="true">✻</span>
      <span className="turn-live__now-text">{session.progress ?? (starting ? "Starting…" : "Working…")}</span>
      {sentAt ? <span className="turn-live__elapsed">{seconds(elapsed * 1000)}</span> : null}
    </span>
  );
}

/** The first paid model NetZoo recommends under this provider (the "Retry with … (paid)" offer), or "". */
function usePaidModel(config?: DaemonConfig): string {
  const [paid, setPaid] = useState("");
  useEffect(() => {
    if (!config) return;
    readSettings(config).then((settings) => {
      const list = settings.provider?.recommended_models ?? settings.model_choices ?? [];
      setPaid(list.find((name) => !name.endsWith(":free")) ?? "");
    }).catch(() => undefined);
  }, [config]);
  return paid;
}
