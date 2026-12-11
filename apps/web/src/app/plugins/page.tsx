"use client";

import { useCallback, useEffect, useState } from "react";
import { api, del, patch, post, timeAgo } from "@/lib/api";
import { btnGhost, btnPrimary, ErrorNote, inputCls, Page, Section, Toggle } from "@/components/Page";

type Plugin = {
  id: string;
  name: string;
  description: string;
  category: string;
  status: "connected" | "demo" | "not_connected" | "error";
  enabled: number;
  tools: string[];
  needs_approval: string[];
  mcp: { error: string; kind: string; builtin: boolean; mode: string; setup_hint: string; url_host: string } | null;
};

type SheetSync = {
  table: string;
  spreadsheet_id: string;
  tab: string;
  spreadsheet?: string;
  rows?: number;
  synced_at?: number;
  error?: string;
  columns: { name: string; header: string; type: string }[];
};

type DriveStatus = {
  connected: boolean;
  mode: "live" | "sample" | "off";
  status: string;
  error: string;
  share_with: string;
  sync_minutes: number;
  last_sync: { at: number; docs?: { files?: number; updated?: number; removed?: number; errors?: string[]; error?: string }; seconds?: number } | null;
  sheets: SheetSync[];
};

type DriveFile = { id: string; name: string; type: string; path: string };

const STATUS: Record<Plugin["status"], { label: string; cls: string }> = {
  connected: { label: "Juda hua", cls: "bg-ok-soft text-ok" },
  demo: { label: "Sample data", cls: "bg-attn-soft text-attn" },
  not_connected: { label: "Abhi nahi juda", cls: "bg-paper text-ink-3" },
  error: { label: "Error", cls: "bg-bad-soft text-bad" },
};

