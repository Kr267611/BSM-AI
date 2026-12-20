// The Connectors page as rows (logo, name, one line, menu actions). Pure: no imports, so `npm test` can run it
// with Node's type stripping (tests/connectors.test.mjs).

export type Plugin = {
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

export type DriveSummary = { mode: "live" | "sample" | "off"; connected: boolean; files: number | null; sheets: number };
export type Access = { view: boolean; edit: boolean; admin: boolean; chrome: boolean; computer: boolean; phone: boolean };
export type Tone = "ok" | "attn" | "bad" | "muted";
export type Action = "sync" | "add_sheet" | "turn_on" | "turn_off" | "retry" | "details" | "remove";
export type Detail = "drive" | "sheets" | "chrome" | "computer" | "phone" | "pc" | "plain";
export type State = { label: string; tone: Tone };

export type Row = {
  /** "drive", "sheets", or the plugin id. */
  key: string;
  /** The Sheets row carries the Drive plugin. */
  plugin: Plugin | null;
  name: string;
  description: string;
  /** "gdrive" | "gsheets" | "chrome" | "whatsapp" | "gmail" | "pc" | "custom", or a plugin id. */
  logo: string;
  /** False only for a connector added by URL. */
  verified: boolean;
  state: State;
  /** "Built in", or the host of a connector added by URL. */
  source: string;
  /** One useful fact, or "". */
  fact: string;
  actions: Action[];
  detail: Detail;
};

export const DRIVE_ID = "mcp_gdrive";
const FIRST = ["drive_edit", "warehouse", "docs", "chrome", "computer", "phone"];
const LOGOS: Record<string, string> = { chrome: "chrome", whatsapp: "whatsapp", email: "gmail" };

const isCustom = (p: Plugin) => !!p.mcp && !p.mcp.builtin;
const isBroken = (p: Plugin) => !!p.mcp?.error || p.status === "error";
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** What a person needs to know about a connector, nothing about how it is wired. */
export function pluginState(p: Plugin): State {
  if (p.pc) {
    if (!p.enabled) return { label: "Turned off", tone: "muted" };
    return p.pc.online ? { label: "Online", tone: "ok" } : { label: "Offline", tone: "attn" };
  }
  if (isBroken(p)) return { label: "Not working", tone: "bad" };
  if (p.status === "demo") return { label: "Sample data", tone: "attn" };
  if (p.status === "connected") return p.enabled ? { label: "Connected", tone: "ok" } : { label: "Turned off", tone: "muted" };
  return { label: "Not connected", tone: "muted" };
}

function driveState(plugin: Plugin | null, drive: DriveSummary | null, failed: boolean): State {
  if (failed) return { label: "Not working", tone: "bad" };
  if (!drive) return { label: "Checking", tone: "muted" };
  if (drive.mode === "off" || !drive.connected) return { label: "Not connected", tone: "muted" };
  if (plugin && !plugin.enabled) return { label: "Turned off", tone: "muted" };
  if (drive.mode === "sample") return { label: "Sample data", tone: "attn" };
  return { label: "Connected", tone: "ok" };
}

function finish(actions: Action[], remove: boolean): Action[] {
  return remove ? [...actions, "details", "remove"] : [...actions, "details"];
}

function driveRows(plugin: Plugin | null, drive: DriveSummary | null, failed: boolean, edit: boolean, syncing: boolean): Row[] {
  const state = driveState(plugin, drive, failed);
  const on = plugin ? !!plugin.enabled : true;
  const reachable = !!drive && drive.mode !== "off" && drive.connected;
  const working = state.label === "Connected" || state.label === "Sample data";

  const driveActions: Action[] = [];
  if (edit && reachable && !syncing) driveActions.push("sync");
  if (edit && plugin && drive && drive.mode !== "off" && !isBroken(plugin)) driveActions.push(on ? "turn_off" : "turn_on");

  let driveFact = "";
  if (syncing && reachable) driveFact = "Syncing now";
  else if (state.label === "Sample data") driveFact = "Sample folder";
  else if (state.label === "Connected" && drive?.files != null) driveFact = plural(drive.files, "document");

  let sheetsFact = "";
  if (state.label === "Turned off") sheetsFact = "Follows Google Drive";
  else if (working && drive) sheetsFact = drive.sheets === 0 ? "No sheets yet" : plural(drive.sheets, "sheet");

  const base = { plugin, verified: true, state, source: "Built in" };
  return [
    {
      ...base, key: "drive", name: "Google Drive", logo: "gdrive", detail: "drive", fact: driveFact,
      description: plugin?.description || "Documents in the company's shared Google Drive folder.",
      actions: finish(driveActions, false),
    },
    {
      ...base, key: "sheets", name: "Google Sheets", logo: "gsheets", detail: "sheets", fact: sheetsFact,
      description: "Google Sheets BSM AI reads to answer you, such as the FMS sheets.",
      actions: finish(edit && reachable && on ? ["add_sheet"] : [], false),
    },
  ];
}

function pluginRow(p: Plugin, access: Access, timeAgo: (ts: number) => string): Row {
  const state = pluginState(p);
  const broken = isBroken(p);
  const adminOnly = p.id === "chrome" || p.id === "computer" || p.id === "phone";
  const mayToggle = access.edit && (!adminOnly || access.admin);
  const actions: Action[] = [];
  if (mayToggle && !broken && p.status !== "not_connected") actions.push(p.enabled ? "turn_off" : "turn_on");
  if (access.edit && broken) actions.push("retry");

  let fact = "";
  if (p.pc) fact = p.pc.online ? p.pc.pc_name : p.pc.last_seen ? `last seen ${timeAgo(p.pc.last_seen)}` : "";

  return {
    key: p.id,
    plugin: p,
    name: p.name,
    description: p.description,
    logo: p.pc ? "pc" : isCustom(p) ? "custom" : (LOGOS[p.id] ?? p.id),
    verified: !isCustom(p),
    state,
    source: isCustom(p) ? (p.mcp?.url_host ?? "") : "Built in",
    fact,
    actions: finish(actions, access.edit && (isCustom(p) || !!p.pc)),
    detail: p.pc ? "pc" : p.id === "chrome" ? "chrome" : p.id === "computer" ? "computer" : p.id === "phone" ? "phone" : "plain",
  };
}

/** The rows in page order, and the "Coming soon" ones (not built yet, no actions). */
export function buildRows(input: {
  plugins: Plugin[];
  drive: DriveSummary | null;
  driveFailed: boolean;
  access: Access;
  timeAgo: (ts: number) => string;
  /** A Sync now is running: the Drive line says so and Sync now is left out until it ends. */
  syncing?: boolean;
}): { rows: Row[]; later: Row[] } {
  const { plugins, drive, driveFailed, access, timeAgo, syncing = false } = input;
  const usable = (p: Plugin) => p.status !== "not_connected" || !!p.mcp;
  const shown = (p: Plugin) =>
    p.id === "chrome" ? access.chrome : p.id === "computer" ? access.computer : p.id === "phone" ? access.phone : access.view;
  const rest = plugins.filter((p) => p.id !== DRIVE_ID && usable(p) && shown(p));

  const ordered = [
    ...FIRST.map((id) => rest.find((p) => p.id === id)).filter((p): p is Plugin => !!p),
    ...rest.filter((p) => p.pc),
    ...rest.filter((p) => p.id === "whatsapp"),
    ...rest.filter((p) => !FIRST.includes(p.id) && !p.pc && p.id !== "whatsapp"),
  ];

  const rows: Row[] = [];
  if (access.view) rows.push(...driveRows(plugins.find((p) => p.id === DRIVE_ID) ?? null, drive, driveFailed, access.edit, syncing));
  rows.push(...ordered.map((p) => pluginRow(p, access, timeAgo)));

  const later: Row[] = access.view
    ? plugins
        .filter((p) => p.id !== DRIVE_ID && !usable(p))
        .map((p) => ({
          ...pluginRow(p, { ...access, edit: false }, timeAgo),
          state: { label: "Coming soon", tone: "muted" as const },
          source: "",
          actions: [],
        }))
    : [];
  return { rows, later };
}

/** The line under the name: state, source and fact, joined by " · ". */
export function subtitle(row: Row): string {
  return [row.state.label, row.source, row.fact].filter(Boolean).join(" · ");
}

/** Rows a person should look at: broken connectors and offline PCs, in list order. Sample data and turned off are fine. */
export function needsLook(rows: Row[]): Row[] {
  return rows.filter((r) => r.state.label === "Not working" || r.state.label === "Offline");
}

/** The pill and sentence above the list. */
export function summary(rows: Row[]): { pill: string; tone: Tone; sentence: string } {
  const look = needsLook(rows);
  if (look.length === 0) return { pill: "All working", tone: "ok", sentence: "" };
  return {
    pill: `${look.length} ${look.length === 1 ? "needs" : "need"} a look`,
    tone: look.some((r) => r.state.label === "Not working") ? "bad" : "attn",
    sentence: look.map((r) => `${r.name} is ${r.state.label.toLowerCase()}.`).join(" "),
  };
}
