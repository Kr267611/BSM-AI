# Light Look Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the whole BSM AI web app (and the desktop start page and the Chrome side panel) into one light, calm look: warm off-white, thin lines, serif page titles, a deep green accent, a slim icon rail with a context panel, and status pills on Connectors, without changing what any page does.

**Architecture:** The palette lives in the CSS tokens in `globals.css`; switching them to one light set (and renaming the accent tokens) restyles most pages at once. Navigation logic moves into a pure, tested `lib/nav.ts`; `Sidebar.tsx` renders it as rail + panel on desktop and a drawer on phones. The remaining hard-coded dark pieces are removed screen by screen, guarded by a test that fails on dark leftovers.

**Tech Stack:** Next.js 16, React 19, Tailwind 4, lucide-react, `next/font/google`, Node's test runner (`npm test`), Playwright for browser checks (scratchpad scripts, not committed), Pillow for the `.ico`.

**Spec:** `docs/superpowers/specs/2026-12-18-light-look-design.md`

## Global Constraints

- Light only: no `data-theme`, no dark token block, no theme switch.
- Every text colour at least 4.5:1 on `surface` and on `paper`; `ok`, `attn`, `bad` at least 4.5:1 on their `-soft` backgrounds and on `surface`.
- Accent: deep green, start value `#1f4a3a`, soft `#e9f1ec`; paper `#f7f6f3`, surface `#ffffff`, ink `#1c1f1d`, ink-2 `#545a56`, line `#e8e6e1`, line-strong `#d9d6cf` (tune only to pass the contrast rule).
- Page titles in Newsreader (weights 400 and 500, `next/font/google`); body stays Schibsted Grotesk.
- FMS: no change to its tabs, tables, drawers, text or behaviour; only tokens, fonts and the shared header.
- No new features: no FMS order page, no new chips; the chat home keeps its four `Starters`.
- Page intros word for word; they may wrap.
- Rail and panels use the same `canOpen` / `can` checks as today; sign-in pages and the Chrome side panel (`?panel=1`) show no sidebar, as today.
- No desktop version bump, no `desktop-v*` tag, no extension version bump.
- No new npm packages. UI text plain English. Sample data only.
- Next.js 16: read `apps/web/AGENTS.md` and the relevant `node_modules/next/dist/docs/` page (fonts) before writing web code.

## Review Focus

1. A person with only some pages (say chat and FMS): the rail shows exactly those, and the Settings icon is gone when they may open no settings page. (Task 2 tests.)
2. Someone who had collapsed the old sidebar (`bsm:sidebar-collapsed` = "1"): they see the rail, the panel hidden, and a button to show it. (Task 2 browser check.)
3. A phone at 375px on every page: no sideways scroll, header actions wrap under the title, Connectors pills do not push the ⋯ button off screen. (Task 6 browser check.)
4. A chat title of 120 characters in the panel: one line, cut with an ellipsis. (Task 6 browser check.)
5. Keyboard focus on a light page: the focus ring is visible (accent outline) on buttons, links and rail icons. (Task 6 browser check.)

---

### Task 1: Light palette, accent rename and serif font

**Files:**
- Modify: `apps/web/src/app/globals.css`, `apps/web/src/app/layout.tsx`, every file under `apps/web/src` that uses `indigo` (66 places)
- Test: `apps/web/tests/theme.test.mjs` (new)

**Interfaces:**
- Produces: tokens `--paper --surface --ink --ink-2 --ink-3 --line --line-strong --accent --accent-soft --accent-deep --ok --ok-soft --attn --attn-soft --bad --bad-soft` in one `:root` block; Tailwind colours `paper surface ink ink-2 ink-3 line line-strong accent accent-soft accent-deep ok ok-soft attn attn-soft bad bad-soft`; Tailwind font `font-serif` (Newsreader). `night`/`night-2` stay for now (Task 3 removes them).

