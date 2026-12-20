// Run: npm test (node --test with type stripping, no packages needed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildRows, subtitle, summary } from "../src/lib/connectors.ts";

function plugin(id, extra = {}) {
  return {
    id, name: id, description: `${id} description`, category: "Data", status: "connected", enabled: 1,
    tools: [], needs_approval: [], mcp: null, pc: null, ...extra,
  };
}

const BUILTIN_MCP = { error: "", kind: "builtin", builtin: true, mode: "", setup_hint: "", url_host: "" };
const CUSTOM_MCP = { error: "", kind: "url", builtin: false, mode: "", setup_hint: "", url_host: "tools.example.com" };

function allPlugins() {
  return [
    plugin("warehouse", { name: "ERP data" }),
    plugin("docs", { name: "Documents" }),
    plugin("whatsapp", { name: "WhatsApp Business", status: "demo" }),
    plugin("drive_edit", { name: "Drive edit" }),
    plugin("chrome", { name: "Chrome control" }),
    plugin("computer", { name: "Computer control" }),
    plugin("phone", { name: "Phone control" }),
    plugin("email", { name: "Gmail", status: "not_connected", enabled: 0 }),
    plugin("mcp_gdrive", { name: "Google Drive", mcp: BUILTIN_MCP }),
    plugin("mcp_abc", { name: "Tools", mcp: CUSTOM_MCP }),
    plugin("pc_1", { name: "Office PC", pc: { online: true, last_seen: 100, pc_name: "OFFICE-PC" } }),
  ];
}

const LIVE = { mode: "live", connected: true, files: 42, sheets: 3 };
const FULL = { view: true, edit: true, admin: true, chrome: true, computer: true, phone: true };
const ago = () => "5 min ago";

function build({ plugins = allPlugins(), drive = LIVE, driveFailed = false, access = FULL, syncing = false } = {}) {
  return buildRows({ plugins, drive, driveFailed, access, timeAgo: ago, syncing });
}
const row = (rows, key) => rows.find((r) => r.key === key);

test("order and split", () => {
  const { rows, later } = build();
  assert.deepEqual(rows.map((r) => r.key),
    ["drive", "sheets", "drive_edit", "warehouse", "docs", "chrome", "computer", "phone", "pc_1", "whatsapp", "mcp_abc"]);
  assert.deepEqual(later.map((r) => r.key), ["email"]);
  assert.equal(row(rows, "drive").logo, "gdrive");
  assert.equal(row(rows, "sheets").logo, "gsheets");
  assert.deepEqual(later[0].actions, []);
});

test("drive and sheets lines", () => {
  const { rows } = build();
  assert.equal(subtitle(row(rows, "drive")), "Connected · Built in · 42 documents");
  assert.equal(subtitle(row(rows, "sheets")), "Connected · Built in · 3 sheets");
  const one = build({ drive: { ...LIVE, sheets: 1 } }).rows;
  assert.equal(subtitle(row(one, "sheets")), "Connected · Built in · 1 sheet");
});

test("custom connector", () => {
  const custom = row(build().rows, "mcp_abc");
  assert.equal(custom.verified, false);
  assert.equal(subtitle(custom), "Connected · tools.example.com");
  assert.equal(row(build().rows, "drive").verified, true);

  const plugins = allPlugins().map((p) => (p.id === "mcp_abc" ? { ...p, mcp: { ...CUSTOM_MCP, error: "refused" } } : p));
  const broken = row(build({ plugins }).rows, "mcp_abc");
  assert.deepEqual(broken.state, { label: "Not working", tone: "bad" });
  assert.deepEqual(broken.actions, ["retry", "details", "remove"]);
});

test("drive turned off", () => {
  const plugins = allPlugins().map((p) => (p.id === "mcp_gdrive" ? { ...p, enabled: 0 } : p));
  const { rows } = build({ plugins });
  assert.equal(row(rows, "drive").state.label, "Turned off");
  assert.ok(row(rows, "drive").actions.includes("turn_on"));
  assert.equal(subtitle(row(rows, "sheets")), "Turned off · Built in · Follows Google Drive");
  assert.deepEqual(row(rows, "sheets").actions, ["details"]);
});

test("drive not set up", () => {
  const { rows } = build({ drive: { mode: "off", connected: false, files: null, sheets: 0 } });
  assert.equal(row(rows, "drive").state.label, "Not connected");
  assert.deepEqual(row(rows, "drive").actions, ["details"]);
});

