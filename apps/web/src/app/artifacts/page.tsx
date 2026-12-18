"use client";

import { useCallback, useEffect, useState } from "react";
import { can, useMe } from "@/lib/access";
import { Download, ExternalLink, FileSpreadsheet, Trash2 } from "lucide-react";
import { api, del, downloadSavedCsv, post, timeAgo, type SheetMade } from "@/lib/api";
import { DataTable } from "@/components/DataTable";
import { btnGhost, ErrorNote, Page, Section } from "@/components/Page";
import { SheetProblem } from "@/components/ReportCard";

type Saved = { id: string; title: string; columns: string[]; rows: unknown[][]; sql: string; sheet_url: string; created_at: number };
type Made = { id: string; title: string; url: string; tabs: { name: string; rows: number }[]; created_at: number };

function fileName(title: string) {
  return `${title.replace(/[^\w\- ]+/g, "").trim().slice(0, 60) || "report"}.csv`;
}

export default function SavedReportsPage() {
  const edit = can(useMe(), "saved_reports", "edit");
  const [saved, setSaved] = useState<Saved[]>([]);
  const [sheets, setSheets] = useState<Made[]>([]);
  const [error, setError] = useState("");
  const [rowError, setRowError] = useState<{ id: string; text: string } | null>(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => {
    api<{ saved: Saved[]; sheets: Made[] }>("/api/exports")
      .then((r) => {
        setSaved(r.saved);
        setSheets(r.sheets);
      })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function act(id: string, fn: () => Promise<void>) {
    setBusy(id);
    setRowError(null);
    try {
      await fn();
    } catch (e) {
      setRowError({ id, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy("");
    }
  }

  const btn = `${btnGhost} flex items-center gap-1.5`;
  return (
    <Page title="Saved reports" intro="Reports saved from chat and Google Sheets that BSM AI made. CSV files open directly in Excel.">
      {error && <ErrorNote text={error} />}

      {sheets.length > 0 && (
        <Section title="Google Sheets made for you">
          <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
            {sheets.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <FileSpreadsheet size={17} className="flex-none text-ok" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14.5px] font-medium">{s.title}</p>
                  <p className="text-[12.5px] text-ink-3">
                    {s.tabs.length ? `${s.tabs.map((t) => `${t.name} (${t.rows.toLocaleString("en-IN")} rows)`).join(", ")}, ` : ""}
                    {timeAgo(s.created_at)}
                  </p>
                </div>
                <a className={btn} href={s.url} target="_blank" rel="noreferrer">
                  <ExternalLink size={14} /> Open sheet
                </a>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="Saved from chat">
        {!saved.length && !error && (
          <p className="rounded-xl border border-dashed border-line-strong px-5 py-8 text-[14.5px] text-ink-2">
            No saved reports yet. Ask a data question in chat, then click “Save” under the answer.
          </p>
        )}
        <ul className="space-y-6">
          {saved.map((a) => (
            <li key={a.id}>
              <div className="mb-2 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2 className="text-[16px] font-semibold">{a.title}</h2>
                  <p className="text-[12.5px] text-ink-3">
                    {a.rows.length.toLocaleString("en-IN")} rows, {timeAgo(a.created_at)}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button className={btn} disabled={busy === a.id} onClick={() => act(a.id, () => downloadSavedCsv(a.id, fileName(a.title)))}>
                    <Download size={14} /> CSV
                  </button>
                  {a.sheet_url ? (
                    <a className={btn} href={a.sheet_url} target="_blank" rel="noreferrer">
                      <ExternalLink size={14} /> Open sheet
                    </a>
                  ) : edit && (
                    <button
                      className={btn}
                      disabled={busy === a.id}
                      onClick={() => act(a.id, async () => {
                        const made = await post<SheetMade>(`/api/artifacts/${a.id}/sheet`, {});
                        setSaved((list) => list.map((x) => (x.id === a.id ? { ...x, sheet_url: made.url } : x)));
                      })}
                    >
                      <FileSpreadsheet size={14} /> {busy === a.id ? "Creating…" : "Google Sheet"}
                    </button>
                  )}
                  {edit && <button aria-label={`Delete ${a.title}`} className="rounded p-1.5 text-ink-3 hover:bg-paper hover:text-bad" onClick={async () => { await del(`/api/artifacts/${a.id}`); load(); }}>
                    <Trash2 size={15} />
                  </button>}
                </div>
              </div>
              {rowError?.id === a.id && <SheetProblem text={rowError.text} />}
              <DataTable columns={a.columns} rows={a.rows} />
            </li>
          ))}
        </ul>
      </Section>
    </Page>
  );
}
