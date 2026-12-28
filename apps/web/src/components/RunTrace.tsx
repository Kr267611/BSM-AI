"use client";

import { useState } from "react";
import { AlertTriangle, BookOpen, ChevronDown, ChevronRight, Database, FileSearch, FileText, FolderOpen, Globe, MessageCircle, Plug, Sheet, Table, Brain } from "lucide-react";
import { PROVIDER_COLOR, inr } from "@/lib/api";
import type { LlmStep, StepItem, ToolStep, Turn } from "@/lib/turns";
import { DataTable } from "./DataTable";

const TOOL_LABEL: Record<string, { label: (i: Record<string, unknown>) => string; icon: typeof Database }> = {
  sql_list_tables: { label: () => "Looked at the warehouse tables", icon: Database },
  sql_describe: { label: (i) => `Looked at columns: ${String(i.table ?? "")}`, icon: Table },
  sql_query: { label: () => "Ran an SQL query", icon: Database },
  docs_search: { label: (i) => `Searched documents: “${String(i.query ?? "").slice(0, 60)}”`, icon: FileSearch },
  wa_send: { label: () => "WhatsApp message", icon: MessageCircle },
  sheet_edit_preview: { label: (i) => `Planned sheet changes: ${String(i.spreadsheet ?? "")}`, icon: Sheet },
  sheet_edit_apply: { label: () => "Wrote to the sheet", icon: Sheet },
  mydrive_sheet_edit_preview: { label: (i) => `Planned changes to your sheet: ${String(i.spreadsheet ?? "")}`, icon: Sheet },
  mydrive_sheet_edit_apply: { label: () => "Wrote to your sheet", icon: Sheet },
  fms_systems: { label: () => "Looked at the FMS systems", icon: Sheet },
  fms_scores: { label: () => "Looked up FMS scores", icon: Sheet },
  fms_weak_spots: { label: () => "Looked for weak spots in FMS", icon: Sheet },
  fms_scoring: { label: () => "Looked up how FMS scores work", icon: Sheet },
  fms_sheet_tab: { label: (i) => `Read the FMS sheet: ${String(i.system ?? "")}${i.tab ? ` › ${String(i.tab)}` : ""}`, icon: Sheet },
  fms_sheet_map: { label: (i) => (i.find ? `Looked through all FMS sheets: “${String(i.find).slice(0, 60)}”` : `Looked at the tabs and formulas of ${String(i.system ?? "")}`), icon: Sheet },
  fms_sheet_rows: { label: (i) => `Read rows of the FMS sheet: ${String(i.system ?? "")}`, icon: Sheet },
  fms_refresh: { label: (i) => `Counted again: ${String(i.system ?? "")}`, icon: Sheet },
  fms_problems: { label: (i) => (i.system ? `Checked the FMS sheet: ${String(i.system)}` : "Checked all FMS sheets"), icon: Sheet },
  fms_fix_preview: { label: (i) => `Planned changes to the FMS sheet: ${String(i.system ?? "")}`, icon: Sheet },
  fms_questions: { label: (i) => (i.system ? `Looked at the open questions about ${String(i.system)}` : "Looked at the open questions about FMS sheets"), icon: Sheet },
  fms_answer: { label: (i) => `Saved answers about ${String(i.system ?? "")}`, icon: Sheet },
  fms_fix_apply: { label: () => "Wrote to the FMS sheet", icon: Sheet },
  mydrive_change_preview: { label: () => "Planned Drive file changes", icon: FolderOpen },
  mydrive_change_apply: { label: () => "Changed Drive files", icon: FolderOpen },
  chrome_start: { label: () => "Started Chrome", icon: Globe },
  chrome_open: { label: () => "Chrome: opened a site", icon: Globe },
  chrome_read: { label: () => "Chrome: read the page", icon: Globe },
  chrome_click: { label: () => "Chrome: click", icon: Globe },
  chrome_type: { label: () => "Chrome: typed", icon: Globe },
  chrome_select: { label: () => "Chrome: chose an option", icon: Globe },
  chrome_scroll: { label: () => "Chrome: scroll", icon: Globe },
  chrome_key: { label: () => "Chrome: key", icon: Globe },
  chrome_screenshot: { label: () => "Chrome: screenshot", icon: Globe },
  chrome_final_click: { label: () => "Chrome: final button", icon: Globe },
  skill_read: { label: (i) => `Read skill: ${String(i.skill ?? "")}`, icon: BookOpen },
  gdrive__drive_list: { label: () => "Listed files in the Google Drive folder", icon: FolderOpen },
  gdrive__drive_search: { label: (i) => `Searched Drive: “${String(i.query ?? "").slice(0, 60)}”`, icon: FolderOpen },
  gdrive__drive_read_file: { label: () => "Read a Drive file", icon: FileText },
  gdrive__sheet_info: { label: () => "Looked at the Google Sheet tabs", icon: Sheet },
  gdrive__sheet_read: { label: (i) => `Read Google Sheet${i.tab ? `: ${String(i.tab)}` : ""}`, icon: Sheet },
  gdrive__sheet_update_cells: { label: (i) => `Wrote to Google Sheet: ${String(i.range ?? "")}`, icon: Sheet },
  gdrive__sheet_append_row: { label: (i) => `Added a row to Google Sheet: ${String(i.tab ?? "")}`, icon: Sheet },
};

