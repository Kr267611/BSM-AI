# Connectors List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the Connectors page as one list of rows like Claude's (logo, name, tick, one line, three-dot menu), with
each connector's controls in a details dialog.

**Architecture:** A pure TypeScript module turns `/api/plugins` and `/api/drive` into ordered rows (state, line, actions);
it is unit-tested with Node's own test runner. The page renders those rows with two small components (logo, menu) and
opens a details dialog that reuses today's panels. No server change.

**Tech Stack:** Next.js 16.5.1, React 19.3.1, Tailwind 4, lucide-react, Node 22 `node --test --experimental-strip-types`.

**Spec:** `docs/superpowers/specs/2026-12-18-connectors-list-design.md`

## Global Constraints

- Read `apps/web/AGENTS.md` and the client component guide in `apps/web/node_modules/next/dist/docs/` before writing web code.
- No new npm packages. Logos are inline SVG.
- No server or API change. The page uses `/api/plugins`, `/api/drive` and the existing action routes as today.
- UI text in plain English. Never "By Google". Exact words: "Built in", "Connected", "Turned off", "Sample data",
  "Online", "Offline", "Not working", "Not connected", "Checking", "Follows Google Drive", "Coming soon"; menu items
  "Sync now", "Add a sheet", "Turn on", "Turn off", "Try again", "Details", "Remove".
- Access unchanged: `view = can(me, "connectors")`, `edit = can(me, "connectors", "edit")`, `chrome = can(me, "chrome")`,
  `computer = can(me, "computer")`, `admin = !!me?.admin`. Chrome and Computer on/off stays admin-only.
- Public repo: tests and screenshots use sample data only (no real names, emails, sheet ids).
- Work on branch `claude/zen-rubin-r5yjlx`. Before pushing: `npm test`, `npx tsc --noEmit`, `npx eslint src`, `npm run build`
  in `apps/web`, and the full API suite.

## Review Focus

1. A custom connector with a long name or URL host on a 375 px wide phone: name and line truncate, the three-dot button stays visible (Task 4 check).
2. Escape inside a dialog opened from the details dialog (Add a sheet, Connect Chrome, Connect my PC) closes only that dialog (Task 2 code, Task 4 check).
3. Picking a menu item does not also open the row's details; opening one row's menu closes another's; Escape and an outside click close it (Task 4 check).
4. After Turn on/off, Sync now, Add a sheet or Remove, the list and the Drive/Sheets lines reload; removing the connector whose details are open closes the dialog (Task 4 check).
5. `/api/drive` fails: Drive and Sheets rows say "Not working" instead of "Checking" forever (Task 1 test).

---

### Task 1: Row model and its tests

**Files:**
- Create: `apps/web/src/lib/connectors.ts`
- Test: `apps/web/tests/connectors.test.mjs`
- Modify: `apps/web/package.json` (script `"test": "node --test --experimental-strip-types tests/*.test.mjs"`)
- Modify: `.github/workflows/ci.yml` (web job: `- run: npm test` after `npx eslint src`)

**Interfaces:**
- Produces (in `connectors.ts`; no imports except `import type`, no enums, so Node can strip the types):

```ts
export type Plugin = { /* moved unchanged from plugins/page.tsx */ };
export type DriveSummary = { mode: "live" | "sample" | "off"; connected: boolean; files: number | null; sheets: number };
export type Access = { view: boolean; edit: boolean; admin: boolean; chrome: boolean; computer: boolean };
export type Tone = "ok" | "attn" | "bad" | "muted";
export type Action = "sync" | "add_sheet" | "turn_on" | "turn_off" | "retry" | "details" | "remove";
export type Detail = "drive" | "sheets" | "chrome" | "computer" | "pc" | "plain";
export type Row = {
  key: string;            // "drive", "sheets", or the plugin id
  plugin: Plugin | null;  // the Sheets row carries the Drive plugin
  name: string; description: string;
  logo: string;           // "gdrive" | "gsheets" | "chrome" | "whatsapp" | "gmail" | "pc" | "custom" | a plugin id
  verified: boolean;      // false only for a connector added by URL (mcp && !mcp.builtin)
  state: { label: string; tone: Tone };
  source: string;         // "Built in" or the custom connector's mcp.url_host
  fact: string;           // "" when there is none
  actions: Action[];      // in the order above; always ends with "details" (+ "remove" when allowed)
  detail: Detail;
};
export function buildRows(input: { plugins: Plugin[]; drive: DriveSummary | null; driveFailed: boolean;
  access: Access; timeAgo: (ts: number) => string }): { rows: Row[]; later: Row[] };
export function subtitle(row: Row): string; // state label, source, fact joined by " · ", empty parts skipped
```

