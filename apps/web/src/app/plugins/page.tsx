"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Boxes,
  Building2,
  Check,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  Globe,
  HardDrive,
  Link2,
  Mail,
  MessageCircle,
  Monitor,
  Plug,
  Plus,
  RefreshCw,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import { api, del, desktopVersion, getUserEmail, patch, post, put, timeAgo } from "@/lib/api";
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
  /** An office PC running BSM Connector (apps/pc_connector). */
  pc: { online: boolean; last_seen: number | null; pc_name: string; screen_ready?: boolean; screen_enabled?: boolean } | null;
};

type SheetSync = {
  table: string;
  spreadsheet_id: string;
  tab: string;
  spreadsheet?: string;
  rows?: number;
  synced_at?: number;
  error?: string;
};

type DriveStatus = {
  connected: boolean;
  mode: "live" | "sample" | "off";
  status: string;
  error: string;
  share_with: string;
  sync_minutes: number;
  last_sync: { at: number; docs?: { files?: number; updated?: number; errors?: string[]; error?: string } } | null;
  sheets: SheetSync[];
};

type DriveFile = { id: string; name: string; type: string; path: string };

/** What the popup says after an action. */
type Notice = { ok: boolean; title: string; text: string };

const DRIVE_ID = "mcp_gdrive";
const CHROME_ID = "chrome";
const COMPUTER_ID = "computer";

const ICONS: Record<string, LucideIcon> = {
  warehouse: Boxes,
  docs: FileText,
  whatsapp: MessageCircle,
  email: Mail,
  database: Building2,
  file_export: FolderOpen,
  rest_api: Link2,
  n8n: Workflow,
};

/** Status chip: what a person needs to know, nothing about how it is wired. */
function status(p: Plugin): { label: string; cls: string } {
  if (p.pc) {
    if (!p.enabled) return { label: "Turned off", cls: "bg-paper text-ink-3" };
    return p.pc.online ? { label: "Online", cls: "bg-ok-soft text-ok" } : { label: "Offline", cls: "bg-attn-soft text-attn" };
  }
  if (p.mcp?.error || p.status === "error") return { label: "Not working", cls: "bg-bad-soft text-bad" };
  if (p.status === "demo") return { label: "Sample data", cls: "bg-attn-soft text-attn" };
  if (p.status === "connected") return p.enabled ? { label: "Connected", cls: "bg-ok-soft text-ok" } : { label: "Turned off", cls: "bg-paper text-ink-3" };
  return { label: "Not connected", cls: "bg-paper text-ink-3" };
}

