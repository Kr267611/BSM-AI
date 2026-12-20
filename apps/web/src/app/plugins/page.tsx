"use client";

import { useCallback, useEffect, useState } from "react";
import {
  BadgeCheck,
  Check,
  Copy,
  Download,
  FileSpreadsheet,
  Globe,
  Monitor,
  Plus,
  RefreshCw,
  Smartphone,
  X,
} from "lucide-react";
import { api, del, desktopVersion, getUserEmail, patch, phoneVersion, post, put, timeAgo } from "@/lib/api";
import { ConnectorLogo } from "@/components/ConnectorLogo";
import { Dialog } from "@/components/Dialog";
import { btnGhost, btnPrimary, ErrorNote, inputCls, Page, Pill, Section, Toggle } from "@/components/Page";
import { RowMenu } from "@/components/RowMenu";
import { can, useMe } from "@/lib/access";
import { buildRows, summary as lookSummary, type Action, type DriveSummary, type Plugin, type Row } from "@/lib/connectors";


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

const ACTION_LABEL: Record<Action, string> = {
  sync: "Sync now",
  add_sheet: "Add a sheet",
  turn_on: "Turn on",
  turn_off: "Turn off",
  retry: "Try again",
  details: "Details",
  remove: "Remove",
};

const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** The line under a connector's name: where it comes from and one fact. Its state is the pill beside it. */
function Line({ row }: { row: Row }) {
  return <span className="block truncate text-[13px] text-ink-3">{[row.source, row.fact].filter(Boolean).join(" · ")}</span>;
}