const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Plugin[]>("/api/plugins").then(setPlugins).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function run(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  return (
    <Page
      title="Connectors"
      intro="Connector se AI aapke software aur files padh sakta hai. Google Sheets aur Drive yahan se judte hain. Jo connector band hai, AI use nahi dekhta. Kuch bhi likhne ya bhejne se pehle AI aapka approval leta hai."
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}

      <Section title="Google Sheets & Drive" note="Shared 'BSM AI' folder ki sheets (jaise FMS) AI padh sakta hai, aur docs aur PDF search mein aate hain.">
        <DrivePanel onChange={load} />
      </Section>

      <Section title="Saare connectors">
        <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
          {plugins.map((p) => (
            <li key={p.id} className="flex flex-wrap items-start gap-4 px-5 py-4">
              <div className="min-w-[240px] flex-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="text-[15px] font-semibold">{p.name}</h2>
                  <span className={`rounded-full px-2.5 py-0.5 text-[12px] ${STATUS[p.status]?.cls ?? STATUS.not_connected.cls}`}>
                    {STATUS[p.status]?.label ?? p.status}
                  </span>
                  {p.mcp && <span className="text-[12px] text-ink-3">MCP{p.mcp.url_host ? `: ${p.mcp.url_host}` : ""}</span>}
                </div>
                <p className="mt-1 max-w-[62ch] text-[14px] text-ink-2">{p.description}</p>
                {p.mcp?.error && <p className="mt-1.5 max-w-[70ch] text-[13px] text-bad">{p.mcp.error}</p>}
                {p.mcp?.mode === "off" && <p className="mt-1.5 max-w-[70ch] text-[13px] text-ink-3">{p.mcp.setup_hint}</p>}
                {p.tools.length > 0 && (
                  <p className="mt-2 flex flex-wrap gap-1.5 text-[12.5px]">
                    {p.tools.map((t) => (
                      <code key={t} className={`rounded px-1.5 py-0.5 ${p.needs_approval.includes(t) ? "bg-attn-soft text-attn" : "bg-paper text-ink-2"}`}>
                        {t}
                        {p.needs_approval.includes(t) ? " (approval)" : ""}
                      </code>
                    ))}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-3 pt-1">
                {p.mcp && p.mcp.mode !== "off" && (
                  <button className={btnGhost} onClick={() => run(() => post(`/api/plugins/${p.id}/reconnect`))}>
                    Dobara jodo
                  </button>
                )}
                {p.mcp && !p.mcp.builtin && (
                  <button
                    className={btnGhost}
                    onClick={() => confirm(`'${p.name}' MCP server hata dein?`) && run(() => del(`/api/mcp/servers/${p.id.slice(4)}`))}
                  >
                    Hatao
                  </button>
                )}
                {p.status === "not_connected" ? (
                  <span className="text-[13px] text-ink-3">{p.mcp ? "Setup baaki" : "Roadmap mein"}</span>
                ) : (
                  <Toggle on={!!p.enabled} onChange={(v) => run(() => patch(`/api/plugins/${p.id}`, { enabled: v }))} label={`${p.name} chalu`} />
                )}
              </div>
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Naya connector jodo"
        note="Koi bhi software jiska MCP server ho (HTTPS URL). Uske read-only tools seedha chalenge; baaki har tool approval card ke baad. Token sirf server pe rehta hai."
      >
        <AddServer onAdded={load} onError={setError} />
      </Section>
    </Page>
  );
}

function DrivePanel({ onChange }: { onChange: () => void }) {
  const [d, setD] = useState<DriveStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<DriveStatus>("/api/drive").then(setD).catch((e) => setError(msg(e)));
  }, []);
  useEffect(load, [load]);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
      load();
      onChange();
    }
  }

  if (!d) return error ? <ErrorNote text={error} /> : null;

  if (d.mode === "off")
    return (
      <div className="rounded-xl border border-line bg-surface px-5 py-4 text-[14px] leading-relaxed text-ink-2">
        <p className="font-semibold text-ink">Google Drive abhi juda nahi hai.</p>
        <ol className="mt-2 list-decimal space-y-1 pl-5">
          <li>Google Cloud mein ek service account banao aur uski JSON key download karo (Drive API aur Sheets API on karke).</li>
          <li>Drive mein &quot;BSM AI&quot; folder banao aur use service account ke email ke saath share karo (Editor, agar sheet mein likhwana hai).</li>
          <li>Render mein GOOGLE_SERVICE_ACCOUNT_JSON (poori key) aur GDRIVE_FOLDER_ID (folder ke URL ka aakhri hissa) daalo.</li>
        </ol>
        <p className="mt-2 text-ink-3">Poore steps: docs/DEPLOY.md, &quot;Google Drive jodna&quot;.</p>
      </div>
    );

  const last = d.last_sync;
  return (
    <div className="rounded-xl border border-line bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-4 px-5 py-4">
        <div className="text-[14px] text-ink-2">
          <p className="font-semibold text-ink">
            {d.connected ? (d.mode === "sample" ? "Sample folder juda hai (Google key nahi, test data)" : "Google Drive juda hai") : `Juda nahi: ${d.error || d.status}`}
          </p>
          {d.share_with && (
            <p className="mt-1">
              Folder isse share karo: <code className="rounded bg-paper px-1.5 py-0.5 text-[13px]">{d.share_with}</code>
            </p>
          )}
          <p className="mt-1 text-ink-3">
            {last
              ? `Aakhri sync ${timeAgo(last.at)}: ${last.docs?.error ? last.docs.error : `${last.docs?.files ?? 0} documents (${last.docs?.updated ?? 0} naye/badle)`}. Har ${d.sync_minutes} minute mein apne aap.`
              : "Abhi sync nahi hua."}
          </p>
          {last?.docs?.errors && last.docs.errors.length > 0 && <p className="mt-1 text-bad">{last.docs.errors.join("; ")}</p>}
        </div>
        <button className={btnGhost} disabled={busy || !d.connected} onClick={() => act(() => post("/api/drive/sync"))}>
          {busy ? "Sync ho raha hai..." : "Abhi sync karo"}
        </button>
      </div>

      <div className="border-t border-line px-5 py-4">
        <h3 className="text-[14px] font-semibold">Sheets jo SQL table banti hain</h3>
        {d.sheets.length === 0 ? (
          <p className="mt-1 text-[13.5px] text-ink-3">Abhi koi nahi. FMS sheet neeche se jodo, phir FMS Bot usse jawab dega.</p>
        ) : (
          <ul className="mt-2 divide-y divide-line">
            {d.sheets.map((s) => (
              <li key={s.table} className="flex items-start justify-between gap-3 py-2.5 text-[13.5px]">
                <div className="min-w-0 flex-1">
                  <code className="font-semibold">{s.table}</code>
                  <span className="text-ink-2">
                    {" "}
                    ← {s.spreadsheet ?? s.spreadsheet_id} / {s.tab}
                  </span>
                  <p className="text-ink-3">
                    {s.error ? <span className="text-bad">{s.error}</span> : `${s.rows ?? 0} rows, ${s.columns.length} columns, sync ${s.synced_at ? timeAgo(s.synced_at) : "-"}`}
                  </p>
                  {s.columns.length > 0 && (
                    <p className="mt-1 flex flex-wrap gap-1 text-[12px]">
                      {s.columns.map((c) => (
                        <code key={c.name} className="rounded bg-paper px-1.5 py-0.5 text-ink-2" title={`Sheet column: ${c.header}`}>
                          {c.name} <span className="text-ink-3">{c.type.toLowerCase()}</span>
                        </code>
                      ))}
                    </p>
                  )}
                </div>
                <button
                  className="flex-none text-[13px] font-medium text-bad hover:underline"
                  onClick={() => confirm(`${s.table} ka sync band karein? Table hat jaayegi, sheet nahi.`) && act(() => del(`/api/drive/sheets/${s.table}`))}
                >
                  Hatao
                </button>
              </li>
            ))}
          </ul>
        )}
        {d.connected && <AddSheet onAdd={(body) => act(() => post("/api/drive/sheets", body))} busy={busy} />}
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
      </div>
    </div>
  );
}

