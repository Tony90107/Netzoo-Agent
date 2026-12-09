/**
 * One turn, inline in the conversation, the way Claude Code's desktop app shows a session: each step
 * opens with a line saying what it is doing; the actions it takes in a row are one collapsible group
 * ("Made 2 model calls, read 4 files ›"); each action opens to what it did (the model and its cost,
 * the files and their shapes, the command and the end of its output); what the step found (understood,
 * decision, plan) is written between the groups. While it runs, the running group is open and a status
 * line names the step; once done, the groups fold and one line closes the turn. Every step with its
 * findings is one click away ("Show every step"). The terminal shows the same actions (live_report.py).
 *
 * Every line is read from the run's trace, never written by a model. NetZoo's decisions are made by
 * code from the workflow contracts; a model's free-text "reason" is not what decided, so it is not
 * shown here as one. What a model did is shown by its recorded role (which part of the request it
 * read), its model name and its tokens.
 */
import { useEffect, useState } from "react";

import type { ActivityRun, Stage } from "../timeline/model";
import { actionLabel } from "../timeline/model";
import { ExternalLink } from "../help/ExternalLink";

const text = (value: unknown): string => typeof value === "string" ? value.trim() : "";
const short = (value: unknown): string => {
  const valueText = text(value);
  return valueText.length > 280 ? `${valueText.slice(0, 277)}…` : valueText;
};
const workflowNames = (value: unknown): string => Array.isArray(value)
  ? value.filter((action): action is string => typeof action === "string")
    .slice(0, 8).map((action) => actionLabel(action).replace(/^Run /, "")).join(", ")
  : "";

function stageDetails(stage: Stage): string[] {
  const details: string[] = [];
  for (const row of stage.rows) {
    const payload = row.payload;
    switch (row.eventType) {
      case "policy.loaded":
        details.push(`Used project policy${text(payload.agents_path) ? `: ${text(payload.agents_path)}` : ""}`);
        break;
      case "memory.retrieved": {
        const count = typeof payload.episode_count === "number" ? payload.episode_count : 0;
        details.push(`Checked saved profile and ${count} prior ${count === 1 ? "run" : "runs"}`);
        break;
      }
      case "decision.recorded":
        // The action is the recorded choice; its `reason` is model prose, so it is left out.
        if (payload.action === "no_tool") details.push("Reply in the conversation; no workflow is run");
        else if (text(payload.action) && !stage.rows.some((other) => other.eventType === "core.decision")) {
          details.push(`Selected ${actionLabel(text(payload.action))}`);
        }
        break;
      case "core.decision": {
        const line = decisionLine(payload);
        if (line) details.push(line);
        details.push(...decisionDetails(payload));
        break;
      }
      case "plan.created": {
        details.push(payload.status === "respond_only"
          ? "Response path: no workflow execution planned"
          : `Plan: ${text(payload.workflow) || "workflow"} · ${text(payload.status).replace(/_/g, " ") || "prepared"}`);
        if (Array.isArray(payload.evidence)) {
          for (const item of payload.evidence) {
            if (!item || typeof item !== "object") continue;
            const evidence = item as Record<string, unknown>;
            const field = text(evidence.field);
            const status = text(evidence.status).replace(/_/g, " ");
            if (!field || !status || status === "missing") continue;
            const value = short(evidence.value);
            details.push(`Input · ${field}: ${value || status} (${status})`);
          }
        }
        break;
      }
      case "routing.registry_match_completed": {
        const candidates = workflowNames(payload.hypothesis_actions);
        if (candidates) details.push(`Candidate workflows: ${candidates}`);
        const matched = workflowNames(payload.matched_actions);
        if (matched) details.push(`Registry matched: ${matched}`);
        else if (payload.status === "ambiguous") details.push("Registry result: ambiguous; no workflow selected");
        break;
      }
      case "routing.selection_conditions_unresolved":
        details.push("The stated preferences did not resolve the workflow choice");
        break;
      // Sub-steps, as the code records each one finishing (live while the step runs).
      case "routing.semantic_interpretation_retried":
        details.push("The first reading was incomplete; reading again");
        break;
      case "routing.semantic_interpretation_accepted": {
        const lines = readingLines(payload.reading);
        details.push(...(lines.length ? lines : ["Read what you asked for"]));
        break;
      }
      case "routing.study_purpose_detected":
        details.push(purposeLine(payload));
        break;
      case "routing.capability_checked":
        details.push("Checked what the methods can do", ...capabilityLines(payload.check));
        break;
      case "core.fact_check":
        details.push("Checked the stated facts", ...factCheckLines(payload));
        break;
      case "core.jev_guard": {
        const line = guardLine(payload);
        if (line) details.push(line);
        break;
      }
      case "routing.request_concerns_matched":
        details.push("Noted your stated concerns");
        break;
      case "routing.intent_classified":
        // An early reading the decision can overrule; shown, it contradicted the decision line.
        break;
      case "tool.started": {
        const action = text(payload.action);
        details.push(`${action ? actionLabel(action) : "Tool"} started${short(payload.purpose) ? `: ${short(payload.purpose)}` : ""}`);
        const lookup = payload.lookup;
        if (lookup && typeof lookup === "object") {
          const lookupData = lookup as Record<string, unknown>;
          if (text(lookupData.library)) details.push(`Documentation: ${short(lookupData.library)}`);
          if (text(lookupData.query)) details.push(`Search: ${short(lookupData.query)}`);
        }
        break;
      }
      case "tool.completed": {
        details.push(`Tool ${text(payload.status).replace(/_/g, " ") || "finished"}${short(payload.summary) ? `: ${short(payload.summary)}` : ""}`);
        const errors = Array.isArray(payload.errors) ? payload.errors.map(short).filter(Boolean) : [];
        for (const error of errors.slice(0, 3)) details.push(`  Problem: ${error}`);
        if (errors.length > 3) details.push(`  …and ${errors.length - 3} more problems (see the log)`);
        const artifacts = Array.isArray(payload.artifacts) ? payload.artifacts.map(text).filter(Boolean) : [];
        for (const file of artifacts.slice(0, 5)) details.push(`  Output: ${file}`);
        if (text(payload.log_file)) details.push(`  Log: ${text(payload.log_file)}`);
        break;
      }
      case "file.read":
      case "tool.command":
        // The same words as the entry list above (readLine, buildEntries).
        details.push(row.eventType === "file.read" ? readLine(payload).replace(/^✗ /, "")
          : `${payload.dry_run ? "Prepared, not run: " : ""}$ ${short(payload.command)}`);
        break;
      case "tool.refused":
        details.push(`Tool refused${short(payload.reason) ? `: ${short(payload.reason)}` : ""}`);
        break;
      case "evaluation.recorded":
        details.push(`Result ${text(payload.status).replace(/_/g, " ") || "reviewed"}${short(payload.reason) ? `: ${short(payload.reason)}` : ""}`);
        break;
      case "error.recorded":
        details.push(`Error${short(payload.message) ? `: ${short(payload.message)}` : ""}`);
        break;
      case "recovery.selected":
        details.push("Selected a recovery plan");
        break;
      default:
        break;
    }
  }
  const calls = modelCallLine(stage);
  if (calls) details.push(calls);
  return details;
}