Rules the tests pin:
- Order: Google Drive, Google Sheets, `drive_edit`, `warehouse`, `docs`, `chrome`, `computer`, office PCs (`p.pc`), `whatsapp`, custom connectors. `later` = plugins with `status === "not_connected"` and no `mcp` (Coming soon), no actions.
- Shown: Drive, Sheets, other plugins, PCs and `later` need `view`; Chrome needs `chrome`; Computer needs `computer`.
- Plugin state: reuse today's `status()` from `plugins/page.tsx` (Turned off / Online / Offline / Not working / Sample data / Connected / Not connected) with tones ok, attn, bad, muted.
- Drive state, first match: `driveFailed` → Not working (bad); `drive === null` → Checking (muted); `mode === "off"` or `!connected` → Not connected; plugin disabled → Turned off; `sample` → Sample data, fact "Sample folder"; else Connected, fact "N documents" ("1 document"; "" when `files` is null).
- Sheets state: the Drive state, except Drive turned off → Turned off with fact "Follows Google Drive"; when Connected or Sample data the fact is "No sheets yet" / "1 sheet" / "N sheets".
- PC fact: online → `pc.pc_name`; offline with `last_seen` → `last seen ${timeAgo(last_seen)}`.
- Actions: nothing but `details` without `edit`. With `edit`: `sync` on Drive when not off and connected; `add_sheet` on Sheets under the same condition and Drive on; `turn_on`/`turn_off` on any row whose plugin is not `not_connected` and not broken (Drive: not off; Chrome and Computer: only with `admin`; Sheets: never); `retry` when broken (`mcp.error` or `status === "error"`); `remove` for custom connectors and PCs.