function StatePill({ row }: { row: Row }) {
  return <Pill tone={row.state.tone} label={row.state.label} check={row.state.label === "Connected"} />;
}

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [drive, setDrive] = useState<DriveStatus | null>(null);
  const [driveFailed, setDriveFailed] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [adding, setAdding] = useState(false);
  const [addingPc, setAddingPc] = useState(false);
  const [addingSheet, setAddingSheet] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const me = useMe();
  const admin = !!me?.admin;
  const view = can(me, "connectors");
  const edit = can(me, "connectors", "edit");

  const load = useCallback(() => {
    api<Plugin[]>("/api/plugins").then(setPlugins).catch((e) => setError(e.message));
    api<DriveStatus>("/api/drive")
      .then((d) => {
        setDrive(d);
        setDriveFailed(false);
      })
      .catch(() => setDriveFailed(true));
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

  async function syncNow() {
    setSyncing(true);
    try {
      await post("/api/drive/sync");
      setNotice({ ok: true, title: "Synced", text: "BSM AI now has the latest files and sheets from Google Drive." });
    } catch (e) {
      setNotice({ ok: false, title: "Sync failed", text: msg(e) });
    } finally {
      setSyncing(false);
      load();
    }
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
      setOpen(null);
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  function act(row: Row, a: Action) {
    const p = row.plugin;
    if (a === "details") setOpen(row.key);
    else if (a === "sync") syncNow();
    else if (a === "add_sheet") setAddingSheet(true);
    else if (p && (a === "turn_on" || a === "turn_off")) toggle(p, a === "turn_on");
    else if (p && a === "retry") retry(p);
    else if (p && a === "remove") remove(p);
  }

  const summary: DriveSummary | null = drive
    ? { mode: drive.mode, connected: drive.connected, files: drive.last_sync?.docs?.files ?? null, sheets: drive.sheets.length }
    : null;
  const { rows, later } = buildRows({
    plugins,
    drive: summary,
    driveFailed,
    access: { view, edit, admin, chrome: can(me, "chrome"), computer: can(me, "computer"), phone: can(me, "phone") },
    timeAgo,
    syncing,
  });
  const look = lookSummary(rows);
  // A row that is gone after a reload (removed, or access taken away) closes its details by itself.
  const current = open ? (rows.find((r) => r.key === open) ?? null) : null;

  return (
    <Page
      title="Connectors"
      intro="Connect your software and files. BSM AI reads them to answer you, and asks for your approval before it writes or sends anything."
      actions={
        edit && <div className="flex flex-wrap gap-2">
            <button className={`${btnGhost} inline-flex items-center gap-1.5`} onClick={() => setAddingPc(true)}>
              <Monitor size={16} /> Add office PC
            </button>
          <button className={`${btnPrimary} inline-flex items-center gap-1.5`} onClick={() => setAdding(true)}>
            <Plus size={16} /> Add connector
          </button>
        </div>
      }
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}

      {rows.length > 0 && (
        <div className="mb-3 px-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[15px] font-semibold">Your connectors</h2>
            <Pill tone={look.tone} label={look.pill} check={look.sentence === ""} />
          </div>
          {look.sentence && <p className="mt-1.5 text-[13.5px] text-ink-2">{look.sentence}</p>}
        </div>
      )}
      {rows.length > 0 && (
        <ul className="divide-y divide-line rounded-2xl border border-line bg-surface px-1.5 md:px-2">
          {rows.map((r) => (
            <li key={r.key} className="flex items-center gap-1 py-1">
              <button
                type="button"
                className="flex min-w-0 flex-1 items-center gap-3.5 rounded-xl px-2 py-2.5 text-left hover:bg-paper"
                onClick={() => setOpen(r.key)}
              >
                <ConnectorLogo logo={r.logo} />
                <span className="min-w-0 flex-1">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <span className="truncate text-[15px] font-semibold">{r.name}</span>
                    {r.verified && <BadgeCheck size={15} aria-hidden className="flex-none text-ink-3" />}
                  </span>
                  <Line row={r} />
                </span>
                <StatePill row={r} />
              </button>
              <RowMenu
                label={`More for ${r.name}`}
                items={r.actions.map((a) => ({ label: ACTION_LABEL[a], danger: a === "remove", onSelect: () => act(r, a) }))}
              />
            </li>
          ))}
        </ul>
      )}

      {later.length > 0 && (
        <Section title="Coming soon">
          <ul className="divide-y divide-line opacity-60">
            {later.map((r) => (
              <li key={r.key} title={r.description} className="flex items-center gap-3.5 px-2 py-2.5">
                <ConnectorLogo logo={r.logo} />
                <span className="min-w-0">
                  <span className="block truncate text-[15px] font-semibold">{r.name}</span>
                  <span className="block truncate text-[13px] text-ink-3">{r.description}</span>
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {current && (
        <Dialog
          title={current.name}
          wide={["sheets", "chrome", "computer", "phone"].includes(current.detail)}
          onClose={() => setOpen(null)}
        >
          <div className="mb-4 flex min-w-0 items-center gap-2.5">
            <StatePill row={current} />
            <span className="min-w-0 flex-1"><Line row={current} /></span>
          </div>
          {error && <div className="mb-4"><ErrorNote text={error} /></div>}
          {current.detail === "chrome" && <p className="mb-4 text-[14px] text-ink-2">BSM AI can open sites in your own Chrome, read them, click and type.</p>}
          {current.detail === "computer" && <p className="mb-4 text-[14px] text-ink-2">Each person connects their own PC. BSM AI can use a PC&apos;s screen only from its owner&apos;s chats.</p>}
          {current.detail === "drive" && (
            <DriveDetails
              drive={drive}
              failed={driveFailed}
              plugin={current.plugin}
              edit={edit}
              busy={syncing}
              onSync={syncNow}
              onToggle={(v) => current.plugin && toggle(current.plugin, v)}
            />
          )}
          {current.detail === "sheets" && (
            <SheetsDetails drive={drive} edit={edit} canAdd={current.actions.includes("add_sheet")} onAdd={() => setAddingSheet(true)} onChange={load} />
          )}
          {current.detail === "chrome" && (
            <ChromePanel plugin={current.plugin ?? undefined} admin={admin} onToggle={(v) => current.plugin && toggle(current.plugin, v)} />
          )}
          {current.detail === "computer" && (
            <ComputerPanel plugin={current.plugin ?? undefined} admin={admin} onToggle={(v) => current.plugin && toggle(current.plugin, v)} />
          )}
          {current.detail === "phone" && (
            <PhonePanel plugin={current.plugin ?? undefined} admin={admin} onToggle={(v) => current.plugin && toggle(current.plugin, v)} />
          )}
          {current.detail === "pc" && current.plugin?.pc && (
            <PcDetails plugin={current.plugin} edit={edit} onScreen={(v) => current.plugin && setScreen(current.plugin, v)} />
          )}
          {current.detail === "plain" && <p className="text-[14px] leading-relaxed text-ink-2">{current.description}</p>}
        </Dialog>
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
      {addingSheet && drive && (
        <AddSheetDialog
          taken={drive.sheets}
          onClose={() => setAddingSheet(false)}
          onDone={(n) => {
            setAddingSheet(false);
            setNotice(n);
            load();
          }}
        />
      )}
      {notice && <NoticeDialog notice={notice} onClose={() => setNotice(null)} />}
    </Page>
  );
}

/** Google Drive's details: how it is doing, Sync now, the on/off switch, and the setup steps while it is not set up. */
function DriveDetails({
  drive,
  failed,
  plugin,
  edit,
  busy,
  onSync,
  onToggle,
}: {
  drive: DriveStatus | null;
  failed: boolean;
  plugin: Plugin | null;
  edit: boolean;
  busy: boolean;
  onSync: () => void;
  onToggle: (v: boolean) => void;
}) {
  if (!drive) {
    return failed
      ? <ErrorNote text="Could not load Google Drive's status. Try again in a minute." />
      : <div className="h-[60px] animate-pulse rounded-xl bg-paper" />;
  }
  const off = drive.mode === "off";
  const files = drive.last_sync?.docs?.files;
  return (
    <div>
      <p className="text-[14px] leading-relaxed text-ink-2">
        {off
          ? "Not set up yet. Your IT person connects it once; the steps are below."
          : !drive.connected
            ? "Google Drive is not reachable right now. Try syncing again in a minute."
            : drive.mode === "sample"
              ? "Showing a sample folder for the demo. Real files appear once the company's Google account is connected."
              : `${files ?? 0} documents${drive.last_sync ? `, synced ${timeAgo(drive.last_sync.at)}` : ""}. Updates every ${drive.sync_minutes} minutes.`}
      </p>
      {!off && (edit || plugin) && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-paper px-3 py-2.5">
          {edit ? (
            <button className={`${btnGhost} inline-flex items-center gap-1.5`} disabled={busy || !drive.connected} onClick={onSync}>
              <RefreshCw size={14} className={busy ? "animate-spin" : ""} /> {busy ? "Syncing" : "Sync now"}
            </button>
          ) : <span />}
          {plugin && <Toggle on={!!plugin.enabled} onChange={onToggle} label="Use Google Drive" disabled={!edit} />}
        </div>
      )}
      {off && (
        <details className="mt-4 rounded-lg bg-paper px-4 py-3 text-[13.5px] text-ink-2">
          <summary className="cursor-pointer font-medium text-ink">How to connect (for your IT person)</summary>
          <ol className="mt-2 list-decimal space-y-1 pl-5 leading-relaxed">
            <li>In Google Cloud, create a service account with the Drive and Sheets APIs, and download its key.</li>
            <li>Make a &quot;BSM AI&quot; folder in Drive and share it with the service account&apos;s email.</li>
            <li>Add the key and the folder link to the server settings, as written in the setup guide.</li>
          </ol>
        </details>
      )}
    </div>
  );
}

/** Google Sheets' details: the sheets BSM AI reads, with Add a sheet (while Drive is on) and Remove. */
function SheetsDetails({ drive, edit, canAdd, onAdd, onChange }: { drive: DriveStatus | null; edit: boolean; canAdd: boolean; onAdd: () => void; onChange: () => void }) {
  const [error, setError] = useState("");
  async function removeSheet(s: SheetSync) {
    if (!confirm(`Stop using "${s.spreadsheet ?? s.tab}"? Your Google Sheet itself is not changed.`)) return;
    try {
      await del(`/api/drive/sheets/${s.table}`);
    } catch (e) {
      setError(msg(e));
    }
    onChange();
  }
  if (!drive || drive.mode === "off" || !drive.connected) {
    return <p className="text-[14px] text-ink-2">Sheets work once Google Drive is connected.</p>;
  }
  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[14px] font-semibold">Sheets BSM AI reads</h3>
        {canAdd && (
          <button className="inline-flex items-center gap-1 text-[13.5px] font-medium text-accent hover:underline" onClick={onAdd}>
            <Plus size={15} /> Add a sheet
          </button>
        )}
      </div>
      {drive.sheets.length === 0 ? (
        <p className="mt-1.5 text-[13.5px] text-ink-3">No sheets yet.{canAdd && " Add your FMS sheet and BSM AI will answer from it."}</p>
      ) : (
        <ul className="mt-2 divide-y divide-line">
          {drive.sheets.map((s) => (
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
              {edit && (
                <button aria-label={`Remove ${s.spreadsheet ?? s.tab}`} className="grid size-8 flex-none place-items-center rounded-md text-ink-3 hover:bg-paper hover:text-bad" onClick={() => removeSheet(s)}>
                  <X size={16} />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
    </div>
  );
}

/** An office PC's details: where it is connected from, and its Screen control switch. */
function PcDetails({ plugin, edit, onScreen }: { plugin: Plugin; edit: boolean; onScreen: (v: boolean) => void }) {
  const pc = plugin.pc;
  if (!pc) return null;
  return (
    <div>
      <p className="text-[14px] leading-relaxed text-ink-2">{plugin.description}</p>
      <p className="mt-1.5 text-[13px] text-ink-3">
        {pc.online
          ? `Connected from ${pc.pc_name || "the office PC"}.`
          : pc.last_seen
            ? `Last seen ${timeAgo(pc.last_seen)}. Start BSM Connector on that computer.`
            : "Not connected yet. Set up BSM Connector on that computer with its key."}
      </p>
      {edit && (
        <div className="mt-4 flex items-start justify-between gap-3 rounded-lg bg-paper px-3 py-2.5">
          <div className="min-w-0">
            <p className="text-[13.5px] font-medium">Screen control</p>
            <p className="text-[12.5px] leading-relaxed text-ink-3">
              {pc.screen_ready || !pc.online
                ? "BSM AI can look at this computer's screen and use its mouse and keyboard, after your approval in the chat."
                : "Turned off in this computer's config.toml. Add [screen] enabled = true there and restart BSM Connector."}
            </p>
          </div>
          <Toggle on={!!pc.screen_enabled} onChange={onScreen} label={`Screen control for ${plugin.name}`} />
        </div>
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
              An approval card (plan and sites) before every request, and a separate card before every Send, Submit, Pay, Delete or Save.
              Never fills in passwords, OTPs or card numbers. Banking and payment sites are blocked. Claude models only.
            </p>
            <p className="mt-1 text-[13px] text-ink-3">{on ? "On." : admin ? "Off: turn the switch on." : "Off: an admin needs to turn it on."}</p>
          </div>
        </div>
        {admin && <Toggle on={on} onChange={onToggle} label="Chrome control for everyone" />}
      </div>

      <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-[13.5px] leading-relaxed text-ink-2">
        <li>If an older BSM AI extension is installed, remove it in <code>chrome://extensions</code> first.</li>
        <li>
          <a className="inline-flex items-center gap-1 font-medium text-accent hover:underline" href="/bsm-ai-chrome.zip" download>
            <Download size={14} /> Download the extension
          </a>{" "}
          and unzip it into a folder.
        </li>
        <li>
          In Chrome open <code>chrome://extensions</code>, turn on <b>Developer mode</b>, and choose that folder with <b>Load unpacked</b>.
        </li>
        <li>
          Click the BSM AI icon in Chrome&apos;s toolbar, then <b>Connect this Chrome</b> at the top of the side panel. When it
          says &ldquo;Connected&rdquo;, you are ready.
        </li>
      </ol>

      {error && <div className="mt-3"><ErrorNote text={error} /></div>}

      {devices.length > 0 && (
        <ul className="mt-4 divide-y divide-line rounded-lg border border-line">
          {devices.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-[13.5px]">
              <div className="min-w-0">
                <p className="truncate font-medium">{d.name}</p>
                <p className="text-[12.5px] text-ink-3">
                  {d.online ? `Connected${d.browser ? ` (${d.browser})` : ""}` : d.last_seen ? `Offline, last seen ${timeAgo(d.last_seen)}` : "Not connected yet"}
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
            <Plus size={16} /> Make a key by hand
          </button>
        ) : (
          <p className="text-[13px] text-ink-3">Sign in with Google to connect Chrome (a password sign-in cannot connect it).</p>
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
      <Dialog title="Chrome key" onClose={onClose}>
        <p className="text-[13.5px] text-ink-2">This key is shown only now. Copy it, then in the extension&apos;s side panel click ⚙, paste it and click Save and connect.</p>
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-line bg-paper p-2.5">
          <code className="min-w-0 flex-1 break-all text-[12.5px]">{key}</code>
          <button
            className={`${btnGhost} inline-flex flex-none items-center gap-1.5`}
            onClick={() => navigator.clipboard.writeText(key).then(() => setCopied(true))}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <p className="mt-3 text-[13px] text-ink-3">Treat the key like a password. When the panel says &ldquo;Connected&rdquo;, you are ready.</p>
        <div className="mt-6 flex justify-end">
          <button className={btnPrimary} onClick={onClose}>
            Done
          </button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog title="Make a Chrome key" onClose={onClose}>
      <form onSubmit={submit}>
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          Name (which computer)
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} />
        </label>
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Creating..." : "Create key"}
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
  kind: "pc" | "phone";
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
        setDevices(d.filter((x) => x.user_email && x.kind !== "phone")); // company PCs have their own cards; phones their panel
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
    if (!confirm(`Remove ${d.name}? Its key stops working at once, and BSM AI can no longer reach that PC.`)) return;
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
              BSM AI can see your PC&apos;s screen and use its mouse and keyboard. Every request needs an approval card first,
              it stops the moment you move the mouse, and it never types passwords or OTPs. Claude models only.
            </p>
            <p className="mt-1 text-[13px] text-ink-3">{on ? "On." : admin ? "Off: turn the switch on." : "Off: an admin needs to turn it on."}</p>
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
          <Download size={16} /> Download the BSM AI app
        </a>
        <span className="text-[12.5px] text-ink-3">
          Windows{app ? `, version ${app.version}` : ""}. Install it and click &ldquo;Connect this PC&rdquo;: no key to copy.
        </span>
      </div>

      <details className="mt-4 text-[13.5px] text-ink-2">
        <summary className="cursor-pointer select-none hover:text-ink">Without the app (advanced)</summary>
      <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-[13.5px] leading-relaxed text-ink-2">
        <li>
          On your PC, install{" "}
          <a className="font-medium text-accent hover:underline" href="https://www.python.org/downloads/" target="_blank" rel="noopener">
            Python 3.11 or newer
          </a>{" "}
          (tick &ldquo;Add python.exe to PATH&rdquo;).
        </li>
        <li>
          <a className="inline-flex items-center gap-1 font-medium text-accent hover:underline" href="/bsm-pc-connector.zip" download>
            <Download size={14} /> Download the connector
          </a>{" "}
          and unzip it into a folder.
        </li>
        <li>Click <b>Connect my PC</b> and copy the key.</li>
        <li>Double-click <code>start-connector.bat</code>, paste the key (right-click) and press Enter.</li>
      </ol>
      <div className="mt-3">
        {google ? (
          <button className={`${btnGhost} inline-flex items-center gap-1.5`} onClick={() => setAdding(true)}>
            <Plus size={16} /> Connect my PC
          </button>
        ) : (
          <p className="text-[13px] text-ink-3">Sign in with Google to connect your PC (a password sign-in cannot connect it).</p>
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
                  {d.online ? `Connected${d.pc_name ? ` (${d.pc_name})` : ""}` : d.last_seen ? `Offline, last seen ${timeAgo(d.last_seen)}` : "Not connected yet"}
                  {d.online && !d.screen_ready ? ", screen control is off in the PC's config" : ""}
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

/** A person's own Android phone ("Phone control"): opening apps, chats and the call screen. */
function PhonePanel({ plugin, admin, onToggle }: { plugin?: Plugin; admin: boolean; onToggle: (on: boolean) => void }) {
  const [phones, setPhones] = useState<PcDevice[]>([]);
  const [error, setError] = useState("");
  const [app, setApp] = useState<{ version: string; url: string } | null>(null);

  useEffect(() => {
    phoneVersion().then(setApp).catch(() => setApp(null));
  }, []);

  const load = useCallback(() => {
    api<PcDevice[]>("/api/pc/devices")
      .then((d) => setPhones(d.filter((x) => x.kind === "phone")))
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  async function remove(d: PcDevice) {
    if (!confirm(`Remove ${d.name}? BSM AI can no longer reach that phone until it is connected again.`)) return;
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
            <Smartphone size={19} />
          </span>
          <div className="min-w-0">
            <h3 className="text-[15px] font-semibold">Phone control</h3>
            <p className="mt-1 text-[13.5px] leading-relaxed text-ink-2">
              BSM AI opens apps, chats and the call screen on your own Android phone, and with Screen on (and Accessibility
              on in the app) it can read the screen and tap and type for you. Sending, paying or calling asks you first
              (in Auto mode a WhatsApp message goes without asking). Claude models only.
            </p>
            <p className="mt-1 text-[13px] text-ink-3">{on ? "On." : admin ? "Off: turn the switch on." : "Off: an admin needs to turn it on."}</p>
          </div>
        </div>
        {admin && <Toggle on={on} onChange={onToggle} label="Phone control for everyone" />}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <a
          className={`${btnPrimary} inline-flex items-center gap-1.5`}
          href={app?.url ?? "#"}
          aria-disabled={!app}
          onClick={(e) => !app && e.preventDefault()}
        >
          <Download size={16} /> Get the Android app
        </a>
        <span className="text-[12.5px] text-ink-3">
          Android 8 or newer{app ? `, version ${app.version}` : ""}. Open this page on your phone to download it.
        </span>
      </div>
      <p className="mt-3 text-[13px] leading-relaxed text-ink-3">
        Install the app and tap &ldquo;Connect this phone&rdquo;: no key to copy. Android asks once to allow installing apps
        from your browser.
      </p>

      {error && <div className="mt-3"><ErrorNote text={error} /></div>}

      {phones.length > 0 && (
        <ul className="mt-4 divide-y divide-line rounded-lg border border-line">
          {phones.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5 text-[13.5px]">
              <div className="min-w-0">
                <p className="truncate font-medium">{d.name}</p>
                <p className="text-[12.5px] text-ink-3">
                  {d.online ? "Connected" : d.last_seen ? `Offline, last seen ${timeAgo(d.last_seen)}` : "Not connected yet"}
                  {d.online && !d.screen_ready ? ", Accessibility is off on the phone" : ""}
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
    </div>
  );
}

function firstName(email: string | null): string {
  const part = (email ?? "").split("@")[0].split(/[._-]/)[0];
  return part ? part[0].toUpperCase() + part.slice(1) : "";
}

function AddMyPcDialog({ on, onClose }: { on: boolean; onClose: () => void }) {
  const [name, setName] = useState(() => (firstName(getUserEmail()) ? `${firstName(getUserEmail())}'s PC` : "My PC"));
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
      <Dialog title="Your PC key" onClose={onClose}>
        <p className="text-[13.5px] text-ink-2">This key is shown only now. Copy it, then run <code>start-connector.bat</code> on the PC and paste it.</p>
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
          Treat the key like a password. When the PC connects, it shows &ldquo;Connected&rdquo; here.
          {on ? "" : " Computer control is off: it works in chat only after an admin turns it on."}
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
    <Dialog title="Connect my PC" onClose={onClose}>
      <form onSubmit={submit}>
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          PC name
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} />
        </label>
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Creating..." : "Create key"}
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
            <a className="font-medium text-accent hover:underline" href="/bsm-pc-connector.zip" download>Download the connector</a>{" "}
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
