import type { AgentEvent, AgentFile, DriveCard, Provider, RunSummary, SheetCard, SheetMade, SqlResult } from "./api";

export type LlmStep = {
  kind: "llm";
  step: number;
  model: string;
  thinking: string;
  text: string;
  cost_inr: number;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  notes: string[];
};

export type ToolStep = {
  kind: "tool";
  step: number;
  id: string;
  name: string;
  input: Record<string, unknown>;
  needs_approval: boolean;
  status: "running" | "ok" | "error";
  result?: Record<string, unknown>;
  rows?: number;
  ms?: number;
  error?: string;
};

export type ApprovalStep = {
  kind: "approval";
  approval_id: string;
  tool: string;
  input: Record<string, unknown>;
  summary: string;
  card?: SheetCard | DriveCard | null;
  decision?: string;
};

/** A write that ran without a card because the person chose Permission mode Auto. */
export type AutoStep = {
  kind: "auto";
  id: string; // the tool call it let through
  tool: string;
  summary: string;
};

export type StepItem = LlmStep | ToolStep | ApprovalStep | AutoStep;

export type Route = Extract<AgentEvent, { type: "route" }>;

export type Turn = {
  key: string;
  role: "user" | "assistant";
  text: string;
  status: "running" | "done" | "error";
  route?: Route;
  steps: StepItem[];
  summary?: RunSummary;
  messageId?: string;
  thinkingStep?: number; // step currently waiting on the model
  files?: AgentFile[]; // files the agent made, shown as download buttons
  screen?: { image: string; pc: string }; // latest office PC screenshot (live only, never saved)
};

export function newAssistantTurn(key: string): Turn {
  return { key, role: "assistant", text: "", status: "running", steps: [] };
}

/** One reducer for both live streaming and restoring a saved chat. */
export function applyEvent(turn: Turn, ev: AgentEvent): Turn {
  switch (ev.type) {
    case "route":
      return { ...turn, route: ev };
    case "step_start":
      return { ...turn, thinkingStep: ev.step };
    case "llm":
      return {
        ...turn,
        thinkingStep: undefined,
        steps: [
          ...turn.steps,
          {
            kind: "llm",
            step: ev.step,
            model: ev.model,
            thinking: ev.thinking,
            text: ev.text,
            cost_inr: ev.cost_inr,
            input_tokens: ev.input_tokens,
            cached_tokens: ev.cached_tokens,
            output_tokens: ev.output_tokens,
            notes: ev.notes ?? [],
          },
        ],
      };
    case "tool_call":
      return {
        ...turn,
        steps: [
          ...turn.steps,
          { kind: "tool", step: ev.step, id: ev.id, name: ev.name, input: ev.input, needs_approval: ev.needs_approval, status: "running" },
        ],
      };
    case "tool_result":
      return {
        ...turn,
        steps: turn.steps.map((s) =>
          s.kind === "tool" && s.id === ev.id
            ? { ...s, status: ev.ok ? "ok" : "error", result: ev.result, rows: ev.rows, ms: ev.ms, error: ev.error }
            : s,
        ),
      };
    case "approval_required":
      return {
        ...turn,
        steps: [...turn.steps, { kind: "approval", approval_id: ev.approval_id, tool: ev.tool, input: ev.input, summary: ev.summary, card: ev.card }],
      };
    case "approval_result":
      return {
        ...turn,
        steps: turn.steps.map((s) => (s.kind === "approval" && s.approval_id === ev.approval_id ? { ...s, decision: ev.decision } : s)),
      };
    case "auto_approved":
      return { ...turn, steps: [...turn.steps, { kind: "auto", id: ev.id, tool: ev.tool, summary: ev.summary }] };
    case "file": {
      const files = turn.files ?? [];
      if (files.some((f) => f.file_id === ev.file_id)) return turn;
      return { ...turn, files: [...files, { file_id: ev.file_id, name: ev.name, mime: ev.mime }] };
    }
    case "screen":
      return ev.image ? { ...turn, screen: { image: ev.image, pc: ev.pc ?? "" } } : turn;
    case "answer":
      return { ...turn, text: ev.text };
    case "error":
      return { ...turn, text: ev.message, status: "error", thinkingStep: undefined };
    case "done":
      return { ...turn, summary: ev, status: turn.status === "error" ? "error" : "done", messageId: ev.message_id, thinkingStep: undefined };
    default:
      return turn;
  }
}

export function lastSqlResult(turn: Turn): SqlResult | null {
  for (let i = turn.steps.length - 1; i >= 0; i--) {
    const s = turn.steps[i];
    if (s.kind === "tool" && s.name === "sql_query" && s.status === "ok" && s.result && "columns" in s.result) {
      return s.result as unknown as SqlResult;
    }
  }
  return null;
}

/** The last successful database step of an answer (its id is what the CSV / Sheet buttons send). */
export function lastSqlStep(turn: Turn): ToolStep | null {
  for (let i = turn.steps.length - 1; i >= 0; i--) {
    const s = turn.steps[i];
    if (s.kind === "tool" && s.name === "sql_query" && s.status === "ok" && s.result && "columns" in s.result) return s;
  }
  return null;
}

/** Google Sheets the agent made in this answer. */
export function sheetsMade(turn: Turn): SheetMade[] {
  return turn.steps.flatMap((s) =>
    s.kind === "tool" && s.name === "mydrive_create_sheet" && s.status === "ok" && typeof s.result?.url === "string"
      ? [s.result as unknown as SheetMade]
      : [],
  );
}

export function pendingApproval(turn: Turn): ApprovalStep | null {
  const a = turn.steps.find((s): s is ApprovalStep => s.kind === "approval" && !s.decision);
  return a ?? null;
}

/**
 * Writes of this answer that ran in Auto, shown under it. "done" only when the write finished: sheet and Drive writes
 * say status "applied"; a result without a status (a PC task) counts as done; any other status or an error is "failed".
 */
export function autoDone(turn: Turn): { summary: string; state: "running" | "done" | "failed" }[] {
  return turn.steps.flatMap((s) => {
    if (s.kind !== "auto") return [];
    const call = turn.steps.find((t): t is ToolStep => t.kind === "tool" && t.id === s.id);
    const status = call?.result?.status;
    const state =
      !call || call.status === "running"
        ? "running"
        : call.status === "ok" && (status === undefined || status === "applied")
          ? "done"
          : "failed";
    return [{ summary: s.summary, state }];
  });
}

export function providerOf(turn: Turn): Provider {
  return turn.route?.provider ?? "demo";
}