function AddSheet({ onAdd, busy }: { onAdd: (b: { spreadsheet_id: string; tab: string; name: string; header_row: number }) => void; busy: boolean }) {
  const [files, setFiles] = useState<DriveFile[]>([]);
  const [sheet, setSheet] = useState("");
  const [tabs, setTabs] = useState<{ tab: string; header: string[] }[]>([]);
  const [tab, setTab] = useState("");
  const [name, setName] = useState("");
  const [headerRow, setHeaderRow] = useState(1);

  useEffect(() => {
    api<{ files: DriveFile[] }>("/api/drive/files").then((r) => setFiles(r.files.filter((f) => f.type === "Google Sheet"))).catch(() => {});
  }, []);

  async function pick(id: string) {
    setSheet(id);
    setTabs([]);
    setTab("");
    if (!id) return;
    const file = files.find((f) => f.id === id);
    if (file) setName(file.name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 30) || "sheet");
    const info = await api<{ tabs: { tab: string; header: string[] }[] }>(`/api/drive/sheets/${id}`).catch(() => ({ tabs: [] }));
    setTabs(info.tabs);
    setTab(info.tabs[0]?.tab ?? "");
  }

  const header = tabs.find((t) => t.tab === tab)?.header ?? [];
  return (
    <form
      className="mt-4 grid gap-3 sm:grid-cols-[2fr_1fr_1fr_90px_auto] sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        onAdd({ spreadsheet_id: sheet, tab, name, header_row: headerRow });
      }}
    >
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Sheet
        <select className={inputCls} value={sheet} onChange={(e) => pick(e.target.value)} required>
          <option value="">Chuno...</option>
          {files.map((f) => (
            <option key={f.id} value={f.id}>
              {f.path}
            </option>
          ))}
        </select>
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Tab
        <select className={inputCls} value={tab} onChange={(e) => setTab(e.target.value)} required disabled={!tabs.length}>
          {tabs.map((t) => (
            <option key={t.tab} value={t.tab}>
              {t.tab}
            </option>
          ))}
        </select>
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Table naam
        <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required placeholder="fms" />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Header row
        <input className={inputCls} type="number" min={1} value={headerRow} onChange={(e) => setHeaderRow(Number(e.target.value) || 1)} />
      </label>
      <button type="submit" className={btnPrimary} disabled={busy || !sheet || !tab}>
        Sheet jodo
      </button>
      {header.length > 0 && (
        <p className="text-[12.5px] text-ink-3 sm:col-span-5">
          Is tab ki pehli row: {header.slice(0, 12).join(", ")}
          {header.length > 12 ? "..." : ""}. Agar headers kisi aur row mein hain to &quot;Header row&quot; badlo.
        </p>
      )}
    </form>
  );
}

function AddServer({ onAdded, onError }: { onAdded: () => void; onError: (m: string) => void }) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");

  return (
    <form
      className="grid gap-3 rounded-xl border border-line bg-surface p-5 sm:grid-cols-[1fr_2fr_1fr_auto] sm:items-end"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setResult("");
        onError("");
        try {
          const r = await post<{ status: string; error: string; tools: number }>("/api/mcp/servers", { name, url, token });
          setResult(r.status === "connected" ? `Jud gaya: ${r.tools} tools mile.` : `Save hua, par abhi juda nahi: ${r.error || r.status}`);
          setName("");
          setUrl("");
          setToken("");
          onAdded();
        } catch (err) {
          onError(msg(err));
        } finally {
          setBusy(false);
        }
      }}
    >
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Naam
        <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required placeholder="jaise Inventory app" />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        MCP URL
        <input className={inputCls} value={url} onChange={(e) => setUrl(e.target.value)} required placeholder="https://.../mcp" />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Token (agar chahiye)
        <input className={inputCls} type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
      </label>
      <button type="submit" className={btnPrimary} disabled={busy}>
        {busy ? "Jod raha hai..." : "Jodo"}
      </button>
      {result && <p className="text-[13px] text-ink-2 sm:col-span-4">{result}</p>}
    </form>
  );
}