- [ ] **Step 1: Write the failing test** `tests/theme.test.mjs`: read `src/app/globals.css`, take the first `:root { ... }` block, parse `--name: #hex;` pairs, and a helper `contrast(a, b)` (WCAG relative luminance). Tests:
  - `"one light palette"`: the file has no `data-theme` and exactly one `:root` block; `--surface` is `#ffffff`.
  - `"text reads on surface and paper"`: for `ink`, `ink-2`, `ink-3`, `accent`: `contrast(t, surface) >= 4.5` and `contrast(t, paper) >= 4.5`.
  - `"status reads on its soft colour and on white"`: for `ok`, `attn`, `bad`: `contrast(s, s-soft) >= 4.5` and `contrast(s, surface) >= 4.5`.
  - `"white text reads on the accent"`: `contrast("#ffffff", accent) >= 4.5`.
  - `"no indigo left"`: no file under `src` contains `indigo` (walk the folder with `fs.readdirSync(..., { recursive: true })`).

- [ ] **Step 2: Run it** `cd apps/web && npm test` — Expected: the five new tests FAIL (dark block present, cool palette, `indigo` used); the 11 connectors tests pass.

- [ ] **Step 3: Implement.** In `globals.css`: one `:root` block with the Global Constraints values (darken `ink-3` from `#8b908c` until it passes; pick `-soft` colours light enough to pass), delete the `[data-theme="dark"]` block, rename `--indigo*` to `--accent*` in tokens, `@theme inline` and `:focus-visible`, add `--font-serif: var(--font-newsreader), Georgia, serif;` to `@theme inline`, and a one-line palette comment replacing the old "midnight / cobalt" comment. Rename every `indigo` class in `src` to `accent` (`bg-indigo`, `text-indigo`, `border-indigo`, `ring-indigo`, `hover:bg-indigo-deep`, `indigo-soft`, `indigo/60`…). In `layout.tsx`: drop `data-theme="dark"`, add `Newsreader` from `next/font/google` (weights `["400","500"]`, `variable: "--font-newsreader"`) to the `<html>` className, `themeColor: "#f7f6f3"`.

- [ ] **Step 4: Run** `npm test && npx tsc --noEmit && npx eslint src` — Expected: all tests pass (16), tsc clean, eslint 0 errors.

- [ ] **Step 5: Commit** `git commit -m "Light palette, green accent and a serif for titles"`

### Task 2: Rail and panel navigation

**Files:**
- Create: `apps/web/src/lib/nav.ts`
- Modify: `apps/web/src/components/Sidebar.tsx`
- Test: `apps/web/tests/nav.test.mjs`

**Interfaces:**
- Produces (`lib/nav.ts`, no imports):
  - `type NavItem = { href: string; label: string }`
  - `MAIN_PAGES: NavItem[]` = Chat `/`, Connectors `/plugins`, Skills `/skills`, Drive changes `/sheet-changes`, Saved reports `/artifacts`, FMS `/fms` (in that order)
  - `SETTINGS_PAGES: NavItem[]` = Access `/access`, Reports & alerts `/reports`, Memory `/memory`, Models & routing `/models`, Usage & budget `/usage`, Run logs & evals `/logs`
  - `railItems(canOpen: (href: string) => boolean): NavItem[]`
  - `settingsItems(canOpen: (href: string) => boolean): NavItem[]`
  - `panelFor(pathname: string): "chats" | "settings" | null`
  - `railCurrent(pathname: string): string | null` — the rail href that is current, `"settings"` on a settings page
- `Sidebar.tsx` keeps exporting `Sidebar`, `MenuButton`, `Logo`, `BotMark`, `CONVERSATIONS_CHANGED`; icons stay in `Sidebar.tsx`, keyed by href.

- [ ] **Step 1: Write the failing tests** `tests/nav.test.mjs`:
  - `"panel per page"`: `panelFor("/") === "chats"`, `panelFor("/access") === "settings"`, `panelFor("/logs") === "settings"`, `panelFor("/plugins") === null`, `panelFor("/fms") === null`, `panelFor("/skills") === null`.
  - `"rail for an admin"`: `railItems(() => true).map(i => i.href)` deep-equals `["/", "/plugins", "/skills", "/sheet-changes", "/artifacts", "/fms"]`.
  - `"rail for a person with chat and FMS"`: with `canOpen = (h) => h === "/" || h === "/fms"` → `["/", "/fms"]`, and `settingsItems(canOpen)` is `[]`.
  - `"settings for usage only"`: `settingsItems((h) => h === "/usage").map(i => i.href)` deep-equals `["/usage"]`.
  - `"current rail item"`: `railCurrent("/") === "/"`, `railCurrent("/fms") === "/fms"`, `railCurrent("/models") === "settings"`, `railCurrent("/bots") === null`.