- [ ] **Step 1: Write the failing tests** in `tests/connectors.test.mjs` (`node:test`, `node:assert/strict`, import from `../src/lib/connectors.ts`). Build plugins with a small helper. Tests:
  - `order and split`: all plugins + Drive live (42 files, 3 sheets) + full access → `rows.map(r => r.key)` equals `["drive","sheets","drive_edit","warehouse","docs","chrome","computer","pc_1","whatsapp","mcp_abc"]`; `later.map(r => r.key)` equals `["email"]`; Drive `logo` "gdrive", Sheets "gsheets".
  - `drive and sheets lines`: `subtitle(drive)` is `"Connected · Built in · 42 documents"`, `subtitle(sheets)` is `"Connected · Built in · 3 sheets"`; with 1 sheet `"Connected · Built in · 1 sheet"`.
  - `custom connector`: `verified` false, `subtitle` `"Connected · tools.example.com"`; with `mcp.error` set, state `{label: "Not working", tone: "bad"}` and actions `["retry","details","remove"]`.
  - `drive turned off`: Drive state "Turned off", actions include `turn_on`; Sheets `subtitle` `"Turned off · Built in · Follows Google Drive"`, actions `["details"]`.
  - `drive not set up`: `mode: "off"` → Drive state "Not connected", actions `["details"]`.
  - `drive failed and loading`: `driveFailed: true` → Drive and Sheets "Not working"; `drive: null` → "Checking".
  - `view only`: `edit: false` → every row's actions equal `["details"]`.
  - `access`: `chrome: false` → no "chrome" row; `view: false, chrome: true` → rows equal `["chrome"]` and `later` is empty; `admin: false, edit: true` → Chrome actions have no `turn_on`/`turn_off`.
  - `office PC`: online → `"Online · Built in · OFFICE-PC"`; offline with `last_seen` and `timeAgo = () => "5 min ago"` → `"Offline · Built in · last seen 5 min ago"`.
  - `never by Google`: no `subtitle` of any row contains "Google" except the Sheets fact "Follows Google Drive".

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/web && npm test`
Expected: FAIL, the module `../src/lib/connectors.ts` is not found.

- [ ] **Step 3: Implement `buildRows` and `subtitle` in `src/lib/connectors.ts`** by the rules above; move the `Plugin` type here and import it as a type in `plugins/page.tsx`.

- [ ] **Step 4: Run the tests and the checks**

Run: `cd apps/web && npm test && npx tsc --noEmit && npx eslint src`
Expected: all tests pass; tsc and eslint report no errors.

- [ ] **Step 5: Commit** `src/lib/connectors.ts`, `tests/connectors.test.mjs`, `package.json`, `.github/workflows/ci.yml`, `src/app/plugins/page.tsx` ("Connectors: row model with tests").

### Task 2: Logo, three-dot menu, dialogs on top of dialogs

**Files:**
- Create: `apps/web/src/components/ConnectorLogo.tsx`
- Create: `apps/web/src/components/RowMenu.tsx`
- Modify: `apps/web/src/components/Dialog.tsx`

**Interfaces:**
- Consumes: `Row["logo"]` from Task 1.
- Produces:
  - `ConnectorLogo({ logo, size = 36 }: { logo: string; size?: number })`: brand marks as inline SVG for "gdrive" (#0066DA, #00AC47, #EA4335, #00832D, #2684FC, #FFBA00), "gsheets" (#0F9D58 sheet, white grid), "chrome" (#DB4437, #F4B400, #0F9D58, #4285F4 centre with white ring), "whatsapp" (#25D366 bubble, white phone), "gmail" (#EA4335, #4285F4, #34A853, #FBBC04); every other value is a lucide icon on a `bg-paper` tile (today's `ICONS` map, `Monitor` for "pc", `Plug` for "custom" and unknown). Decorative: `aria-hidden`.
  - `RowMenu({ label, items }: { label: string; items: { label: string; onSelect: () => void; danger?: boolean }[] })`: a `MoreHorizontal` button (`aria-label={label}`, `aria-haspopup="menu"`, `aria-expanded`) and a `role="menu"` list of `role="menuitem"` buttons; closes on Escape, on a mousedown outside it, and after a pick; `danger` items in `text-bad`.
  - `Dialog`: unchanged props; renders through `createPortal` to `document.body`, and only the most recently opened dialog closes on Escape (a module-level stack of open dialogs).

- [ ] **Step 1: Implement the three components.** No unit test: the web app has no component test setup and the plan adds no packages; Task 4 checks them in a real browser.

- [ ] **Step 2: Run the checks**

Run: `cd apps/web && npx tsc --noEmit && npx eslint src && npm test`
Expected: no errors; Task 1 tests still pass.

- [ ] **Step 3: Commit** the three files ("Connectors: logos, row menu, stacked dialogs").

### Task 3: The page as a list with a details dialog

**Files:**
- Modify: `apps/web/src/app/plugins/page.tsx`

**Interfaces:**
- Consumes: `buildRows`, `subtitle`, `Row`, `Action`, `DriveSummary` (Task 1); `ConnectorLogo`, `RowMenu`, `Dialog` (Task 2).
- Produces: inside the page file, `DriveDetails({ drive, edit, busy, onSync })` (status text, Sync now, setup steps when off) and `SheetsDetails({ drive, edit, onAdd, onChange })` (the sheet list with remove, "Add a sheet"), split from today's `DrivePanel`.

- [ ] **Step 1: Lift `/api/drive` into the page** (state `drive: DriveStatus | null`, `driveFailed: boolean`, reloaded together with `/api/plugins`); move `syncNow` and the Add a sheet dialog state up; derive `DriveSummary` (`files = last_sync?.docs?.files ?? null`, `sheets = sheets.length`).

- [ ] **Step 2: Replace the sections with the list.** One `<ul>` of rows, then a "Coming soon" heading with the `later` rows faded (`opacity-60`, not clickable, `title` = description). A row is a full-width `<button>` (logo, name with lucide `BadgeCheck` when `verified`, `subtitle(row)` with the state label coloured by tone: ok `text-ok`, attn `text-attn`, bad `text-bad`, muted `text-ink-3`) that opens details; the `RowMenu` sits beside it, not inside it. Menu items map `Action` to today's handlers: `sync` → `syncNow`, `add_sheet` → open AddSheetDialog, `turn_on`/`turn_off` → `toggle(plugin, on)`, `retry` → `retry`, `details` → open details, `remove` → `remove` (danger). Header buttons stay as they are.

- [ ] **Step 3: Details dialog.** `open: string | null` holds the row key; the dialog (title = row name, `wide` for sheets, chrome and computer) shows by `detail`: `drive` → `DriveDetails` plus the Drive on/off `Toggle` for editors; `sheets` → `SheetsDetails`; `chrome` → `ChromePanel`; `computer` → `ComputerPanel`; `pc` → today's PC text and its Screen control toggle; `plain` → the description and `subtitle(row)`. If the open row disappears after a reload, close the dialog.

- [ ] **Step 4: Run the checks**

Run: `cd apps/web && npm test && npx tsc --noEmit && npx eslint src && npm run build`
Expected: tests pass, no type or lint errors, build succeeds.

- [ ] **Step 5: Commit** `src/app/plugins/page.tsx` ("Connectors page: a list like Claude's").

### Task 4: Check it in a browser, then the full suites

**Files:** none committed (the check script lives in the scratchpad).

- [ ] **Step 1: Run the app on sample data.** API with a throwaway local Postgres, no login set (everything open, admin), `GDRIVE_SAMPLE=1`, seeded with `seed.py`; web `npm run dev` with `NEXT_PUBLIC_API_URL` pointing at it. Add one custom connector with a long name through "Add connector" if the form allows a local URL; otherwise skip that part of check 1 and say so.

- [ ] **Step 2: Playwright checks** (Chromium, 1280×800 and 375×800):
  1. Rows appear in the Task 1 order; Drive line reads "Sample data · Built in · Sample folder"; nothing on the page says "By Google".
  2. At 375 px every row's three-dot button is inside the viewport.
  3. Clicking the three-dot button opens the menu and does not open the dialog; opening a second row's menu closes the first; Escape closes it.
  4. Clicking the Google Sheets row opens its dialog; "Add a sheet" opens the second dialog; Escape closes only the second; Escape again closes the first.
  5. Turn off Google Drive from its menu: Drive and Sheets lines change to "Turned off" without a page reload; turn it back on.

  Expected: all five pass. Save screenshots of the list (desktop and phone) and of the Sheets dialog.

- [ ] **Step 3: Full suites.**

Run: `cd apps/api && uv run pytest -q` (throwaway database) and `cd apps/web && npm test && npx tsc --noEmit && npx eslint src && npm run build`
Expected: every API test passes; web checks clean.

- [ ] **Step 4: Push the branch** `claude/zen-rubin-r5yjlx` and send the screenshots to the owner. Main only with the owner's permission.