function stageSources(stage: Stage): { title: string; url: string }[] {
  return stage.rows.flatMap((row) => {
    if (row.eventType !== "tool.completed" || !Array.isArray(row.payload.source_refs)) return [];
    return row.payload.source_refs.flatMap((ref) => {
      if (!ref || typeof ref !== "object") return [];
      const source = ref as Record<string, unknown>;
      const url = text(source.url);
      if (!/^https?:\/\//i.test(url)) return [];
      return [{ title: short(source.title) || url, url }];
    });
  });
}

const ROLE_LABELS: Record<string, string> = {
  semantic_interpreter: "read the request",
  semantic_reviewer: "review that reading",
  semantic_discriminator: "tell readings apart",
  semantic_sibling_repair: "repair the reading",
  intent_router: "classify the request",
  router: "route the request",
  router_repair: "repair the route",
  goal_read: "read the goal",
  study_purpose: "read the study purpose",
  capability_check: "check what the methods can do",
  capability_second_opinion: "second opinion on that check",
  capability_reread: "re-read that check",
  fact_check: "check the stated facts",
  data_facts: "read facts about the data",
  hypothesis_bases: "read what each reading rests on",
  request_concerns: "read stated concerns",
  selection_conditions: "read stated preferences",
  follow_up: "read the follow-up",
  normalization_need: "check whether normalization is needed",
  input_content_mapper: "match file contents to inputs",
  response: "write the reply",
};

const roleLabel = (role: string): string => ROLE_LABELS[role] ?? role.replace(/_/g, " ");
const shortModel = (model: string): string => model.split("/").pop() ?? model;

/** "gpt-4o-mini · 6 calls (read the request ×2, …) · 32,104 tokens", from `llm.completed` only. */
export function modelCallLine(stage: Stage): string {
  const calls = stage.rows.filter((row) => row.eventType === "llm.completed");
  if (calls.length === 0) return "";
  const models = [...new Set(calls.map((row) => text(row.payload.model)).filter(Boolean).map(shortModel))];
  const roles = new Map<string, number>();
  for (const row of calls) {
    const role = text(row.payload.role);
    if (role) roles.set(role, (roles.get(role) ?? 0) + 1);
  }
  const roleText = [...roles].map(([role, count]) => `${roleLabel(role)}${count > 1 ? ` ×${count}` : ""}`).join(", ");
  const failed = calls.filter((row) => row.payload.status === "failed").length;
  return [
    models.join(", ") || "Model",
    `${calls.length} ${calls.length === 1 ? "call" : "calls"}${roleText ? ` (${roleText})` : ""}`,
    stage.tokens ? `${stage.tokens.toLocaleString()} tokens` : "",
    failed ? `${failed} retried` : "",
  ].filter(Boolean).join(" · ");
}

/** "lioness_panda.per_sample_networks" -> "LIONESS-PANDA (per sample networks)". */
function deliveredBy(value: unknown): string {
  const [workflow, result] = String(value).split(".");
  const name = (workflow ?? "").replace(/_/g, "-").toUpperCase();
  return result ? `${name} (${result.replace(/_/g, " ")})` : name;
}

/**
 * What the capability check found for each result the request asked for. Only findings with an
 * explicit basis are shown: the workflows that deliver it, or a recorded limit. A bare "not
 * available" is left out: later checks can still settle it, and the decision line says how it ended.
 */
function capabilityLines(check: unknown): string[] {
  if (!check || typeof check !== "object") return [];
  const requirements = (check as Record<string, unknown>).requirements;
  if (!Array.isArray(requirements)) return [];
  const lines: string[] = [];
  for (const entry of requirements) {
    const item = (entry ?? {}) as Record<string, unknown>;
    if (item.kind !== "result" || !text(item.quote)) continue;
    const quote = `  “${short(item.quote)}”`;
    const by = Array.isArray(item.delivered_by) ? item.delivered_by.slice(0, 4).map(deliveredBy) : [];
    const more = Array.isArray(item.delivered_by) && item.delivered_by.length > 4 ? ` and ${item.delivered_by.length - 4} more` : "";
    if (item.status === "available" && by.length) lines.push(`${quote} → ${by.join(", ")}${more}`);
    else if (item.status === "with_step" && by.length) lines.push(`${quote} → with an extra step: ${by.join(", ")}${more}`);
    else if (item.status === "needs_fact" && by.length) lines.push(`${quote} → ${by.join(", ")}${more}, once a fact is confirmed`);
    else if (item.status === "not_available") {
      const limits = Array.isArray(item.limits) ? item.limits.map(short).filter(Boolean) : [];
      const notBy = Array.isArray(item.not_by) ? item.not_by.map((value) => String(value).replace(/_/g, " ")) : [];
      if (limits.length) lines.push(`${quote} → not available: ${limits[0]}`);
      else if (notBy.length) lines.push(`${quote} → not available: no workflow does ${notBy.join(", ")}`);
    }
  }
  return lines;
}

/** The fact check: which methods it weighed, and the questions the code held back, by rule. */
function factCheckLines(payload: Record<string, unknown>): string[] {
  const lines: string[] = [];
  const candidates = Array.isArray(payload.candidates) ? payload.candidates.map(text).filter(Boolean) : [];
  if (candidates.length) lines.push(`  Methods weighed: ${candidates.join(", ")}`);
  const rejected = Array.isArray(payload.rejected) ? payload.rejected : [];
  const rules = [...new Set(rejected.map((item) => text((item as Record<string, unknown>)?.rule).replace(/^R\d+[a-z]?\s+/i, "")).filter(Boolean))];
  if (rejected.length) {
    lines.push(`  ${rejected.length} possible ${rejected.length === 1 ? "question" : "questions"} not asked${rules.length ? `: ${rules.join("; ")}` : ""}`);
  }
  const accepted = Array.isArray(payload.accepted) ? payload.accepted.length : 0;
  if (accepted) lines.push(`  ${accepted} ${accepted === 1 ? "fact" : "facts"} to confirm with you`);
  return lines;
}

/** The independent second reading (jev guard), in what it did to the decision. */
function guardLine(payload: Record<string, unknown>): string {
  const jev = (payload.jev ?? {}) as Record<string, unknown>;
  const read = text(jev.kind);
  const confidence = typeof jev.confidence === "number" ? ` (${Math.round(jev.confidence * 100)}%)` : "";
  const reading = read ? `it read the request as ${read}${confidence}` : "";
  switch (payload.action) {
    case "clarify": return `Independent check changed the decision to asking what you want${reading ? `: ${reading}` : ""}`;
    case "ask": return `Independent check changed the decision to asking you first${reading ? `: ${reading}` : ""}`;
    case "agrees_or_unsure": return `Independent check: decision kept${reading ? `; ${reading}` : ""}`;
    default: return "";
  }
}

/** The study purpose as read, or that none was stated. */
function purposeLine(payload: Record<string, unknown>): string {
  const design = text(payload.design);
  const claims = Array.isArray(payload.claims) ? payload.claims.map((claim) => Array.isArray(claim) ? String(claim[0]) : text(claim)).filter(Boolean) : [];
  const parts = [design ? `design: ${design.replace(/_/g, " ")}` : "", claims.length ? `aims: ${claims.join(", ").replace(/_/g, " ")}` : ""].filter(Boolean);
  if (!parts.length) return "Read the study purpose: none stated";
  return `Read the study purpose: ${parts.join("; ")}${text(payload.design_quote) ? ` (“${short(payload.design_quote)}”)` : ""}`;
}

/** What the decision leads to: the code's own questions, the rule each rests on, and what is not possible. */
function decisionDetails(payload: Record<string, unknown>): string[] {
  const lines: string[] = [];
  const clarify = payload.clarify as Record<string, unknown> | null | undefined;
  if (clarify && text(clarify.question)) {
    lines.push(`  Will ask: “${short(clarify.question)}”`);
    const candidates = Array.isArray(clarify.candidates) ? clarify.candidates.map(text).filter(Boolean) : [];
    if (candidates.length) lines.push(`  Possible methods: ${candidates.slice(0, 8).join(", ")}${candidates.length > 8 ? ` and ${candidates.length - 8} more` : ""}`);
  }
  for (const entry of Array.isArray(payload.facts) ? payload.facts.slice(0, 4) : []) {
    const fact = (entry ?? {}) as Record<string, unknown>;
    if (!text(fact.question)) continue;
    lines.push(`  Will ask: “${short(fact.question)}”`);
    if (text(fact.contract_quote)) lines.push(`    Rule: “${short(fact.contract_quote)}”`);
  }
  for (const entry of Array.isArray(payload.declined) ? payload.declined.slice(0, 4) : []) {
    const declined = (entry ?? {}) as Record<string, unknown>;
    if (text(declined.line)) lines.push(`  Not possible: ${short(declined.line)}`);
  }
  return lines;
}

/** What the code decided (`core.decision`), in words; "" for a kind it does not name. */
function decisionLine(payload: Record<string, unknown>): string {
  const workflows = Array.isArray(payload.workflows)
    ? payload.workflows.filter((name): name is string => typeof name === "string" && name !== "NO-TOOL")
    : [];
  switch (payload.kind) {
    case "DO": {
      // DO means "can deliver"; the basis says how (core_decision.py), so only a run is called one.
      const names = workflows.join(", ");
      const part = payload.partial ? " (part of what you asked)" : "";
      if (payload.basis === "run") return `Decision: prepare a run of ${names || "the workflow"}${part}`;
      if (payload.basis === "run_held") return `Decision: hold the run of ${names || "the workflow"} for now${part}`;
      return names ? `Decision: ${names} can give what you asked for${part}` : "";
    }
    case "ASK": return "Decision: ask you for what is still missing";
    case "CLARIFY": return "Decision: ask what you want to get";
    case "DECLINE": return "Decision: not possible with the available methods";
    default: return "";
  }
}

const ARTIFACT_WORDS: Record<string, string> = {
  regulatory_network: "a regulatory network",
  coexpression_network: "a co-expression network",
  regulatory_network_and_tf_activity: "a regulatory network with TF activity",
  signed_regulatory_effect_network: "a signed regulatory network",
  multi_omic_network: "a network across omics layers",
  tf_activity_matrix: "TF activity per sample",
  expression_matrix: "an expression matrix",
  measurement_dataset: "a dataset",
  pvalue_matrix: "a p-value matrix",
  mutation_matrix: "a mutation matrix",
  pathway_mutation_matrix: "pathway mutation scores",
  gene_mutation_scores: "gene mutation scores",
  sample_distance_matrix: "distances between samples",
  sample_cluster_assignment: "sample clusters",
  community_assignment: "network communities",
  validation_report: "a validation report",
  pathway_heterogeneity_table: "pathways that vary between patients",
};
const GRANULARITY_WORDS: Record<string, string> = { aggregate: "one for all samples", sample_specific: "one per sample" };
const REGULATOR_WORDS: Record<string, string> = { tf: "TFs", mirna: "miRNAs" };

const OPERATION_WORDS: Record<string, string> = {
  infer: "build it", analyze: "analyze it", explain: "explain it", acquire: "get the data",
  prepare: "prepare the data", validate: "check it",
};

function valueWords(dimension: string, value: string): string {
  if (dimension === "operation") return `you want to ${OPERATION_WORDS[value] ?? value.replace(/_/g, " ")}`;
  if (dimension === "input_artifact") return `input: ${ARTIFACT_WORDS[value] ?? value.replace(/_/g, " ")}`;
  if (dimension === "artifact_type") return ARTIFACT_WORDS[value] ?? value.replace(/_/g, " ");
  if (dimension === "granularity") return GRANULARITY_WORDS[value] ?? value.replace(/_/g, " ");
  if (dimension === "regulator_type") return `regulators: ${REGULATOR_WORDS[value] ?? value}`;
  if (dimension === "target_type") return `targets: ${value === "gene" ? "genes" : value.replace(/_/g, " ")}`;
  if (dimension === "entity_type") return `about: ${value.replace(/_/g, " ")}`;
  if (dimension === "selection_tag") return `method feature: ${value.replace(/_/g, " ")}`;
  return value.replace(/_/g, " ");
}

/**
 * The accepted reading (interpretation/reading_view.py): what the model understood and the user's
 * words each stated value rests on. It is the model's output that routing went on to use; its
 * free-text rationale is never part of it.
 */
export function readingLines(reading: unknown): string[] {
  if (!Array.isArray(reading) || reading.length === 0) return [];
  const lines: string[] = [];
  const several = reading.length > 1;
  if (several) lines.push(`Understood ${reading.length} possible readings:`);
  reading.forEach((entry, index) => {
    if (!entry || typeof entry !== "object") return;
    const item = entry as Record<string, unknown>;
    const artifact = ARTIFACT_WORDS[text(item.artifact_type)] ?? "";
    const granularity = GRANULARITY_WORDS[text(item.granularity)] ?? "";
    const regulators = Array.isArray(item.regulator_types)
      ? item.regulator_types.map((value) => REGULATOR_WORDS[String(value)]).filter(Boolean) : [];
    const what = [artifact, granularity, regulators.length ? `regulators: ${regulators.join(" and ")}` : ""].filter(Boolean).join(", ");
    const asked = item.operation === "explain" ? " (to be explained, not run)" : "";
    lines.push(`${several ? `${index + 1}. ` : "Understood: "}${what || "no specific result"}${asked}`);
    for (const stated of Array.isArray(item.stated) ? item.stated : []) {
      const row = stated as Record<string, unknown>;
      if (text(row.quote)) lines.push(`  “${short(row.quote)}” → ${valueWords(text(row.dimension), text(row.value))}`);
    }
    const inferred = (Array.isArray(item.inferred) ? item.inferred : [])
      .map((row) => valueWords(text((row as Record<string, unknown>).dimension), text((row as Record<string, unknown>).value)))
      .filter(Boolean);
    if (inferred.length) lines.push(`  Not stated, inferred: ${[...new Set(inferred)].join(", ")}`);
    const unresolved = Array.isArray(item.unresolved) ? item.unresolved.map((value) => String(value).replace(/_/g, " ")) : [];
    if (unresolved.length) lines.push(`  Not clear from the request: ${unresolved.join(", ")}`);
  });
  return lines;
}

/** The model call a running step is waiting on, by its recorded label ("checking the stated facts"). */
export function nowDoing(stage: Stage | undefined): string {
  if (!stage?.running) return "";
  const last = stage.rows.at(-1);
  return last?.eventType === "llm.started" && typeof last.payload.label === "string" ? last.payload.label : "";
}

/** Bookkeeping nodes: shown only when something went wrong in them. */
const QUIET_NODES = new Set(["apply_project_policy", "retrieve_memory", "consolidate_memory"]);

function stepLabel(stage: Stage): string {
  const doing = stage.running;
  switch (stage.node) {
    case "classify": return doing ? "Reading your request" : "Read your request";
    case "plan": return doing ? "Building a plan" : "Built a plan";
    case "evaluate_plan": return doing ? "Checking the plan" : "Checked the plan";
    case "execute_tool": {
      // One node run can start several tools (a lookup, then the workflow); name each once.
      const actions = [...new Set(stage.rows.filter((row) => row.eventType === "tool.started")
        .map((row) => text(row.payload.action)).filter(Boolean))];
      if (actions.length === 1 && actions[0] === "inspect_inputs") {
        return doing ? "Checking the input files" : "Checked the input files";
      }
      const names = actions
        .map((action) => {
          const label = actionLabel(action);
          return label.startsWith("Run ") ? label.slice(4) : label.charAt(0).toLowerCase() + label.slice(1);
        });
      const what = names.length === 0 ? "the workflow" : names.length === 1 ? names[0]
        : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
      return `${doing ? "Running" : "Ran"} ${what}`;
    }
    case "evaluate": return doing ? "Checking the result" : "Checked the result";
    case "recover": return doing ? "Choosing a recovery" : "Chose a recovery";
    case "respond": return doing ? "Writing the reply" : "Wrote the reply";
    case "input_content_mapper": return doing ? "Matching file contents to inputs" : "Matched file contents to inputs";
    case "follow_up": return doing ? "Reading your follow-up" : "Read your follow-up";
    default: return stage.label;
  }
}

export function seconds(ms: number | null): string {
  if (ms === null) return "";
  return ms < 1000 ? "<1 s" : ms < 60_000 ? `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)} s` : `${Math.floor(ms / 60_000)} min ${Math.round((ms % 60_000) / 1000)} s`;
}

function stageStatus(stage: Stage, busy: boolean): string {
  if (stage.failed) return "Failed";
  if (stage.interrupted) return "Interrupted";
  if (stage.waiting) return "Waiting for input";
  if (stage.running) return busy ? "Working" : "Awaiting events";
  if (stage.warning) return "Needs attention";
  return seconds(stage.durationMs);
}

/** The folded line: what the turn came to, how long the agent worked, and what it took. */
export function runSummary(run: ActivityRun, visible: Stage[], busy: boolean): string {
  const worked = run.stages.reduce((total, stage) => total + (stage.durationMs ?? 0), 0);
  const calls = run.stages.reduce((total, stage) => total + stage.rows.filter((row) => row.eventType === "llm.completed").length, 0);
  const failedAt = visible.find((stage) => stage.failed);
  const lead = run.status === "Failed" ? `Failed${failedAt ? ` at "${stepLabel(failedAt)}"` : ""}`
    : run.status === "Interrupted" ? "Interrupted"
      : run.status === "Waiting" ? "Waiting for you"
        : run.status === "Running" ? (busy ? "Working" : "Awaiting events")
          : "Worked";
  const counts = [
    worked ? seconds(worked) : "",
    `${visible.length} ${visible.length === 1 ? "step" : "steps"}`,
    calls ? `${calls} model ${calls === 1 ? "call" : "calls"}` : "",
  ].filter(Boolean).join(" · ");
  return run.status === "Completed" ? `Worked ${counts}` : `${lead} · ${counts}`;
}

const folder = (path: string): string => {
  const trimmed = path.replace(/\/+$/, "");
  return trimmed.includes("/") ? trimmed.slice(0, trimmed.lastIndexOf("/")) : ".";
};

/** "1,000 rows × 50 columns", from a `file.read` event. */
function shape(payload: Record<string, unknown>): string {
  return typeof payload.rows === "number" && typeof payload.columns === "number"
    ? `${payload.rows.toLocaleString("en-US")} rows × ${payload.columns.toLocaleString("en-US")} columns` : "";
}

type Read = Record<string, unknown>;
const uniqueReads = (reads: Read[]): Read[] => [...new Map(reads.map((read) => [text(read.path), read])).values()];

function readLine(read: Read): string {
  const path = text(read.path) || "a file";
  if (text(read.error)) return `✗ Could not read ${path}: ${short(read.error)}`;
  if (read.preview) return `Looked at ${path}`;
  return `Read ${path}${shape(read) ? ` (${shape(read)})` : ""}`;
}

/** A few files one per line; many summarised by folder, with any that failed (live_report.files_lines). */
export function filesLines(reads: Read[]): string[] {
  const unique = uniqueReads(reads);
  if (unique.length <= 3) return unique.map(readLine);
  const folders = [...new Set(unique.map((read) => folder(text(read.path))))];
  const more = folders.length > 3 ? ` and ${folders.length - 3} more` : "";
  return [`${unique.length} files in ${folders.slice(0, 3).join(", ")}${more}`,
    ...unique.filter((read) => text(read.error)).slice(0, 2).map(readLine)];
}

function filesTitle(reads: Read[]): string {
  const unique = uniqueReads(reads);
  const verb = unique.every((read) => read.preview) ? "Looked at" : "Read";
  if (unique.length === 1) return `${verb} ${text(unique[0].path) || "a file"}`;
  const folders = new Set(unique.map((read) => folder(text(read.path))));
  return `${verb} ${unique.length} files${folders.size > 1 ? ` in ${folders.size} folders` : ""}`;
}

/** One command a tool ran (`tool.command`), its newest line while it runs, and how it ended (`tool.exited`). */
export type Command = {
  text: string;
  cwd: string;
  dryRun: boolean;
  live: string;
  exitCode: number | null;
  timedOut: boolean;
  durationMs: number | null;
  output: string;
  errors: string;
  exited: boolean;
};

export type Entry = {
  kind: "model" | "files" | "tool" | "note";
  title: string;
  node: string;
  /** The index in `run.stages` of the step it happened in. */
  stage: number;
  status: "running" | "done" | "failed";
  /** model: its timing; tool: search, result, problems, outputs; note: the lines under it. */
  details: string[];
  reads: Read[];
  label: string;
  model: string;
  commands: Command[];
};

/** What one reading, decision or plan says under its line: the words each value rests on, the questions, the inputs. */
function noteDetails(eventType: string, payload: Record<string, unknown>): string[] {
  switch (eventType) {
    case "routing.semantic_interpretation_accepted": return readingLines(payload.reading).slice(1).map((line) => line.trim());
    case "core.decision": return decisionDetails(payload).map((line) => line.trim());
    case "plan.created": {
      const lines: string[] = [];
      for (const item of Array.isArray(payload.evidence) ? payload.evidence : []) {
        if (!item || typeof item !== "object") continue;
        const evidence = item as Record<string, unknown>;
        const field = text(evidence.field);
        const status = text(evidence.status).replace(/_/g, " ");
        if (!field || !status) continue;
        // The container mounts the project at /work; shown as the person finds it (as RunDescription does).
        const value = short(evidence.value).replace(/^\/work\//, "");
        lines.push(`${field}: ${status === "missing" ? "missing" : `${value || status} (${status})`}`);
      }
      return lines;
    }
    default: return [];
  }
}

/** The note lines an event adds (what was understood, the decision, the plan, a problem). */
function noteLines(eventType: string, payload: Record<string, unknown>, hasDecision: boolean): string[] {
  switch (eventType) {
    case "routing.semantic_interpretation_accepted": return readingLines(payload.reading).slice(0, 1);
    case "core.decision": { const line = decisionLine(payload); return line ? [line] : []; }
    case "decision.recorded": return payload.action === "no_tool" && !hasDecision ? ["Reply in the conversation; no workflow is run"] : [];
    case "plan.created": return payload.status === "respond_only" ? []
      : [`Plan: ${text(payload.workflow) || "workflow"} · ${text(payload.status).replace(/_/g, " ") || "prepared"}`];
    case "evaluation.recorded": return payload.status === "failed" ? [`✗ Result failed: ${short(payload.reason)}`] : [];
    case "error.recorded": return [text(payload.message) ? `✗ Error: ${short(payload.message)}` : "✗ Error"];
    default: return [];
  }
}

/**
 * One entry per thing the agent did: a model call, the files it read (many in a row become one), a
 * tool with its commands and their output, and the notes (understood / decision / plan) that the
 * view writes between them. The same actions as the terminal (live_report.TurnView), from the same events.
 */
export function buildEntries(run: ActivityRun): Entry[] {
  const entries: Entry[] = [];
  let hasDecision = false;
  const running = (kind: Entry["kind"]) => [...entries].reverse().find((entry) => entry.kind === kind && entry.status === "running");
  run.stages.forEach((stage, stageIndex) => {
    const node = stage.node;
    if (QUIET_NODES.has(node) && !stage.failed) return;
    const make = (kind: Entry["kind"], title: string, status: Entry["status"] = "running"): Entry =>
      ({ kind, title, node, stage: stageIndex, status, details: [], reads: [], label: "", model: "", commands: [] });
    for (const row of stage.rows) {
      const payload = row.payload;
      if (row.eventType !== "file.read") {
        for (const entry of entries) {
          if (entry.kind === "files" && entry.status === "running") {
            entry.status = uniqueReads(entry.reads).every((read) => text(read.error)) ? "failed" : "done";
          }
        }
      }
      switch (row.eventType) {
        case "llm.started": {
          const label = text(payload.label) || roleLabel(text(payload.role));
          const lean = payload.role === "lean";
          if (!lean) for (const entry of entries) if (entry.kind === "model" && entry.status === "running" && entry.node !== "lean") entry.status = "done";
          entries.push({ ...make("model", label.charAt(0).toUpperCase() + label.slice(1)), node: lean ? "lean" : node, label, model: shortModel(text(payload.model)) });
          break;
        }
        case "llm.returned": {
          const entry = entries.find((item) => item.kind === "model" && item.status === "running" && item.label === text(payload.label));
          if (!entry) break;
          const took = seconds(typeof payload.duration_ms === "number" ? payload.duration_ms : null);
          if (text(payload.error)) { entry.status = "failed"; entry.details = [`Failed after ${took}: ${text(payload.error)}`]; break; }
          entry.status = "done";
          entry.details = [[took, typeof payload.tokens === "number" && payload.tokens ? `${payload.tokens.toLocaleString("en-US")} tokens` : ""].filter(Boolean).join(" · ")];
          break;
        }
        case "llm.completed": {
          const entry = entries.find((item) => item.kind === "model" && item.status === "running" && item.node !== "lean");
          if (!entry) break;
          entry.status = payload.status === "failed" ? "failed" : "done";
          if (!entry.model && text(payload.model)) entry.model = shortModel(text(payload.model));
          entry.details = [[
            typeof payload.duration_ms === "number" && payload.duration_ms ? seconds(payload.duration_ms) : "",
            typeof payload.total_tokens === "number" && payload.total_tokens ? `${payload.total_tokens.toLocaleString("en-US")} tokens` : "",
          ].filter(Boolean).join(" · ")].filter(Boolean);
          break;
        }
        case "file.read": {
          const tool = running("tool");
          if (tool) { tool.reads.push(payload); break; }
          let last = entries.at(-1);
          if (!last || last.kind !== "files" || last.status !== "running" || last.node !== node
            || Boolean(last.reads[0]?.preview) !== Boolean(payload.preview)) {
            last = make("files", "");
            entries.push(last);
          }
          last.reads.push(payload);
          last.title = filesTitle(last.reads);
          break;
        }
        case "tool.started": {
          const action = text(payload.action);
          const title = action === "inspect_inputs" ? "Check the input files" : action ? actionLabel(action) : "Run a tool";
          const entry = make("tool", title.charAt(0).toUpperCase() + title.slice(1));
          const lookup = payload.lookup as Record<string, unknown> | undefined;
          if (lookup && text(lookup.query)) entry.details.push(`Search: ${short(lookup.query)}`);
          entries.push(entry);
          break;
        }
        case "tool.command": {
          let tool = running("tool");
          if (!tool) { tool = make("tool", "Run a command"); entries.push(tool); }
          tool.commands.push({ text: text(payload.command), cwd: text(payload.cwd), dryRun: Boolean(payload.dry_run), live: "",
            exitCode: null, timedOut: false, durationMs: null, output: "", errors: "", exited: false });
          break;
        }
        case "tool.output": {
          const command = running("tool")?.commands.at(-1);
          if (command && !command.exited) command.live = short(payload.line);
          break;
        }
        case "tool.exited": {
          const command = running("tool")?.commands.at(-1);
          if (!command) break;
          Object.assign(command, {
            exited: true, live: "", timedOut: Boolean(payload.timed_out), output: text(payload.output), errors: text(payload.errors),
            exitCode: typeof payload.exit_code === "number" ? payload.exit_code : null,
            durationMs: typeof payload.duration_ms === "number" ? payload.duration_ms : null,
          });
          break;
        }
        case "tool.completed": {
          let tool = running("tool");
          if (!tool) { tool = make("tool", actionLabel(text(payload.action) || "tool")); entries.push(tool); }
          const summary = short(payload.summary);
          if (payload.status === "failed") {
            tool.status = "failed";
            tool.details.push(`✗ ${summary || "Failed"}`);
            const errors = Array.isArray(payload.errors) ? payload.errors.map(short).filter(Boolean) : [];
            tool.details.push(...errors.slice(0, 2).map((error) => `Problem: ${error}`));
          } else {
            tool.status = "done";
            if (summary) tool.details.push(`✓ ${summary}`);
          }
          const artifacts = Array.isArray(payload.artifacts) ? payload.artifacts.map(text).filter(Boolean) : [];
          tool.details.push(...artifacts.slice(0, 5).map((file) => `Output: ${file}`));
          if (text(payload.log_file)) tool.details.push(`Log: ${text(payload.log_file)}`);
          for (const command of tool.commands) command.live = "";
          break;
        }
        case "tool.refused": {
          const reason = `Not started: ${short(payload.reason)}`;
          const tool = running("tool");
          if (tool) { tool.status = "failed"; tool.details.push(`✗ ${reason}`); }
          else entries.push(make("note", reason, "failed"));
          break;
        }
        default: {
          const lines = noteLines(row.eventType, payload, hasDecision);
          lines.forEach((line, index) => {
            const failed = line.startsWith("✗ ");
            const note = make("note", failed ? line.slice(2) : line, failed ? "failed" : "done");
            if (index === 0) note.details = noteDetails(row.eventType, payload);
            entries.push(note);
          });
          if (row.eventType === "core.decision") hasDecision = true;
        }
      }
    }
    if (!stage.running) {  // a graph-path model call ends with its step at the latest
      for (const entry of entries) if (entry.kind === "model" && entry.status === "running" && entry.node === node) entry.status = "done";
    }
  });
  if (run.status !== "Running") {
    for (const entry of entries) {
      if (entry.status !== "running") continue;
      entry.status = run.status === "Failed" || run.status === "Interrupted" ? "failed" : "done";
      for (const command of entry.commands) command.live = "";
    }
  }
  return entries;
}

/** Under the closing line, only what the groups above may hide: the files written and the problems. */
export function summaryLines(entries: Entry[]): string[] {
  const lines: string[] = [];
  const outputs = [...new Set(entries.flatMap((entry) => entry.details.filter((line) => line.startsWith("Output: ")).map((line) => line.slice(8))))];
  if (outputs.length) lines.push(`Outputs: ${outputs.slice(0, 5).join(", ")}${outputs.length > 5 ? ` and ${outputs.length - 5} more` : ""}`);
  const problems = [...new Set(entries.filter((entry) => entry.status === "failed").map((entry) => entry.kind === "note" ? entry.title
    : `${entry.title}: ${entry.details.find((line) => line.startsWith("✗ "))?.slice(2) ?? "failed"}`))];
  for (const problem of problems.slice(0, 3)) lines.push(`Problem: ${problem}`);
  return lines;
}

/** What each step is for, written by the view (never by a model): the line that opens the step. */
const STEP_PURPOSE: Record<string, string> = {
  classify: "to work out which workflow fits what you asked",
  plan: "to find each input the workflow needs",
  evaluate_plan: "before anything runs",
};

export type FlowItem =
  | { type: "step"; stage: Stage; index: number }
  | { type: "note"; entry: Entry }
  | { type: "group"; key: string; entries: Entry[] };

/**
 * The turn as Claude Code's desktop app shows a session: each step opens with a line saying what it is
 * doing; the actions it takes in a row are one collapsible group ("Made 2 model calls, read 4 files");
 * what the step found (understood / decision / plan) is written between the groups.
 */
export function buildFlow(run: ActivityRun, entries: Entry[]): FlowItem[] {
  const items: FlowItem[] = [];
  run.stages.forEach((stage, index) => {
    if (QUIET_NODES.has(stage.node) && !stage.failed && !stage.warning) return;
    items.push({ type: "step", stage, index });
    for (const entry of entries) {
      if (entry.stage !== index) continue;
      if (entry.kind === "note") { items.push({ type: "note", entry }); continue; }
      const last = items.at(-1);
      if (last?.type === "group") last.entries.push(entry);
      else items.push({ type: "group", key: `${index}-${items.length}`, entries: [entry] });
    }
  });
  return items;
}

const plural = (count: number, one: string, many = `${one}s`): string => `${count} ${count === 1 ? one : many}`;

/** "Made 2 model calls, read 4 files, ran 1 command": the actions of a group, in the order they began. */
export function groupTitle(entries: Entry[]): string {
  const parts = new Map<string, string>();
  const looked = (entry: Entry) => entry.kind === "files" && Boolean(entry.reads[0]?.preview);
  for (const entry of entries) {
    const key = looked(entry) ? "looked" : entry.kind;
    if (parts.has(key)) continue;
    const same = entries.filter((item) => item.kind === entry.kind && looked(item) === looked(entry));
    if (entry.kind === "model") parts.set(key, `made ${plural(same.length, "model call")}`);
    else if (entry.kind === "files") {
      const reads = uniqueReads(same.flatMap((item) => item.reads));
      parts.set(key, `${key === "looked" ? "looked at" : "read"} ${plural(reads.length, "file")}`);
    } else if (entry.kind === "tool") {
      const commands = same.reduce((total, item) => total + item.commands.length, 0);
      const bare = same.filter((item) => item.commands.length === 0).length;
      parts.set(key, [commands ? `ran ${plural(commands, "command")}` : "", bare ? `used ${plural(bare, "tool")}` : ""].filter(Boolean).join(", "));
    }
  }
  const title = [...parts.values()].filter(Boolean).join(", ");
  const failed = entries.filter((entry) => entry.status === "failed").length;
  return `${title.charAt(0).toUpperCase()}${title.slice(1)}${failed ? ` · ${failed} failed` : ""}`;
}

/** The short text at the right of an action: how long it took, or that a command failed. */
function entryMeta(entry: Entry): string {
  if (entry.kind === "model") return entry.details[0]?.split(" · ")[0] ?? "";
  if (entry.kind === "tool") {
    const took = entry.commands.reduce((total, command) => total + (command.durationMs ?? 0), 0);
    return took ? seconds(took) : "";
  }
  return "";
}

function Chevron({ open }: { open: boolean }) {
  return <span className={`turn-flow__chevron${open ? " is-open" : ""}`} aria-hidden="true">›</span>;
}

function CommandView({ command }: { command: Command }) {
  const failed = command.timedOut || (command.exitCode !== null && command.exitCode !== 0);
  const output = [command.output, command.errors].filter(Boolean).join("\n");
  return (
    <div className="turn-cmd">
      {command.dryRun ? <div className="turn-cmd__caption">Prepared, not run</div>
        : command.cwd ? <div className="turn-cmd__caption">in {command.cwd}</div> : null}
      <pre className="turn-cmd__line"><code>$ {command.text}</code></pre>
      {output ? <pre className="turn-cmd__output"><code>{output}</code></pre>
        : command.live ? <pre className="turn-cmd__output is-live"><code>{command.live}</code></pre> : null}
      {command.timedOut ? <div className="turn-cmd__exit is-failed">Stopped: it ran past the time limit</div>
        : failed ? <div className="turn-cmd__exit is-failed">Exit code {command.exitCode}</div>
          : command.exited && !output ? <div className="turn-cmd__exit">No output</div> : null}
    </div>
  );
}

/** What one action shows when opened: the model and its cost, the files and their shapes, the commands and their output. */
function EntryDetail({ entry }: { entry: Entry }) {
  const files = uniqueReads(entry.reads);
  const fileList = files.length ? (
    <ul className="turn-act__files">
      {files.slice(0, 40).map((read, index) => <li key={index} className={text(read.error) ? "is-failed" : undefined}>{readLine(read)}</li>)}
      {files.length > 40 ? <li>…and {files.length - 40} more</li> : null}
    </ul>
  ) : null;
  if (entry.kind === "model") {
    return (
      <ul className="turn-act__lines">
        {entry.model ? <li>Model: {entry.model}</li> : null}
        {entry.details.map((line, index) => <li key={index} className={entry.status === "failed" ? "is-failed" : undefined}>{line}</li>)}
        {entry.status === "running" ? <li>Waiting for the answer…</li> : null}
      </ul>
    );
  }
  if (entry.kind === "files") return fileList;
  return (
    <>
      {fileList}
      {entry.commands.map((command, index) => <CommandView key={index} command={command} />)}
      {entry.details.length ? (
        <ul className="turn-act__lines">
          {entry.details.map((line, index) => <li key={index} className={line.startsWith("✗") || line.startsWith("Problem:") ? "is-failed" : undefined}>{line}</li>)}
        </ul>
      ) : null}
    </>
  );
}

const hasDetail = (entry: Entry): boolean => entry.kind === "files" ? entry.reads.length > 0
  : entry.kind === "model" ? Boolean(entry.model || entry.details.length || entry.status === "running")
    : Boolean(entry.reads.length || entry.commands.length || entry.details.length);

function Mark({ status }: { status: Entry["status"] }) {
  return status === "running" ? <span className="thread__spinner turn-flow__mark" aria-hidden="true" />
    : <span className={`turn-flow__mark turn-flow__dot is-${status}`} aria-hidden="true" />;
}

/** Opened while it runs, folded once done, unless the person opened or closed it themselves. */
function useOpen(): [(key: string, fallback: boolean) => boolean, (key: string, fallback: boolean) => void] {
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const isOpen = (key: string, fallback: boolean) => chosen[key] ?? fallback;
  const toggle = (key: string, fallback: boolean) => setChosen((previous) => ({ ...previous, [key]: !(previous[key] ?? fallback) }));
  return [isOpen, toggle];
}

function ActionRow({ entry, id, isOpen, toggle }: {
  entry: Entry; id: string;
  isOpen: (key: string, fallback: boolean) => boolean;
  toggle: (key: string, fallback: boolean) => void;
}) {
  // A running command is opened, so its newest output line shows as it prints.
  const fallback = entry.status === "running" && entry.kind === "tool" && entry.commands.length > 0;
  const open = isOpen(id, fallback);
  const detail = hasDetail(entry);
  return (
    <li className={`turn-act is-${entry.status}`}>
      <button type="button" className="turn-act__head" aria-expanded={detail ? open : undefined} disabled={!detail}
        onClick={() => toggle(id, fallback)}>
        <Mark status={entry.status} />
        <span className="turn-act__title">{entry.title}</span>
        <span className="turn-act__meta">{entryMeta(entry)}</span>
        {detail ? <Chevron open={open} /> : null}
      </button>
      {detail && open ? <div className="turn-act__detail"><EntryDetail entry={entry} /></div> : null}
    </li>
  );
}

function Flow({ items, run, busy }: { items: FlowItem[]; run: ActivityRun; busy: boolean }) {
  const [isOpen, toggle] = useOpen();
  if (items.length === 0) return null;
  return (
    <div className="turn-flow">
      {items.map((item, itemIndex) => {
        if (item.type === "step") {
          const purpose = STEP_PURPOSE[item.stage.node] ?? "";
          const status = stageStatus(item.stage, busy);
          return (
            <p key={`step-${item.index}`} className={`turn-flow__step${item.stage.failed ? " is-failed" : ""}`}>
              <strong>{stepLabel(item.stage)}</strong>{purpose ? <span className="turn-flow__purpose"> — {purpose}</span> : null}
              {status && !item.stage.running ? <span className="turn-flow__took">{status}</span> : null}
            </p>
          );
        }
        if (item.type === "note") {
          const { entry } = item;
          return (
            <div key={`note-${itemIndex}`} className={`turn-flow__note is-${entry.status}`}>
              <p>{entry.title}</p>
              {entry.details.length ? <ul>{entry.details.map((line, index) => <li key={index}>{line}</li>)}</ul> : null}
            </div>
          );
        }
        const running = run.status === "Running" && item.entries.some((entry) => entry.status === "running");
        const failed = item.entries.some((entry) => entry.status === "failed");
        const open = isOpen(item.key, running);
        return (
          <div key={item.key} className={`turn-group${running ? " is-running" : ""}${failed ? " is-failed" : ""}`}>
            <button type="button" className="turn-group__head" aria-expanded={open} onClick={() => toggle(item.key, running)}>
              {running ? <span className="thread__spinner turn-flow__mark" aria-hidden="true" /> : null}
              <span className="turn-group__title">{groupTitle(item.entries)}</span>
              <Chevron open={open} />
            </button>
            {open ? (
              <ol className="turn-group__actions">
                {item.entries.map((entry, index) => <ActionRow key={index} entry={entry} id={`${item.key}-${index}`} isOpen={isOpen} toggle={toggle} />)}
              </ol>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

/** Seconds since `startedAt`, ticking while active. */
export function useElapsed(startedAt: string, active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  const begin = Date.parse(startedAt);
  return Number.isNaN(begin) ? 0 : Math.max(0, Math.floor((now - begin) / 1000));
}

export function TurnActivity({ run, busy, incomplete }: {
  run: ActivityRun;
  busy: boolean;
  incomplete: boolean;
}) {
  // The full step list is folded; the step lines, action groups, a status line and a closing line are shown instead.
  const [stepsOpen, setStepsOpen] = useState(false);
  const active = run.status === "Running" && busy;
  const visible = run.stages.filter((stage) => !QUIET_NODES.has(stage.node) || stage.failed || stage.warning);
  const current = [...visible].reverse().find((stage) => stage.running);
  const elapsed = useElapsed(run.startedAt, active);
  // A resume or a bare lifecycle record has no steps to show; an empty "0 steps" box is only noise.
  if (visible.length === 0 && !active && !incomplete) return null;
  const entries = buildEntries(run);
  const summary = active ? [] : summaryLines(entries);
  return (
    <div className={`turn-activity turn-live${active ? " is-active" : ""}`}>
      <Flow items={buildFlow(run, entries)} run={run} busy={busy} />
      {active ? (
        <div className="turn-live__now" aria-live="polite">
          <span className="turn-live__star" aria-hidden="true">✻</span>
          <span className="turn-live__now-text">{current ? stepLabel(current) : "Starting"}…</span>
          <span className="turn-live__elapsed">{seconds(elapsed * 1000)}</span>
        </div>
      ) : (
        <div className="turn-live__summary">
          <strong>{runSummary(run, visible, busy)}</strong>
          {summary.length ? <ul>{summary.map((line, index) => <li key={index}>{line}</li>)}</ul> : null}
        </div>
      )}
      <details className="turn-live__steps" open={stepsOpen}
        onToggle={(event) => setStepsOpen((event.currentTarget as HTMLDetailsElement).open)}>
        <summary className="turn-activity__head">
          <span className="turn-activity__status">{stepsOpen ? "Hide every step" : `Show every step (${visible.length})`}</span>
        </summary>
      <div className="turn-activity__body">
        {incomplete ? <p className="turn-activity__note">Some activity events are missing.</p> : null}
        <ol className="turn-activity__stages">
          {visible.map((stage) => {
            const details = stageDetails(stage);
            const sources = stageSources(stage);
            return (
              <li className="turn-activity__stage" key={stage.id}>
                <span className={`turn-activity__marker${stage.failed ? " is-failed" : stage.warning ? " is-warning" : stage.running ? " is-running" : ""}`} aria-hidden="true" />
                <div>
                  <div className="turn-activity__stage-head">
                    <strong>{stepLabel(stage)}</strong>
                    <span>{stageStatus(stage, busy)}</span>
                  </div>
                  {details.length > 0 || (busy && nowDoing(stage)) ? (
                    <ul className="turn-activity__details">
                      {details.map((detail, index) => <li key={`${stage.id}-${index}`}>{detail}</li>)}
                      {busy && nowDoing(stage) ? (
                        <li className="turn-activity__now"><span className="thread__spinner" aria-hidden="true" />
                          {nowDoing(stage).charAt(0).toUpperCase() + nowDoing(stage).slice(1)}…</li>
                      ) : null}
                    </ul>
                  ) : null}
                  {sources.length > 0 ? <ul className="turn-activity__sources">{sources.map((source, index) => <li key={`${stage.id}-source-${index}`}>Source: <ExternalLink href={source.url}>{source.title}</ExternalLink></li>)}</ul> : null}
                </div>
              </li>
            );
          })}
        </ol>
        {visible.length === 0 ? <p className="turn-activity__note">Starting the request…</p> : null}
      </div>
      </details>
    </div>
  );
}
