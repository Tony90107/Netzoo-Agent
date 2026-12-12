/**
 * The input area takes its shape from `view.prompt_kind`, never from a guess.
 *
 * Every branch here sends a string the terminal state machine already accepts,
 * because it is the same state machine. The candidate buttons send a 1-based
 * number and the bundle buttons send a 1-based index, which is exactly what
 * `parse_clarification_assignments` and `bundle_clarification_continuation`
 * read; `field=value` is rejected by the wizard, so it is never sent.
 *
 * Execution is the one flow with its own controls. Asking for a preview and
 * approving it stay two separate acts, and the approval names the plan it
 * approves so the daemon can refuse a stale one.
 */
import { RefObject, useEffect, useRef, useState } from "react";

import { ViewPayload } from "../../transport/protocol";
import { ChoicePanel } from "./ChoicePanel";
import { Markdown } from "./Markdown";
import { isMac } from "../../app/platform";
import { registerComposer, rememberSent, sentHistory } from "./composerBus";

type Props = {
  view: ViewPayload;
  busy: boolean;
  onAnswer: (text: string) => void;
  onApprove: (planHash: string) => void;
  onDecline: () => void;
  onOpenOutputs?: (paths: string[]) => void;
};

function FreeText({
  placeholder,
  label,
  submitLabel,
  onSubmit,
  autoFocus = true,
  inputRef,
}: {
  placeholder: string;
  /** Accessible name when the placeholder is left empty because the question is already shown above. */
  label?: string;
  submitLabel: string;
  onSubmit: (text: string) => void;
  autoFocus?: boolean;
  inputRef?: RefObject<HTMLTextAreaElement>;
}) {
  const [text, setText] = useState("");
  /** Which sent message ↑ / ↓ is showing, or null while typing. */
  const [browse, setBrowse] = useState<number | null>(null);
  const ownRef = useRef<HTMLTextAreaElement>(null);
  const ref = inputRef ?? ownRef;
  const caret = useRef<number | null>(null);

  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);

  // Dropped paths and "Edit" on a sent message arrive here.
  useEffect(() => registerComposer(({ text: inserted, replace }) => {
    setBrowse(null);
    const node = ref.current;
    setText((current) => {
      if (replace || !current) { caret.current = inserted.length; return inserted; }
      const start = node?.selectionStart ?? current.length;
      const end = node?.selectionEnd ?? current.length;
      const before = current.slice(0, start);
      const after = current.slice(end);
      const lead = before && !/\s$/.test(before) ? " " : "";
      const trail = after && !/^\s/.test(after) ? " " : "";
      caret.current = (before + lead + inserted).length;
      return before + lead + inserted + trail + after;
    });
    node?.focus();
  }), []);

  // Put the caret after inserted text once React has written it.
  useEffect(() => {
    if (caret.current === null || !ref.current) return;
    ref.current.setSelectionRange(caret.current, caret.current);
    caret.current = null;
  }, [text]);

  const submit = () => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setText("");
    setBrowse(null);
    rememberSent(trimmed);
    onSubmit(trimmed);
  };

  /** ↑ in an empty box (or at the start of a recalled one) brings back earlier messages; ↓ goes forward. */
  const recall = (direction: -1 | 1): boolean => {
    const list = sentHistory();
    if (list.length === 0 || (browse === null && (text !== "" || direction === 1))) return false;
    const next = browse === null ? list.length - 1 : browse + direction;
    if (next < 0) return true;
    if (next >= list.length) { setBrowse(null); setText(""); return true; }
    setBrowse(next);
    caret.current = direction === -1 ? 0 : list[next].length;
    setText(list[next]);
    return true;
  };

  return (
    <div className="composer">
      <textarea
        ref={ref}
        className="composer__text"
        rows={3}
        value={text}
        placeholder={placeholder}
        aria-label={label || placeholder}
        onChange={(event) => { setText(event.target.value); setBrowse(null); }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing || event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) {
            // Fall through to Enter handling below.
          } else if (event.key === "ArrowUp" && !text.slice(0, event.currentTarget.selectionStart).includes("\n")) {
            if (recall(-1)) { event.preventDefault(); return; }
          } else if (event.key === "ArrowDown" && browse !== null && !text.slice(event.currentTarget.selectionEnd).includes("\n")) {
            if (recall(1)) { event.preventDefault(); return; }
          }
          // Enter sends; Shift-Enter is a newline, matching the terminal's
          // single-submission behaviour for a pasted multi-line task.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          }
        }}
      />
      <button className="btn btn--primary" type="button" disabled={!text.trim()} title={isMac() ? "Send (↩) · new line (⇧↩)" : "Send (Enter) · new line (Shift+Enter)"} onClick={submit}>
        {submitLabel}
      </button>
    </div>
  );
}