const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [adding, setAdding] = useState(false);
  const [addingPc, setAddingPc] = useState(false);
  const [admin, setAdmin] = useState(false);

  useEffect(() => {
    api<{ admin?: boolean }>("/api/me")
      .then((m) => setAdmin(Boolean(m.admin)))
      .catch(() => setAdmin(false));
  }, []);

  const load = useCallback(() => {
    api<Plugin[]>("/api/plugins").then(setPlugins).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function toggle(p: Plugin, on: boolean) {
    setError("");
    try {
      await patch(`/api/plugins/${p.id}`, { enabled: on });
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  async function retry(p: Plugin) {
    try {
      const r = await post<{ status?: string; error?: string }>(`/api/plugins/${p.id}/reconnect`);
      setNotice(
        r?.error
          ? { ok: false, title: "Still not connected", text: r.error }
          : { ok: true, title: "Connected", text: `${p.name} is connected again.` },
      );
    } catch (e) {
      setNotice({ ok: false, title: "Still not connected", text: msg(e) });
    }
    load();
  }

  async function setScreen(p: Plugin, enabled: boolean) {
    if (enabled && !confirm(`Let BSM AI see and use the screen of ${p.name}? It asks for approval once per question, and only Claude models can do it.`)) return;
    try {
      await put(`/api/pc/devices/${p.id.slice(3)}/screen`, { enabled });
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  async function remove(p: Plugin) {
    const what = p.pc
      ? `Remove ${p.name}? Its key stops working at once, and BSM AI can no longer reach that computer.`
      : `Remove ${p.name}? BSM AI will stop using it.`;
    if (!confirm(what)) return;
    try {
      await del(p.pc ? `/api/pc/devices/${p.id.slice(3)}` : `/api/mcp/servers/${p.id.slice(4)}`);
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  const drive = plugins.find((p) => p.id === DRIVE_ID);
  const chrome = plugins.find((p) => p.id === CHROME_ID);
  const computer = plugins.find((p) => p.id === COMPUTER_ID);
  const usable = plugins.filter((p) => p.id !== DRIVE_ID && p.id !== CHROME_ID && p.id !== COMPUTER_ID && (p.status !== "not_connected" || p.mcp));
  const later = plugins.filter((p) => p.id !== DRIVE_ID && p.status === "not_connected" && !p.mcp);

  return (
    <Page
      title="Connectors"
      intro="Connect your software and files. BSM AI reads them to answer you, and asks for your approval before it writes or sends anything."
      actions={
        <div className="flex flex-wrap gap-2">
          {admin && (
            <button className={`${btnGhost} inline-flex items-center gap-1.5`} onClick={() => setAddingPc(true)}>
              <Monitor size={16} /> Add office PC
            </button>
          )}
          <button className={`${btnPrimary} inline-flex items-center gap-1.5`} onClick={() => setAdding(true)}>
            <Plus size={16} /> Add connector
          </button>
        </div>
      }
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}

      <Section title="Google Drive & Sheets">
        <DrivePanel plugin={drive} onToggle={(v) => drive && toggle(drive, v)} onNotice={setNotice} onChange={load} />
      </Section>

      <Section title="Chrome" note="BSM AI aapke apne Chrome mein site khol ke padh, click aur type kar sakta hai.">
        <ChromePanel plugin={chrome} admin={admin} onToggle={(v) => chrome && toggle(chrome, v)} />
      </Section>

      <Section title="Computer" note="Har staff apna PC jodta hai. BSM AI sirf usi ke chat se, usi ke PC ki screen chala sakta hai.">
        <ComputerPanel plugin={computer} admin={admin} onToggle={(v) => computer && toggle(computer, v)} />
      </Section>

      <Section title="Your connectors">
        <ul className="grid gap-3 md:grid-cols-2">
          {usable.map((p) => {
            const s = status(p);
            const Icon = p.pc ? Monitor : (ICONS[p.id] ?? Plug);
            const broken = !!p.mcp?.error || p.status === "error";
            const removable = (p.mcp && !p.mcp.builtin) || (p.pc && admin);
            return (
              <li key={p.id} className="flex gap-3.5 rounded-xl border border-line bg-surface p-4">
                <span className="grid size-10 flex-none place-items-center rounded-lg bg-paper text-ink-2">
                  <Icon size={19} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="truncate text-[15px] font-semibold">{p.name}</h3>
                      <span className={`mt-1 inline-block rounded-full px-2.5 py-0.5 text-[12px] font-medium ${s.cls}`}>{s.label}</span>
                    </div>
                    {!broken && p.status !== "not_connected" && (
                      <Toggle on={!!p.enabled} onChange={(v) => toggle(p, v)} label={`Use ${p.name}`} />
                    )}
                  </div>
                  <p className="mt-2 text-[13.5px] leading-relaxed text-ink-2">{p.description}</p>
                  {p.pc && (
                    <p className="mt-1.5 text-[13px] text-ink-3">
                      {p.pc.online
                        ? `Connected from ${p.pc.pc_name || "the office PC"}.`
                        : p.pc.last_seen
                          ? `Last seen ${timeAgo(p.pc.last_seen)}. Start BSM Connector on that computer.`
                          : "Not connected yet. Set up BSM Connector on that computer with its key."}
                    </p>
                  )}
                  {p.pc && admin && (
                    <div className="mt-3 flex items-start justify-between gap-3 rounded-lg bg-paper px-3 py-2.5">
                      <div className="min-w-0">
                        <p className="text-[13.5px] font-medium">Screen control</p>
                        <p className="text-[12.5px] leading-relaxed text-ink-3">
                          {p.pc.screen_ready || !p.pc.online
                            ? "BSM AI can look at this computer's screen and use its mouse and keyboard, after your approval in the chat."
                            : "Turned off in this computer's config.toml. Add [screen] enabled = true there and restart BSM Connector."}
                        </p>
                      </div>
                      <Toggle on={!!p.pc.screen_enabled} onChange={(v) => setScreen(p, v)} label={`Screen control for ${p.name}`} />
                    </div>
                  )}
                  {(broken || removable) && (
                    <div className="mt-3 flex gap-2">
                      {broken && (
                        <button className={`${btnGhost} inline-flex items-center gap-1.5`} onClick={() => retry(p)}>
                          <RefreshCw size={14} /> Try again
                        </button>
                      )}
                      {removable && (
                        <button aria-label={`Remove ${p.name}`} className="px-2 text-[13px] font-medium text-ink-3 hover:text-bad" onClick={() => remove(p)}>
                          Remove
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </Section>

      {later.length > 0 && (
        <Section title="Coming soon">
          <ul className="flex flex-wrap gap-2">
            {later.map((p) => {
              const Icon = ICONS[p.id] ?? Plug;
              return (
                <li key={p.id} title={p.description} className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3.5 py-1.5 text-[13.5px] text-ink-2">
                  <Icon size={15} className="text-ink-3" /> {p.name}
                </li>
              );
            })}
          </ul>
        </Section>
      )}

      {adding && (
        <AddConnectorDialog
          onClose={() => setAdding(false)}
          onDone={(n) => {
            setAdding(false);
            setNotice(n);
            load();
          }}
        />
      )}
      {addingPc && (
        <AddPcDialog
          onClose={() => {
            setAddingPc(false);
            load();
          }}
        />
      )}
      {notice && <NoticeDialog notice={notice} onClose={() => setNotice(null)} />}
    </Page>
  );
}

/* ---------------------------------------------------------------------------------------------- */

function DrivePanel({
  plugin,
  onToggle,
  onNotice,
  onChange,
}: {
  plugin?: Plugin;
  onToggle: (v: boolean) => void;
  onNotice: (n: Notice) => void;
  onChange: () => void;
}) {
  const [d, setD] = useState<DriveStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<DriveStatus>("/api/drive").then(setD).catch((e) => setError(msg(e)));
  }, []);
  useEffect(load, [load]);

  async function syncNow() {
    setBusy(true);
    try {
      await post("/api/drive/sync");
      onNotice({ ok: true, title: "Synced", text: "BSM AI now has the latest files and sheets from Google Drive." });
    } catch (e) {
      onNotice({ ok: false, title: "Sync failed", text: msg(e) });
    } finally {
      setBusy(false);
      load();
      onChange();
    }
  }

  async function removeSheet(s: SheetSync) {
    if (!confirm(`Stop using "${s.spreadsheet ?? s.tab}"? Your Google Sheet itself is not changed.`)) return;
    try {
      await del(`/api/drive/sheets/${s.table}`);
    } catch (e) {
      setError(msg(e));
    }
    load();
  }

  if (!d) return error ? <ErrorNote text={error} /> : <div className="h-[92px] animate-pulse rounded-xl border border-line bg-surface" />;

  const off = d.mode === "off";
  const sample = d.mode === "sample";
  const chip = off || !d.connected
    ? { label: "Not connected", cls: "bg-paper text-ink-3" }
    : sample
      ? { label: "Sample data", cls: "bg-attn-soft text-attn" }
      : { label: "Connected", cls: "bg-ok-soft text-ok" };
  const files = d.last_sync?.docs?.files;

  return (
    <div className="rounded-xl border border-line bg-surface">
      <div className="flex flex-wrap items-start gap-3.5 p-4 md:p-5">
        <span className="grid size-10 flex-none place-items-center rounded-lg bg-paper text-ink-2">
          <HardDrive size={19} />
        </span>
        <div className="min-w-0 flex-1 basis-[220px]">
          <div className="flex flex-wrap items-center gap-2.5">
            <h3 className="text-[15px] font-semibold">Google Drive</h3>
            <span className={`rounded-full px-2.5 py-0.5 text-[12px] font-medium ${chip.cls}`}>{chip.label}</span>
          </div>
          <p className="mt-1.5 text-[13.5px] text-ink-2">
            {off
              ? "Not set up yet. Your IT person connects it once; the steps are below."
              : !d.connected
                ? "Google Drive is not reachable right now. Try syncing again in a minute."
                : sample
                  ? "Showing a sample folder for the demo. Real files appear once the company's Google account is connected."
                  : `${files ?? 0} documents${d.last_sync ? `, synced ${timeAgo(d.last_sync.at)}` : ""}. Updates every ${d.sync_minutes} minutes.`}
          </p>
        </div>
        <div className="ml-[54px] flex items-center gap-3 md:ml-0">
          {!off && (
            <button className={`${btnGhost} inline-flex items-center gap-1.5`} disabled={busy || !d.connected} onClick={syncNow}>
              <RefreshCw size={14} className={busy ? "animate-spin" : ""} /> {busy ? "Syncing" : "Sync now"}
            </button>
          )}
          {plugin && !off && <Toggle on={!!plugin.enabled} onChange={onToggle} label="Use Google Drive" />}
        </div>
      </div>

      {off && (
        <details className="border-t border-line px-5 py-3.5 text-[13.5px] text-ink-2">
          <summary className="cursor-pointer font-medium text-ink">How to connect (for your IT person)</summary>
          <ol className="mt-2 list-decimal space-y-1 pl-5 leading-relaxed">
            <li>In Google Cloud, create a service account with the Drive and Sheets APIs, and download its key.</li>
            <li>Make a &quot;BSM AI&quot; folder in Drive and share it with the service account&apos;s email.</li>
            <li>Add the key and the folder link to the server settings, as written in the setup guide.</li>
          </ol>
        </details>
      )}

      {!off && d.connected && (
        <div className="border-t border-line p-4 md:px-5">
          <div className="flex items-center justify-between gap-3">
            <h4 className="text-[14px] font-semibold">Sheets BSM AI reads</h4>
            <button className="inline-flex items-center gap-1 text-[13.5px] font-medium text-indigo hover:underline" onClick={() => setAdding(true)}>
              <Plus size={15} /> Add a sheet
            </button>
          </div>
          {d.sheets.length === 0 ? (
            <p className="mt-1.5 text-[13.5px] text-ink-3">No sheets yet. Add your FMS sheet and BSM AI will answer from it.</p>
          ) : (
            <ul className="mt-2 divide-y divide-line">
              {d.sheets.map((s) => (
                <li key={s.table} className="flex items-center gap-3 py-2.5">
                  <FileSpreadsheet size={17} className="flex-none text-ok" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px] font-medium">
                      {s.spreadsheet ?? "Google Sheet"}
                      {s.tab && <span className="font-normal text-ink-3"> · {s.tab}</span>}
                    </p>
                    <p className={`text-[12.5px] ${s.error ? "text-bad" : "text-ink-3"}`}>
                      {s.error ? "Could not read this sheet. Check that it is still shared with BSM AI." : `${s.rows ?? 0} rows, updated ${s.synced_at ? timeAgo(s.synced_at) : "-"}`}
                    </p>
                  </div>
                  <button aria-label={`Remove ${s.spreadsheet ?? s.tab}`} className="grid size-8 flex-none place-items-center rounded-md text-ink-3 hover:bg-paper hover:text-bad" onClick={() => removeSheet(s)}>
                    <X size={16} />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        </div>
      )}

      {adding && (
        <AddSheetDialog
          taken={d.sheets}
          onClose={() => setAdding(false)}
          onDone={(n) => {
            setAdding(false);
            onNotice(n);
            load();
            onChange();
          }}
        />
      )}
    </div>
  );
}

/** A short, unique internal name for a sheet. People never see it. */
function tableFor(id: string, name: string, tab: string, taken: SheetSync[]) {
  const again = taken.find((s) => s.spreadsheet_id === id && s.tab === tab);
  if (again) return again.table;
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 26) || "sheet";
  const used = (n: string) => taken.find((s) => s.table === n || s.table === `sheet_${n}`);
  const same = used(base);
  if (!same || same.tab === tab) return base;
  for (let i = 2; ; i++) if (!used(`${base}_${i}`)) return `${base}_${i}`;
}

function AddSheetDialog({ taken, onClose, onDone }: { taken: SheetSync[]; onClose: () => void; onDone: (n: Notice) => void }) {
  const [files, setFiles] = useState<DriveFile[] | null>(null);
  const [sheet, setSheet] = useState("");
  const [tabs, setTabs] = useState<{ tab: string; header: string[] }[]>([]);
  const [tab, setTab] = useState("");
  const [headerRow, setHeaderRow] = useState(1);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ files: DriveFile[] }>("/api/drive/files")
      .then((r) => setFiles(r.files.filter((f) => f.type === "Google Sheet")))
      .catch(() => setFiles([]));
  }, []);

  async function pick(id: string) {
    setSheet(id);
    setTabs([]);
    setTab("");
    if (!id) return;
    const info = await api<{ tabs: { tab: string; header: string[] }[] }>(`/api/drive/sheets/${id}`).catch(() => ({ tabs: [] }));
    setTabs(info.tabs);
    setTab(info.tabs[0]?.tab ?? "");
  }

  const file = files?.find((f) => f.id === sheet);
  const header = tabs.find((t) => t.tab === tab)?.header ?? [];

  async function submit() {
    if (!file) return;
    setBusy(true);
    try {
      const r = await post<{ rows?: number; error?: string }>("/api/drive/sheets", {
        spreadsheet_id: sheet,
        tab,
        name: tableFor(sheet, file.name, tab, taken),
        header_row: headerRow,
      });
      onDone(
        r.error
          ? { ok: false, title: "Could not read the sheet", text: r.error }
          : { ok: true, title: "Sheet connected", text: `BSM AI can now answer from "${file.name}" (${r.rows ?? 0} rows).` },
      );
    } catch (e) {
      onDone({ ok: false, title: "Could not add the sheet", text: msg(e) });
    }
  }

  return (
    <Dialog title="Add a sheet" onClose={onClose}>
      <p className="text-[13.5px] text-ink-2">Pick a Google Sheet from the shared &quot;BSM AI&quot; folder.</p>
      <label className="mt-4 grid gap-1.5 text-[13px] font-medium text-ink-2">
        Sheet
        <select className={inputCls} value={sheet} onChange={(e) => pick(e.target.value)} disabled={!files}>
          <option value="">{files === null ? "Loading..." : files.length ? "Choose a sheet" : "No sheets in the folder"}</option>
          {files?.map((f) => (
            <option key={f.id} value={f.id}>
              {f.path}
            </option>
          ))}
        </select>
      </label>
      {tabs.length > 1 && (
        <label className="mt-3 grid gap-1.5 text-[13px] font-medium text-ink-2">
          Tab
          <select className={inputCls} value={tab} onChange={(e) => setTab(e.target.value)}>
            {tabs.map((t) => (
              <option key={t.tab} value={t.tab}>
                {t.tab}
              </option>
            ))}
          </select>
        </label>
      )}
      {header.length > 0 && (
        <details className="mt-3 text-[13px] text-ink-3">
          <summary className="cursor-pointer">Headings not on the first row?</summary>
          <p className="mt-2">First row reads: {header.slice(0, 8).join(", ")}{header.length > 8 ? "..." : ""}</p>
          <label className="mt-2 flex items-center gap-2 text-ink-2">
            Headings are on row
            <input className={`${inputCls} w-20`} type="number" min={1} value={headerRow} onChange={(e) => setHeaderRow(Number(e.target.value) || 1)} />
          </label>
        </details>
      )}
      <div className="mt-6 flex justify-end gap-2">
        <button className={btnGhost} onClick={onClose}>
          Cancel
        </button>
        <button className={btnPrimary} disabled={busy || !sheet || !tab} onClick={submit}>
          {busy ? "Connecting..." : "Connect sheet"}
        </button>
      </div>
    </Dialog>
  );
}

function AddConnectorDialog({ onClose, onDone }: { onClose: () => void; onDone: (n: Notice) => void }) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await post<{ status: string; error: string; tools: number }>("/api/mcp/servers", { name, url, token });
      onDone(
        r.status === "connected"
          ? { ok: true, title: "Connected", text: `${name} is connected. BSM AI found ${r.tools} thing${r.tools === 1 ? "" : "s"} it can do there.` }
          : { ok: false, title: "Saved, but not connected yet", text: r.error || "The software did not answer. Check the link, then tap Try again on its card." },
      );
    } catch (err) {
      onDone({ ok: false, title: "Could not connect", text: msg(err) });
    }
  }

  return (
    <Dialog title="Add connector" onClose={onClose}>
      <form onSubmit={submit}>
        <p className="text-[13.5px] text-ink-2">Connect your own software, such as FMS, payments or visitor management. Your IT person gives you the link.</p>
        <label className="mt-4 grid gap-1.5 text-[13px] font-medium text-ink-2">
          Name
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required placeholder="e.g. Inventory app" />
        </label>
        <label className="mt-3 grid gap-1.5 text-[13px] font-medium text-ink-2">
          Connection link
          <input className={inputCls} value={url} onChange={(e) => setUrl(e.target.value)} required type="url" placeholder="https://..." />
        </label>
        <label className="mt-3 grid gap-1.5 text-[13px] font-medium text-ink-2">
          <span>
            Access key <span className="font-normal text-ink-3">(only if the software needs one)</span>
          </span>
          <input className={inputCls} type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
        </label>
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Connecting..." : "Connect"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/* ---------------------------------------------------------------------------------------------- */

/** Pair an office PC: name it, then show its key once with the setup steps. */
type ChromeDevice = { id: string; name: string; user_email: string; online: boolean; browser: string; last_seen: number | null };

function ChromePanel({ plugin, admin, onToggle }: { plugin?: Plugin; admin: boolean; onToggle: (on: boolean) => void }) {
  const [devices, setDevices] = useState<ChromeDevice[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [google, setGoogle] = useState(false);

  const load = useCallback(() => {
    api<ChromeDevice[]>("/api/chrome/devices")
      .then((d) => {
        setDevices(d);
        setGoogle(!!getUserEmail());
      })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  async function remove(d: ChromeDevice) {
    if (!confirm(`Remove ${d.name}? Its key stops working at once.`)) return;
    try {
      await del(`/api/chrome/devices/${d.id}`);
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  const on = !!plugin?.enabled;
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex gap-3.5">
          <span className="grid size-10 flex-none place-items-center rounded-lg bg-paper text-ink-2">
            <Globe size={19} />
          </span>
          <div className="min-w-0">
            <h3 className="text-[15px] font-semibold">Chrome control</h3>
            <p className="mt-1 text-[13.5px] leading-relaxed text-ink-2">
              Har sawaal pe pehle approval card (plan aur sites), aur har Send, Submit, Pay, Delete ya Save se pehle alag card.
              Password, OTP aur card number kabhi nahi bharta. Bank aur payment sites band. Sirf Claude models.
            </p>
            <p className="mt-1 text-[13px] text-ink-3">{on ? "Chalu hai." : admin ? "Band hai: switch on karo." : "Band hai: admin on karega."}</p>
          </div>
        </div>
        {admin && <Toggle on={on} onChange={onToggle} label="Chrome control for everyone" />}
      </div>

      <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-[13.5px] leading-relaxed text-ink-2">
        <li>
          <a className="inline-flex items-center gap-1 font-medium text-indigo hover:underline" href="/bsm-ai-chrome.zip" download>
            <Download size={14} /> Extension download karo
          </a>{" "}
          aur zip ko ek folder mein kholo.
        </li>
        <li>
          Chrome mein <code>chrome://extensions</code> kholo, <b>Developer mode</b> on karo, <b>Load unpacked</b> se wo folder chuno.
        </li>
        <li><b>Chrome jodo</b> dabao, key copy karke extension ke popup mein paste karo.</li>
      </ol>

      {error && <div className="mt-3"><ErrorNote text={error} /></div>}

      {devices.length > 0 && (
        <ul className="mt-4 divide-y divide-line rounded-lg border border-line">
          {devices.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-[13.5px]">
              <div className="min-w-0">
                <p className="truncate font-medium">{d.name}</p>
                <p className="text-[12.5px] text-ink-3">
                  {d.online ? `Juda hua${d.browser ? ` (${d.browser})` : ""}` : d.last_seen ? `Offline, aakhri baar ${timeAgo(d.last_seen)}` : "Abhi tak juda nahi"}
                  {admin && d.user_email ? `, ${d.user_email}` : ""}
                </p>
              </div>
              <button aria-label={`Remove ${d.name}`} className="px-2 text-[13px] font-medium text-ink-3 hover:text-bad" onClick={() => remove(d)}>
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4">
        {google ? (
          <button className={`${btnPrimary} inline-flex items-center gap-1.5`} onClick={() => setAdding(true)}>
            <Plus size={16} /> Chrome jodo
          </button>
        ) : (
          <p className="text-[13px] text-ink-3">Chrome jodne ke liye Google se login karo (password login se nahi judta).</p>
        )}
      </div>
      {adding && <AddChromeDialog onClose={() => { setAdding(false); load(); }} />}
    </div>
  );
}

function AddChromeDialog({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("Office Chrome");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [key, setKey] = useState("");
  const [copied, setCopied] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await post<{ id: string; name: string; key: string }>("/api/chrome/devices", { name });
      setKey(r.key);
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  if (key) {
    return (
      <Dialog title="Chrome ki key" onClose={onClose}>
        <p className="text-[13.5px] text-ink-2">Ye key sirf abhi dikhegi. Copy karke extension ke popup mein paste karo, phir Save dabao.</p>
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-line bg-paper p-2.5">
          <code className="min-w-0 flex-1 break-all text-[12.5px]">{key}</code>
          <button
            className={`${btnGhost} inline-flex flex-none items-center gap-1.5`}
            onClick={() => navigator.clipboard.writeText(key).then(() => setCopied(true))}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <p className="mt-3 text-[13px] text-ink-3">Key ko password ki tarah rakho. Popup mein &ldquo;Juda hua&rdquo; dikhe to tayyar.</p>
        <div className="mt-6 flex justify-end">
          <button className={btnPrimary} onClick={onClose}>
            Done
          </button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog title="Chrome jodo" onClose={onClose}>
      <form onSubmit={submit}>
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          Naam (kaunsa computer)
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} />
        </label>
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Ban rahi hai..." : "Key banao"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/** A person's own PC ("Computer control"); an admin also sees everyone's, with the owner. */
type PcDevice = {
  id: string;
  name: string;
  user_email: string | null;
  online: boolean;
  pc_name: string;
  last_seen: number | null;
  screen_ready: boolean;
  screen_enabled: boolean;
};

function ComputerPanel({ plugin, admin, onToggle }: { plugin?: Plugin; admin: boolean; onToggle: (on: boolean) => void }) {
  const [devices, setDevices] = useState<PcDevice[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [google, setGoogle] = useState(false);
  const [app, setApp] = useState<{ version: string; url: string } | null>(null);

  useEffect(() => {
    desktopVersion().then(setApp).catch(() => setApp(null));
  }, []);

  const load = useCallback(() => {
    api<PcDevice[]>("/api/pc/devices")
      .then((d) => {
        setDevices(d.filter((x) => x.user_email)); // company PCs have their own cards below
        setGoogle(!!getUserEmail());
      })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  async function remove(d: PcDevice) {
    if (!confirm(`${d.name} hatana hai? Uski key turant band ho jaayegi aur BSM AI us PC tak nahi pahunchega.`)) return;
    try {
      await del(`/api/pc/devices/${d.id}`);
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  async function setScreen(d: PcDevice, enabled: boolean) {
    try {
      await put(`/api/pc/devices/${d.id}/screen`, { enabled });
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  const on = !!plugin?.enabled;
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex gap-3.5">
          <span className="grid size-10 flex-none place-items-center rounded-lg bg-paper text-ink-2">
            <Monitor size={19} />
          </span>
          <div className="min-w-0">
            <h3 className="text-[15px] font-semibold">Computer control</h3>
            <p className="mt-1 text-[13.5px] leading-relaxed text-ink-2">
              BSM AI aapke PC ki screen dekh ke mouse aur keyboard chala sakta hai. Har sawaal pe pehle approval card aata hai,
              mouse hilate hi ruk jaata hai, aur password ya OTP kabhi type nahi karta. Sirf Claude models.
            </p>
            <p className="mt-1 text-[13px] text-ink-3">{on ? "Chalu hai." : admin ? "Band hai: switch on karo." : "Band hai: admin on karega."}</p>
          </div>
        </div>
        {admin && <Toggle on={on} onChange={onToggle} label="Computer control for everyone" />}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <a
          className={`${btnPrimary} inline-flex items-center gap-1.5`}
          href={app?.url ?? "#"}
          aria-disabled={!app}
          onClick={(e) => !app && e.preventDefault()}
        >
          <Download size={16} /> BSM AI app download karo
        </a>
        <span className="text-[12.5px] text-ink-3">
          Windows{app ? `, version ${app.version}` : ""}. Install karke &ldquo;Is PC ko jodo&rdquo; dabao: key copy nahi karni padti.
        </span>
      </div>

      <details className="mt-4 text-[13.5px] text-ink-2">
        <summary className="cursor-pointer select-none hover:text-ink">Bina app ke (advanced)</summary>
      <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-[13.5px] leading-relaxed text-ink-2">
        <li>
          Apne PC pe{" "}
          <a className="font-medium text-indigo hover:underline" href="https://www.python.org/downloads/" target="_blank" rel="noopener">
            Python 3.11 ya naya
          </a>{" "}
          install karo (&ldquo;Add python.exe to PATH&rdquo; tick karo).
        </li>
        <li>
          <a className="inline-flex items-center gap-1 font-medium text-indigo hover:underline" href="/bsm-pc-connector.zip" download>
            <Download size={14} /> Connector download karo
          </a>{" "}
          aur zip ko ek folder mein kholo.
        </li>
        <li><b>Mera PC jodo</b> dabao aur key copy karo.</li>
        <li><code>start-connector.bat</code> pe double-click karo, key paste karo (right-click) aur Enter dabao.</li>
      </ol>
      <div className="mt-3">
        {google ? (
          <button className={`${btnGhost} inline-flex items-center gap-1.5`} onClick={() => setAdding(true)}>
            <Plus size={16} /> Mera PC jodo
          </button>
        ) : (
          <p className="text-[13px] text-ink-3">Apna PC jodne ke liye Google se login karo (password login se nahi judta).</p>
        )}
      </div>
      </details>

      {error && <div className="mt-3"><ErrorNote text={error} /></div>}

      {devices.length > 0 && (
        <ul className="mt-4 divide-y divide-line rounded-lg border border-line">
          {devices.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5 text-[13.5px]">
              <div className="min-w-0">
                <p className="truncate font-medium">{d.name}</p>
                <p className="text-[12.5px] text-ink-3">
                  {d.online ? `Juda hua${d.pc_name ? ` (${d.pc_name})` : ""}` : d.last_seen ? `Offline, aakhri baar ${timeAgo(d.last_seen)}` : "Abhi tak juda nahi"}
                  {d.online && !d.screen_ready ? ", screen control PC ki config mein band" : ""}
                  {admin && d.user_email ? `, ${d.user_email}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[12.5px] text-ink-3">Screen</span>
                <Toggle on={d.screen_enabled} onChange={(v) => setScreen(d, v)} label={`Screen control for ${d.name}`} />
                <button aria-label={`Remove ${d.name}`} className="px-2 text-[13px] font-medium text-ink-3 hover:text-bad" onClick={() => remove(d)}>
                  Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {adding && <AddMyPcDialog on={on} onClose={() => { setAdding(false); load(); }} />}
    </div>
  );
}

function firstName(email: string | null): string {
  const part = (email ?? "").split("@")[0].split(/[._-]/)[0];
  return part ? part[0].toUpperCase() + part.slice(1) : "";
}

function AddMyPcDialog({ on, onClose }: { on: boolean; onClose: () => void }) {
  const [name, setName] = useState(() => (firstName(getUserEmail()) ? `${firstName(getUserEmail())} ka PC` : "Mera PC"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [key, setKey] = useState("");
  const [copied, setCopied] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await post<{ id: string; name: string; key: string }>("/api/pc/mine", { name });
      setKey(r.key);
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  if (key) {
    return (
      <Dialog title="Aapke PC ki key" onClose={onClose}>
        <p className="text-[13.5px] text-ink-2">Ye key sirf abhi dikhegi. Copy kar lo, phir PC pe <code>start-connector.bat</code> chala ke paste karo.</p>
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-line bg-paper p-2.5">
          <code className="min-w-0 flex-1 break-all text-[12.5px]">{key}</code>
          <button
            className={`${btnGhost} inline-flex flex-none items-center gap-1.5`}
            onClick={() => navigator.clipboard.writeText(key).then(() => setCopied(true))}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <p className="mt-3 text-[13px] text-ink-3">
          Key ko password ki tarah rakho. PC juda to yahan &ldquo;Juda hua&rdquo; dikhega.
          {on ? "" : " Computer control abhi band hai: admin ke on karne ke baad hi chat mein kaam karega."}
        </p>
        <div className="mt-6 flex justify-end">
          <button className={btnPrimary} onClick={onClose}>
            Done
          </button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog title="Mera PC jodo" onClose={onClose}>
      <form onSubmit={submit}>
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          PC ka naam
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} />
        </label>
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Ban rahi hai..." : "Key banao"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function AddPcDialog({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [key, setKey] = useState("");
  const [copied, setCopied] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await post<{ id: string; name: string; key: string }>("/api/pc/devices", { name });
      setKey(r.key);
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  if (key) {
    return (
      <Dialog title="Office PC added" onClose={onClose}>
        <p className="text-[13.5px] text-ink-2">This is the key for {name}. It is shown only now: copy it before you close this window.</p>
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-line bg-paper p-2.5">
          <code className="min-w-0 flex-1 break-all text-[12.5px]">{key}</code>
          <button
            className={`${btnGhost} inline-flex flex-none items-center gap-1.5`}
            onClick={() => navigator.clipboard.writeText(key).then(() => setCopied(true))}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-[13.5px] leading-relaxed text-ink-2">
          <li>
            <a className="font-medium text-indigo hover:underline" href="/bsm-pc-connector.zip" download>Download the connector</a>{" "}
            and unzip it on that computer. It needs Python 3.11 or newer.
          </li>
          <li>Copy <code>config.example.toml</code> to <code>config.toml</code>. Paste this key, and list the folders BSM AI may read.</li>
          <li>Double-click <code>start-connector.bat</code>. This page shows the PC as Online when it connects.</li>
        </ol>
        <p className="mt-3 text-[13px] text-ink-3">Office PC files go only to Claude models. Treat the key like a password.</p>
        <div className="mt-6 flex justify-end">
          <button className={btnPrimary} onClick={onClose}>
            Done
          </button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog title="Add office PC" onClose={onClose}>
      <form onSubmit={submit}>
        <p className="text-[13.5px] text-ink-2">
          Let BSM AI read chosen folders on an office computer. You pick the folders on that computer; nothing else is reachable.
        </p>
        <label className="mt-4 grid gap-1.5 text-[13px] font-medium text-ink-2">
          Name
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} placeholder="e.g. Accounts PC" />
        </label>
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Adding..." : "Get key"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/* ---------------------------------------------------------------------------------------------- */

function NoticeDialog({ notice, onClose }: { notice: Notice; onClose: () => void }) {
  return (
    <Dialog onClose={onClose} label={notice.title} compact>
      <div className="flex flex-col items-center text-center">
        <span className={`bsm-pop grid size-14 place-items-center rounded-full ${notice.ok ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`}>
          {notice.ok ? <Check size={28} strokeWidth={2.5} /> : <X size={28} strokeWidth={2.5} />}
        </span>
        <h2 className="mt-4 text-[19px] font-semibold">{notice.title}</h2>
        <p className="mt-1.5 text-[14px] leading-relaxed text-ink-2">{notice.text}</p>
        <button className={`${btnPrimary} mt-6 w-full`} onClick={onClose}>
          Done
        </button>
      </div>
    </Dialog>
  );
}

/** Centred popup on desktop, bottom sheet on phones. Esc or a tap outside closes it. */
function Dialog({ title, label, onClose, compact, children }: { title?: string; label?: string; onClose: () => void; compact?: boolean; children: React.ReactNode }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 md:items-center md:p-6"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title ?? label}
        className={`bsm-rise max-h-[90dvh] w-full overflow-y-auto rounded-t-2xl border border-line bg-surface p-5 pb-[max(20px,env(safe-area-inset-bottom))] shadow-[0_24px_60px_rgba(0,0,0,0.5)] md:rounded-2xl md:p-6 ${compact ? "md:max-w-[380px]" : "md:max-w-[460px]"}`}
      >
        {title && (
          <div className="mb-1 flex items-center justify-between gap-3">
            <h2 className="text-[18px] font-semibold">{title}</h2>
            <button aria-label="Close" className="grid size-8 place-items-center rounded-md text-ink-3 hover:bg-paper hover:text-ink" onClick={onClose}>
              <X size={18} />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