/** Label for a tool step: known tools get a readable label, other MCP tools show "server: tool". */
function toolMeta(name: string) {
  const known = TOOL_LABEL[name];
  if (known) return known;
  const [server, tool] = name.split("__");
  return tool ? { label: () => `${server}: ${tool}`, icon: Plug } : { label: () => name, icon: Database };
}

export function RunSummaryBar({ turn, open, onToggle }: { turn: Turn; open: boolean; onToggle: () => void }) {
  const s = turn.summary;
  const route = turn.route;
  const running = turn.status === "running";
  const toolCount = turn.steps.filter((x) => x.kind === "tool").length;
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[12.5px] text-ink-2">
      {route && (
        <span className="flex items-center gap-1.5 rounded-full border border-line bg-surface py-0.5 pr-2.5 pl-2">
          <span className="size-2 rounded-full" style={{ background: PROVIDER_COLOR[route.provider] }} aria-hidden />
          {(s?.models?.length ? s.models : [route.model_label]).join(" + ")}
        </span>
      )}
      {running ? (
        <span className="rounded-full bg-accent-soft px-2.5 py-0.5 text-accent">
          Working{turn.thinkingStep ? `, step ${turn.thinkingStep}` : ""}
        </span>
      ) : s ? (
        <>
          <Seg>{s.seconds}s</Seg>
          <Seg>{s.steps} steps</Seg>
          <Seg>{s.rows_read.toLocaleString("en-IN")} rows read</Seg>
          <Seg>{inr(s.cost_inr)}</Seg>
        </>
      ) : null}
      {(toolCount > 0 || turn.steps.length > 0) && (
        <button
          onClick={onToggle}
          aria-expanded={open}
          className="flex items-center gap-1 rounded-full px-2 py-0.5 font-medium text-accent hover:bg-accent-soft"
        >
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          {open ? "Hide steps" : "Show steps"}
        </button>
      )}
    </div>
  );
}

function Seg({ children }: { children: React.ReactNode }) {
  return <span className="rounded-full bg-paper px-2.5 py-0.5">{children}</span>;
}