function Choices({
  title,
  options,
  onPick,
  extra,
  question,
}: {
  title: string;
  options: { key: string; label: string; detail?: string; answer: string }[];
  onPick: (answer: string) => void;
  extra?: React.ReactNode;
  question?: React.ReactNode;
}) {
  return (
    <div className="choices">
      {question}
      <div className="choices__title">{title}</div>
      <div className="choices__list">
        {options.map((option) => (
          <button
            key={option.key}
            className="choice"
            type="button"
            onClick={() => onPick(option.answer)}
          >
            <span className="choice__label">{option.label}</span>
            {option.detail ? <span className="choice__detail">{option.detail}</span> : null}
          </button>
        ))}
      </div>
      {extra}
    </div>
  );
}

/**
 * The agent's own wording for the current question.
 *
 * `view.text` is the exact string the terminal prints, mode prefix and all.
 * Showing it is what keeps the window honest: the reason an input was refused
 * lives there, and a UI that invented its own label would drop it.
 */
function AgentQuestion({ view }: { view: ViewPayload }) {
  const text = view.text
    .replace(/^\s*\[(Planning|Execute|Test)\]\s*/, "")
    .trim();
  if (!text) return null;
  return <Markdown className="agent-question">{text}</Markdown>;
}

/**
 * The file wizard's text without the lines that only tell a terminal user how
 * to type an answer (and the numbered candidates the buttons already show).
 * With nothing to pick, "Select input" becomes "Input". Only these fixed lines
 * change; every reason the agent wrote stays.
 */
const TERMINAL_ANSWER_LINES = new Set([
  "Enter a candidate number or a full path.",
  "Enter the full path.",
  "Selection >",
]);

function withoutTerminalAnswerLines(view: ViewPayload, candidates: string[]): ViewPayload {
  const listed = new Set(candidates.map((candidate, index) => `${index + 1}. ${candidate}`));
  const text = view.text
    .split("\n")
    .filter((line) => !TERMINAL_ANSWER_LINES.has(line.trim()) && !listed.has(line.trim()))
    .map((line) => (candidates.length === 0 ? line.replace(/^(\s*)Select input /, "$1Input ") : line))
    .join("\n");
  return { ...view, text };
}

function MainInput({ view, onAnswer, onOpenOutputs }: Pick<Props, "view" | "onAnswer" | "onOpenOutputs">) {
  const textRef = useRef<HTMLTextAreaElement>(null);
  const card = view.card;
  const asking = Boolean(card?.choices?.options.some((option) => option.available));
  const offersExecute = Boolean(card?.next_steps.some((step) => step.key === "execute"));
  const readyToExecute = view.next_prompt?.kind === "dry_run";
  const question = !asking ? view.next_prompt?.question?.trim() ?? "" : "";
  const fallback = asking ? "Or ask something else" : "What would you like to accomplish with NetZoo?";
  return (
    <div className="main-input">
      {card ? (
        <ChoicePanel
          card={card}
          onAnswer={onAnswer}
          onOpenOutputs={onOpenOutputs}
        />
      ) : null}
      {question ? (
        <Markdown className="main-input__question">{question}</Markdown>
      ) : null}
      {readyToExecute && !offersExecute ? (
        <button className="btn btn--primary" type="button" onClick={() => onAnswer("/execute")}>
          Review and execute this plan
        </button>
      ) : null}
      <FreeText
        inputRef={textRef}
        autoFocus={!asking}
        // The question above already says it; repeating it inside the box read as a duplicate.
        placeholder={question ? "" : fallback}
        label={question || fallback}
        submitLabel="Send"
        onSubmit={onAnswer}
      />
    </div>
  );
}