- [ ] **Step 2: Run** `npm test` — Expected: nav tests FAIL with `ERR_MODULE_NOT_FOUND`.

- [ ] **Step 3: Implement `lib/nav.ts`** to the Interfaces above (`startsWith` for every href but `/`, which matches only exactly).

- [ ] **Step 4: Run** `npm test` — Expected: all pass.

- [ ] **Step 5: Rebuild `Sidebar.tsx` on `lib/nav.ts`**, light only (tokens, no `night`, no `white/…`):
  - Desktop (`md` and up): a 60px rail (`bg-paper`, right border): `Logo` linking to `/`; one icon link per `railItems(h => canOpen(me, h))` with `aria-label`, `title` and `aria-current`; at the bottom a Settings icon linking to the first `settingsItems` entry (hidden when empty), then the avatar button opening the account menu (company name, email, Log out). The current item: `bg-surface` tile with a `line` ring.
  - Beside it, a 248px panel (`bg-surface`, right border) when `panelFor(pathname)` is not null and the panel is not hidden: `"chats"` → New chat, Search chats (today's inline search) and Recents (`ConversationList` as today); `"settings"` → the `settingsItems` links. A button in the panel hides it; `bsm:sidebar-collapsed` now means "panel hidden"; when hidden, a rail button shows it again.
  - Phone: the drawer as today (one column: New chat, Search, main pages, Recents, account row whose menu lists the settings pages and Log out), light, backdrop `bg-black/25`.
  - `BotMark` letter colour `text-ink`.

- [ ] **Step 6: Browser check** (scratchpad Playwright, API + web running on sample data, see Task 6 for the run commands): at 1280×900 the rail lists Chat, Connectors, Skills, Drive changes, Saved reports, FMS, Settings; `/` and `/access` show the panel, `/plugins` and `/fms` do not; hiding the panel and reloading keeps it hidden; with `localStorage["bsm:sidebar-collapsed"]="1"` set before load, the rail shows and the panel does not; at 375×812 the menu button opens the drawer and a link closes it. Expected: all pass, no page errors.

- [ ] **Step 7: Run** `npm test && npx tsc --noEmit && npx eslint src`, then commit `git commit -m "Navigation: a slim rail with a panel beside it"`

### Task 3: Page header, chat, voice mode and dark leftovers

**Files:**
- Modify: `apps/web/src/components/Page.tsx`, `Chat.tsx`, `VoiceMode.tsx`, `Dialog.tsx`, `RowMenu.tsx`, `RunTrace.tsx`, `apps/web/src/app/globals.css`, any other file the test below names (`login/page.tsx`, `logs/page.tsx`, `memory/page.tsx`, …)
- Delete: `apps/web/src/components/HomeScene.tsx`
- Test: `apps/web/tests/theme.test.mjs` (add)

**Interfaces:**
- Consumes: Task 1 tokens and `font-serif`.
- Produces: `Page({ title, intro, actions, children })` with the same props; `Section` unchanged.

- [ ] **Step 1: Write the failing test** `"no dark leftovers"` in `theme.test.mjs`: walk `src` (`.tsx`, `.ts`, `.css`) and collect `file: pattern` for each of `HomeScene`, `bsm-glow`, `bsm-ship`, `bg-night`, `text-night`, `--night`, `text-white/`, `bg-white/`, `border-white/`, `bg-black/60`, `#04060c`, `rgba(0,0,0,0.5)`, `rgba(0, 0, 0, 0.5)`, `rgba(29,95,214`, `#7ea6f2`, `#1d5fd6`; assert the list is empty (the message lists what is left).

- [ ] **Step 2: Run** `npm test` — Expected: FAIL listing `Chat.tsx`, `HomeScene.tsx`, `VoiceMode.tsx`, `Dialog.tsx`, `globals.css` and the rest.

- [ ] **Step 3: Implement** until the list is empty:
  - `Page.tsx`: a header band with a `line` border under it; inside the same `max-w-[1080px]` width: `MenuButton`, the title in `font-serif text-[22px] font-medium`, the intro in `text-[13.5px] text-ink-3` word for word, actions on the right (wrapping under the title on a phone); the content below as today.
  - `Chat.tsx`: remove `HomeScene` and the `bsm-glow` div; greeting in `font-serif`; `UserBubble` `bg-paper text-ink` with a `line` border; send buttons without the blue shadow; `Starters` keep their four items as bordered rounded chips (no `backdrop-blur`, hover `border-accent`); no blue focus glow on the composer.
  - Delete `HomeScene.tsx`; in `globals.css` delete `.bsm-glow*`, `bsm-breathe`, `bsm-drift`, `bsm-busy`, all `bsm-ship-*` rules and keyframes, and the `--night*` tokens and their `@theme` lines.
  - `VoiceMode.tsx`: `bg-paper/95 text-ink`; orb gradient in greens (light `#cfe3d8` → accent → `#123326`), soft green glow; texts `text-ink-2` / `text-ink`.
  - `Dialog.tsx` and the drawer: backdrop `bg-black/25`, shadow `0 16px 40px rgba(28,31,29,0.12)`; `RowMenu`: shadow `0 8px 24px rgba(28,31,29,0.10)`.
  - `RunTrace`, Memory, Logs and any SQL/code block: `bg-paper text-ink` with a `line` border.

- [ ] **Step 4: Run** `npm test && npx tsc --noEmit && npx eslint src && npm run build` — Expected: all pass, build succeeds.

- [ ] **Step 5: Browser check** at 1280×900 and 375×812: on `/` there is no `svg` inside a full-screen absolute layer, the greeting's computed `font-family` starts with Newsreader's family, the four starters show; after sending "hi" the user bubble's background is light (luminance > 0.8); `/plugins` header title is serif. Expected: all pass, no page errors.

- [ ] **Step 6: Commit** `git commit -m "Light page header, chat and voice mode; remove the ship scene"`

### Task 4: Connectors pills and summary

**Files:**
- Modify: `apps/web/src/lib/connectors.ts`, `apps/web/src/app/plugins/page.tsx`, `apps/web/src/components/Page.tsx` (shared `Pill`)
- Test: `apps/web/tests/connectors.test.mjs` (add)

**Interfaces:**
- Produces:
  - `needsLook(rows: Row[]): Row[]` — rows whose `state.label` is `"Not working"` or `"Offline"`, in list order.
  - `summary(rows: Row[]): { pill: string; tone: Tone; sentence: string }`
  - `Pill({ tone, label, check }: { tone: Tone; label: string; check?: boolean })` in `components/Page.tsx`.
- `subtitle()` stays as it is (its tests stay).

- [ ] **Step 1: Write the failing tests** in `connectors.test.mjs` (build with a broken custom connector and an offline PC: `plugin("mcp_abc", { name: "Tools", mcp: { ...CUSTOM_MCP, error: "unreachable" } })`, `plugin("pc_1", { name: "Office PC", pc: { online: false, last_seen: 100, pc_name: "OFFICE-PC" } })`):
  - `"summary names what needs a look"`: `summary(rows)` deep-equals `{ pill: "2 need a look", tone: "bad", sentence: "Office PC is offline. Tools is not working." }` (order of `needsLook` = row order: PCs come before custom connectors).
  - `"one needs a look"`: only the offline PC → `{ pill: "1 needs a look", tone: "attn", sentence: "Office PC is offline." }`.
  - `"sample data and turned off are fine"`: `build({ drive: { mode: "sample", connected: true, files: null, sheets: 0 } })` with WhatsApp on `status: "demo"` and Chrome `enabled: 0` → `{ pill: "All working", tone: "ok", sentence: "" }`.

- [ ] **Step 2: Run** `npm test` — Expected: the three FAIL (`summary` is not exported).

- [ ] **Step 3: Implement** `needsLook` and `summary` (sentence: `${name} is ${label.toLowerCase()}.` joined by a space; tone `bad` if any row is Not working, else `attn`).

- [ ] **Step 4: Run** `npm test` — Expected: all pass.

- [ ] **Step 5: Page.** `Pill`: `h-6 rounded-full border border-line bg-surface px-2.5 text-[12px] font-medium`, text in the tone colour (`muted` → `text-ink-2`), a 6px dot in the tone colour, or a `Check` icon when `check`. Connectors rows: the line under the name shows `source · fact` only; a `Pill` (with `check` for "Connected") sits right of the text and left of the ⋯ menu; on a phone the name and line truncate first. Above the list: "Your connectors" (`text-[15px] font-semibold`) with `<Pill>` from `summary(rows)` (no dot for "All working": `check`), and the sentence under it in `text-ink-2` when not empty. The details dialog shows the `Pill` and the `source · fact` line at its top.

- [ ] **Step 6: Browser check:** update `check_connectors.js` (the Drive line is now `Built in · Sample folder` and its pill says `Sample data`); rerun it and `check_fixes.js`; at 375px every ⋯ button is inside the screen. Expected: all pass.

- [ ] **Step 7: Run** `npm test && npx tsc --noEmit && npx eslint src`, commit `git commit -m "Connectors: status pills and a summary line"`

### Task 5: Logo, icons, desktop start page and Chrome side panel

**Files:**
- Modify: `apps/web/src/components/Sidebar.tsx` (`Logo` colours), `apps/web/src/app/icon.svg`, `apps/desktop/start.html`, `apps/desktop/bsm.ico`, `apps/chrome_extension/panel.html`, `apps/web/public/bsm-ai-chrome.zip`
- Test: `apps/web/tests/theme.test.mjs` (add)

- [ ] **Step 1: Write the failing test** `"other screens are light"`: `../desktop/start.html` and `../chrome_extension/panel.html` (paths from `apps/web`) contain none of `color-scheme: dark`, `#15161a`, `#0b0d12`, `#13161d`, `#f0c040`; `src/app/icon.svg` contains none of `#1d5fd6`, `#6fa2ff`.

- [ ] **Step 2: Run** `npm test` — Expected: FAIL naming the three files.

- [ ] **Step 3: Implement:** `Logo` and `icon.svg`: same shapes, the orb in greens (light `#cfe3d8`, mid accent `#1f4a3a`, dark `#123326`), the silk thread light. `start.html`: paper background, ink text, title in `Georgia, serif`, button `#1f4a3a` with white text, message colours from the palette (`bad` for errors). `panel.html`: `color-scheme: light` and the palette values for its variables. Then `cd apps/chrome_extension && node make-zip.js`. `bsm.ico`: render `icon.svg` to a 256px PNG with Playwright (scratchpad), then Pillow `img.save("bsm.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])`.

- [ ] **Step 4: Run** `cd apps/web && npm test`, `cd apps/chrome_extension && npm test`, `cd apps/desktop && python -m pytest -q tests` (or `uv run --with pytest …` as the repo does) — Expected: all pass.

- [ ] **Step 5: Commit** `git commit -m "Green logo, light desktop start page and Chrome side panel"`

### Task 6: Whole-app check and suites

**Files:** none in the repo (scratchpad script and screenshots).

- [ ] **Step 1: Run the app** on sample data: API `DATABASE_URL=postgresql://postgres:postgres@localhost:5432/bsm_ui GDRIVE_SAMPLE=1 CORS_ORIGINS=http://localhost:3000 APP_PASSWORD= GOOGLE_CLIENT_ID= ADMIN_EMAILS= uv run uvicorn app.main:app --port 8000` (in `apps/api`), web `NEXT_PUBLIC_API_URL=http://localhost:8000 npx next dev --port 3000` (in `apps/web`).

- [ ] **Step 2: Browser check of every page** (`/`, `/plugins`, `/skills`, `/sheet-changes`, `/artifacts`, `/fms`, `/fms?tab=score`, `/access`, `/reports`, `/memory`, `/models`, `/usage`, `/logs`, `/bots`, `/login`) at 1280×900 and 375×812: no page errors; no visible element larger than 10,000 px² whose computed background luminance is below 0.2 (dark leftovers); at 375px `scrollWidth <= 375`; a conversation renamed to a 120-character title shows on one line in the panel; Tab to the first rail link shows an outline in the accent colour. Expected: all pass. Save screenshots of each page (desktop, and phone for `/`, `/plugins`, `/fms`) at `deviceScaleFactor: 2`.

- [ ] **Step 3: Full suites:** `cd apps/web && npm test && npx tsc --noEmit && npx eslint src && npm run build`; `cd apps/api && DATABASE_URL=postgresql://postgres:postgres@localhost:5432/bsm_test uv run pytest -q`; `cd apps/chrome_extension && npm test`; desktop tests. Expected: all pass.