export function StepList({ turn }: { turn: Turn }) {
  const color = PROVIDER_COLOR[turn.route?.provider ?? "demo"];
  return (
    <ol className="warp mt-3 space-y-3">
      {turn.route && (
        <li className="flex gap-3">
          <span className="knot" style={{ ["--knot" as string]: color }} />
          <div className="-mt-0.5 text-[13px] text-ink-2">
            <span className="font-medium text-ink">Router:</span> question type “{turn.route.intent}”
            {turn.route.complex ? " (hard)" : ""}, so <span className="font-medium text-ink">{turn.route.model_label}</span>.
            <span className="text-ink-3"> ({turn.route.reason}{turn.route.router !== "rules" ? `, router: ${turn.route.router}${turn.route.router_seconds != null ? ` ${turn.route.router_seconds}s` : ""}` : ""})</span>
          </div>
        </li>
      )}
      {turn.steps.map((s, i) => (
        <StepRow key={i} step={s} color={color} />
      ))}
      {turn.thinkingStep && (
        <li className="flex gap-3">
          <span className="knot running" style={{ ["--knot" as string]: color }} />
          <span className="-mt-0.5 text-[13px] text-ink-3">{turn.draft ? "Writing…" : "Model is thinking…"}</span>
        </li>
      )}
    </ol>
  );
}

function StepRow({ step, color }: { step: StepItem; color: string }) {
  if (step.kind === "llm") return <LlmRow step={step} color={color} />;
  if (step.kind === "tool") return <ToolRow step={step} color={color} />;
  if (step.kind === "auto")
    return (
      <li className="flex gap-3">
        <span className="knot" style={{ ["--knot" as string]: "var(--ok)" }} />
        <div className="-mt-0.5 text-[13px]">
          <span className="font-medium">Auto:</span> {step.summary} <span className="text-ok">ran without a card</span>
        </div>
      </li>
    );
  return (
    <li className="flex gap-3">
      <span className="knot" style={{ ["--knot" as string]: "var(--attn)" }} />
      <div className="-mt-0.5 text-[13px]">
        <span className="font-medium">Approval:</span> {step.summary}{" "}
        <span className={step.decision === "approve" ? "text-ok" : step.decision ? "text-bad" : "text-attn"}>
          {step.decision === "approve" ? "approved" : step.decision ? "cancelled" : "waiting"}
        </span>
      </div>
    </li>
  );
}

function LlmRow({ step, color }: { step: LlmStep; color: string }) {
  const [show, setShow] = useState(false);
  return (
    <li className="flex gap-3">
      <span className="knot" style={{ ["--knot" as string]: color, opacity: 0.55 }} />
      <div className="-mt-0.5 min-w-0 flex-1 text-[13px]">
        <div className="text-ink-2">
          <Brain size={13} className="mr-1.5 inline align-[-2px] text-ink-3" />
          <span className="mr-2">{step.text || "Wrote the answer"}</span>
          <span className="mr-2 text-ink-3">
            {step.model}, {step.input_tokens.toLocaleString("en-IN")} in
            {step.cached_tokens ? ` (+${step.cached_tokens.toLocaleString("en-IN")} cached)` : ""} / {step.output_tokens.toLocaleString("en-IN")} out, {inr(step.cost_inr)}
          </span>
          {step.thinking && (
            <button onClick={() => setShow((v) => !v)} className="text-accent hover:underline">
              {show ? "hide thinking" : "show thinking"}
            </button>
          )}
        </div>
        {step.notes.map((n) => (
          <p key={n} className="mt-1 text-attn">{n}</p>
        ))}
        {show && <p className="mt-1.5 rounded-md bg-paper px-3 py-2 whitespace-pre-wrap text-ink-2">{step.thinking}</p>}
      </div>
    </li>
  );
}