export function InputArea({ view, busy, onAnswer, onApprove, onDecline, onOpenOutputs }: Props) {
  if (busy) {
    return <div className="composer composer--busy">Working…</div>;
  }

  switch (view.prompt_kind) {
    case "execution_confirmation":
      return (
        <div className="approval">
          <div className="approval__title">
            Run the validated {view.plan?.workflow ?? "NetZoo"} workflow now?
          </div>
          <p className="approval__note">
            This executes the plan above once. The next prompt returns to Planning mode.
          </p>
          <div className="approval__actions">
            <button
              className="btn btn--danger"
              type="button"
              disabled={!view.plan_hash}
              onClick={() => view.plan_hash && onApprove(view.plan_hash)}
            >
              Execute this plan
            </button>
            <button className="btn" type="button" onClick={onDecline}>
              Cancel
            </button>
          </div>
        </div>
      );

    case "input_confirmation":
      return (
        <Choices
          title="Use the inputs shown above?"
          question={<AgentQuestion view={view} />}
          options={[
            { key: "yes", label: "Yes, use these", answer: "y" },
            { key: "no", label: "No, let me correct them", answer: "n" },
          ]}
          onPick={onAnswer}
          extra={
            <FreeText
              autoFocus={false}
              placeholder="Or type corrected paths as field=path"
              submitLabel="Send"
              onSubmit={onAnswer}
            />
          }
        />
      );

    case "clarification": {
      const plan = view.plan;
      if (view.preflight_correction) {
        // A different mode: the plan has its inputs but they failed
        // validation, so the answer corrects them by name.
        return (
          <div className="wizard">
            <AgentQuestion view={view} />
            <FreeText
              placeholder="Corrected inputs, as field=path"
              submitLabel="Use these inputs"
              onSubmit={onAnswer}
            />
          </div>
        );
      }
      if (view.choosing_bundle && plan && plan.input_bundle_options.length > 0) {
        return (
          <Choices
            title="Choose one complete set of inputs"
            options={plan.input_bundle_options.map((bundle, index) => ({
              key: bundle.bundle_id,
              label: bundle.directory,
              detail: Object.entries(bundle.inputs)
                .map(([field, path]) => `${field}: ${path.split("/").pop()}`)
                .join(" · "),
              answer: String(index + 1),
            }))}
            onPick={onAnswer}
            extra={
              <button className="btn btn--quiet" type="button" onClick={() => onAnswer("custom")}>
                Compose inputs myself
              </button>
            }
          />
        );
      }
      const field = view.target_field;
      const evidence = plan?.evidence.find((item) => item.field === field);
      const candidates = evidence?.candidates ?? [];
      return (
        <div className="wizard">
          <AgentQuestion view={withoutTerminalAnswerLines(view, candidates)} />
          <div className="wizard__field">
            Needs <code>{field ?? "an input"}</code>
            {evidence?.reason ? <span className="wizard__reason">{evidence.reason}</span> : null}
          </div>
          {candidates.length > 0 ? (
            <Choices
              title="Found in your workspace"
              options={candidates.map((candidate, index) => ({
                key: candidate,
                label: candidate,
                answer: String(index + 1),
              }))}
              onPick={onAnswer}
            />
          ) : null}
          <FreeText
            placeholder="Or type the full path"
            submitLabel="Use this path"
            onSubmit={onAnswer}
          />
        </div>
      );
    }

    case "main":
    default:
      return <MainInput view={view} onAnswer={onAnswer} onOpenOutputs={onOpenOutputs} />;
  }
}
