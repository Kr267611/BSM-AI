"use client";

import { useState } from "react";
import { can, useMe } from "@/lib/access";
import { Bookmark, Download, ExternalLink, FileSpreadsheet } from "lucide-react";
import { downloadAnswerCsv, googleReloginUrl, patch, post, RELOGIN_HINT, type AgentFile, type SheetMade } from "@/lib/api";
import { lastSqlStep, sheetsMade, type Turn } from "@/lib/turns";

const chip =
  "inline-flex items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 py-1.5 text-[13px] text-ink hover:border-indigo hover:bg-paper disabled:opacity-60";

function msg(e: unknown) {
  return e instanceof Error ? e.message : String(e);
}

/** An error from the server; when Google needs a fresh sign-in, a button for it. */
export function SheetProblem({ text }: { text: string }) {
  return (
    <p className="mt-1.5 text-[12.5px] text-bad">
      {text}{" "}
      {text.includes(RELOGIN_HINT) && (
        <a className="font-medium text-indigo underline" href={googleReloginUrl()}>
          Sign in with Google again
        </a>
      )}
    </p>
  );
}

function OpenSheet({ sheet }: { sheet: SheetMade }) {
  return (
    <a className={chip} href={sheet.url} target="_blank" rel="noreferrer">
      <ExternalLink size={14} className="text-indigo" /> Open sheet
    </a>
  );
}

/** Under a database answer: the table as CSV, as a new Google Sheet, or saved for later. */
export function ReportCard({ turn, question }: { turn: Turn; question: string }) {
  const step = lastSqlStep(turn);
  const maySave = can(useMe(), "saved_reports", "edit");
  const [busy, setBusy] = useState<"" | "csv" | "sheet" | "save">("");
  const [sheet, setSheet] = useState<SheetMade | null>(null);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  if (!step || !turn.messageId || !step.result) return null;
  const result = step.result as { columns: string[]; rows: unknown[][]; row_count?: number; truncated?: boolean; sql?: string };
  const title = question.slice(0, 90) || "Report";
  const rows = result.row_count ?? result.rows.length;

  async function run(kind: "csv" | "sheet" | "save", fn: () => Promise<void>) {
    setBusy(kind);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <section aria-label="Report" className="mt-3 rounded-xl border border-line bg-surface px-3.5 py-3">
      <div className="flex items-center gap-2">
        <FileSpreadsheet size={17} className="flex-none text-indigo" />
        <p className="min-w-0 truncate text-[14px] font-medium">{title}</p>
        <span className="flex-none text-[12.5px] text-ink-3">
          {rows.toLocaleString("en-IN")}
          {result.truncated ? "+" : ""} rows
        </span>
      </div>
      <div className="mt-2.5 flex flex-wrap gap-2">
        <button className={chip} disabled={!!busy}
          onClick={() => run("csv", () => downloadAnswerCsv(turn.messageId!, step.id, `${title.replace(/[^\w\- ]+/g, "").trim() || "report"}.csv`))}>
          <Download size={14} className="text-indigo" /> {busy === "csv" ? "Creating…" : "CSV"}
        </button>
        {sheet ? (
          <OpenSheet sheet={sheet} />
        ) : (
          <button className={chip} disabled={!!busy}
            onClick={() => run("sheet", async () => setSheet(await post<SheetMade>("/api/exports/sheet", { message: turn.messageId, step: step.id, title })))}>
            <FileSpreadsheet size={14} className="text-indigo" /> {busy === "sheet" ? "Creating sheet…" : "Google Sheet"}
          </button>
        )}
        {maySave && <button className={chip} disabled={!!busy || !!saved}
          onClick={() => run("save", async () => {
            const r = await post<{ id: string }>("/api/artifacts", { title, columns: result.columns, rows: result.rows, sql: result.sql ?? "" });
            if (sheet) await patch(`/api/artifacts/${r.id}`, { sheet_url: sheet.url }).catch(() => {});
            setSaved("Saved to Saved reports");
          })}>
          <Bookmark size={14} className="text-indigo" /> Save
        </button>}
      </div>
      {saved && <p className="mt-1.5 text-[12.5px] text-ok">{saved}</p>}
      {error && <SheetProblem text={error} />}
    </section>
  );
}

/** Google Sheets the agent made in this answer. */
export function SheetCards({ turn }: { turn: Turn }) {
  const sheets = sheetsMade(turn);
  if (!sheets.length) return null;
  return (
    <div className="mt-3 space-y-2">
      {sheets.map((s) => (
        <section key={s.url} aria-label="Google Sheet" className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-3.5 py-3">
          <FileSpreadsheet size={18} className="flex-none text-ok" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-[14px] font-medium">{s.title}</p>
            <p className="text-[12.5px] text-ink-3">
              In your Google Drive
              {s.tabs?.length ? `: ${s.tabs.map((t) => `${t.name} (${t.rows.toLocaleString("en-IN")} rows${t.truncated ? ", partial" : ""})`).join(", ")}` : ""}
            </p>
          </div>
          <OpenSheet sheet={s} />
        </section>
      ))}
    </div>
  );
}

const SPREADSHEET = /\.(xlsx|xls|csv)$/i;

/** Next to an Excel file Claude made: open it as a Google Sheet in the user's own Drive. */
export function OpenInSheets({ file }: { file: AgentFile }) {
  const [busy, setBusy] = useState(false);
  const [sheet, setSheet] = useState<SheetMade | null>(null);
  const [error, setError] = useState("");
  if (!SPREADSHEET.test(file.name)) return null;
  if (sheet) return <OpenSheet sheet={sheet} />;
  return (
    <span className="inline-flex flex-col">
      <button
        className={chip}
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            setSheet(await post<SheetMade>(`/api/files/${encodeURIComponent(file.file_id)}/to-sheet`, {}));
          } catch (e) {
            setError(msg(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <FileSpreadsheet size={14} className="text-indigo" /> {busy ? "Opening…" : "Open in Google Sheets"}
      </button>
      {error && <SheetProblem text={error} />}
    </span>
  );
}