function ToolRow({ step, color }: { step: ToolStep; color: string }) {
  const [show, setShow] = useState(false);
  const meta = toolMeta(step.name);
  const Icon = meta.icon;
  const sql = typeof step.input.sql === "string" ? step.input.sql : null;
  const result = step.result as Record<string, unknown> | undefined;
  return (
    <li className="flex gap-3">
      <span
        className={`knot ${step.status === "running" ? "running" : ""}`}
        style={{ ["--knot" as string]: step.status === "error" ? "var(--bad)" : color }}
      />
      <div className="-mt-0.5 min-w-0 flex-1 text-[13px]">
        <button onClick={() => setShow((v) => !v)} className="flex items-center gap-2 text-left" aria-expanded={show}>
          <Icon size={13} className="text-ink-3" />
          <span className="font-medium text-ink">{meta.label(step.input)}</span>
          {step.status === "ok" && (
            <span className="text-ink-3">
              {step.rows !== undefined && step.rows > 0 ? `${step.rows.toLocaleString("en-IN")} rows, ` : ""}
              {step.ms ?? 0} ms
            </span>
          )}
          {step.status === "error" && (
            <span className="flex items-center gap-1 text-bad">
              <AlertTriangle size={12} /> error, sent back to the model
            </span>
          )}
          {show ? <ChevronDown size={13} className="text-ink-3" /> : <ChevronRight size={13} className="text-ink-3" />}
        </button>
        {Array.isArray(result?.steps) && (
          <ul className="mt-1 space-y-0.5 text-ink-2">
            {(result.steps as unknown[]).map((line, i) => (
              <li key={i}>{String(line)}</li>
            ))}
          </ul>
        )}
        {show && (
          <div className="mt-2 space-y-2">
            {sql && (
              <pre className="scroll-thin overflow-x-auto rounded-md border border-line bg-paper px-3 py-2 text-[12px] leading-relaxed text-ink">
                {sql}
              </pre>
            )}
            {!sql && Object.keys(step.input).length > 0 && (
              <pre className="scroll-thin overflow-x-auto rounded-md bg-paper px-3 py-2 text-[12px] text-ink-2">
                {JSON.stringify(step.input, null, 2)}
              </pre>
            )}
            {step.error && <p className="rounded-md bg-bad-soft px-3 py-2 text-bad">{step.error}</p>}
            {result && Array.isArray(result.columns) && Array.isArray(result.rows) && (
              <DataTable columns={result.columns as string[]} rows={result.rows as unknown[][]} />
            )}
            {result && Array.isArray(result.tables) && (
              <DataTable
                columns={["table", "rows"]}
                rows={(result.tables as { table: string; rows: number }[]).map((t) => [t.table, t.rows])}
              />
            )}
            {result && Array.isArray(result.results) && (
              <ul className="space-y-1.5">
                {(result.results as { text: string; source: string; section: string; link?: string }[]).map((r, i) => (
                  <li key={i} className="rounded-md bg-paper px-3 py-2 text-ink-2">
                    {r.text}
                    <span className="mt-0.5 block text-[12px] text-ink-3">
                      {r.link ? (
                        <a href={r.link} target="_blank" rel="noreferrer" className="underline hover:text-accent">
                          {r.source}
                        </a>
                      ) : (
                        r.source
                      )}
                      {r.section ? ` / ${r.section}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {result && typeof result.skill === "string" && (
              <p className="rounded-md bg-paper px-3 py-2 text-ink-2">
                “{String(result.name)}”: read the full method ({String(result.text ?? "").length.toLocaleString("en-IN")} characters). See it on the Skills page.
              </p>
            )}
            {result && Array.isArray(result.files) && (
              <DataTable
                columns={["file", "type", "folder path"]}
                rows={(result.files as { name: string; type: string; path: string }[]).map((f) => [f.name, f.type, f.path])}
              />
            )}
            {result && typeof result.text === "string" && !Array.isArray(result.results) && typeof result.skill !== "string" && (
              <pre className="scroll-thin max-h-60 overflow-auto rounded-md bg-paper px-3 py-2 text-[12px] whitespace-pre-wrap text-ink-2">
                {String(result.text).slice(0, 3000)}
              </pre>
            )}
            {result && result.status !== undefined && !Array.isArray(result.columns) && (
              <p className="rounded-md bg-paper px-3 py-2 text-ink-2">{String(result.note ?? result.status)}</p>
            )}
          </div>
        )}
      </div>
    </li>
  );
}