test("drive failed and loading", () => {
  const failed = build({ drive: null, driveFailed: true }).rows;
  assert.deepEqual(row(failed, "drive").state, { label: "Not working", tone: "bad" });
  assert.equal(row(failed, "sheets").state.label, "Not working");
  const loading = build({ drive: null }).rows;
  assert.equal(row(loading, "drive").state.label, "Checking");
  assert.equal(row(loading, "sheets").state.label, "Checking");
});

test("view only", () => {
  const { rows } = build({ access: { ...FULL, edit: false } });
  for (const r of rows) assert.deepEqual(r.actions, ["details"], r.key);
});

test("access", () => {
  assert.equal(row(build({ access: { ...FULL, chrome: false } }).rows, "chrome"), undefined);
  const chromeOnly = build({ access: { view: false, edit: false, admin: false, chrome: true, computer: false, phone: false } });
  assert.deepEqual(chromeOnly.rows.map((r) => r.key), ["chrome"]);
  assert.deepEqual(chromeOnly.later, []);
  const notAdmin = row(build({ access: { ...FULL, admin: false } }).rows, "chrome");
  assert.ok(!notAdmin.actions.includes("turn_on") && !notAdmin.actions.includes("turn_off"));
});

test("office PC", () => {
  assert.equal(subtitle(row(build().rows, "pc_1")), "Online · Built in · OFFICE-PC");
  const plugins = allPlugins().map((p) =>
    p.id === "pc_1" ? { ...p, pc: { online: false, last_seen: 100, pc_name: "OFFICE-PC" } } : p);
  assert.equal(subtitle(row(build({ plugins }).rows, "pc_1")), "Offline · Built in · last seen 5 min ago");
});

test("never by Google", () => {
  const { rows, later } = build();
  for (const r of [...rows, ...later]) {
    assert.ok(!subtitle(r).replace("Follows Google Drive", "").includes("Google"), subtitle(r));
  }
});

test("drive while syncing", () => {
  assert.deepEqual(row(build().rows, "drive").actions, ["sync", "turn_off", "details"]);
  assert.deepEqual(row(build().rows, "sheets").actions, ["add_sheet", "details"]);
  const busy = build({ syncing: true }).rows;
  assert.equal(subtitle(row(busy, "drive")), "Connected · Built in · Syncing now");
  assert.deepEqual(row(busy, "drive").actions, ["turn_off", "details"]);
  assert.equal(subtitle(row(busy, "sheets")), "Connected · Built in · 3 sheets");
});

const swap = (id, extra) => allPlugins().map((p) => (p.id === id ? { ...p, ...extra } : p));

test("summary names what needs a look", () => {
  const plugins = allPlugins().map((p) =>
    p.id === "mcp_abc" ? { ...p, mcp: { ...CUSTOM_MCP, error: "unreachable" } }
    : p.id === "pc_1" ? { ...p, pc: { online: false, last_seen: 100, pc_name: "OFFICE-PC" } }
    : p,
  );
  assert.deepEqual(summary(build({ plugins }).rows), {
    pill: "2 need a look", tone: "bad", sentence: "Office PC is offline. Tools is not working.",
  });
});

test("one needs a look", () => {
  const plugins = swap("pc_1", { pc: { online: false, last_seen: 100, pc_name: "OFFICE-PC" } });
  assert.deepEqual(summary(build({ plugins }).rows), { pill: "1 needs a look", tone: "attn", sentence: "Office PC is offline." });
});

test("sample data and turned off are fine", () => {
  const plugins = swap("chrome", { enabled: 0 });
  const { rows } = build({ plugins, drive: { mode: "sample", connected: true, files: null, sheets: 0 } });
  assert.equal(row(rows, "whatsapp").state.label, "Sample data");
  assert.equal(row(rows, "chrome").state.label, "Turned off");
  assert.deepEqual(summary(rows), { pill: "All working", tone: "ok", sentence: "" });
});

test("phone control", () => {
  const phone = row(build().rows, "phone");
  assert.equal(phone.detail, "phone");
  assert.equal(phone.logo, "phone");
  assert.equal(row(build({ access: { ...FULL, phone: false } }).rows, "phone"), undefined);
  const phoneOnly = build({ access: { view: false, edit: false, admin: false, chrome: false, computer: false, phone: true } });
  assert.deepEqual(phoneOnly.rows.map((r) => r.key), ["phone"]);
  const notAdmin = row(build({ access: { ...FULL, admin: false } }).rows, "phone");
  assert.ok(!notAdmin.actions.includes("turn_on") && !notAdmin.actions.includes("turn_off"));
});
