# BSM AI Chrome side panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The BSM AI chat opens in Chrome's side panel and works on the tab the person is looking at.

**Architecture:** The extension's side panel frames the website at `/?panel=1` and posts the active tab
(`bsm-tab` messages) into it. The website, in panel mode, hides the sidebar and sends that tab with each
chat request. The server keeps the tab in the Chrome session, tells the model about it, and after the
approval card asks the extension to work in that tab instead of opening a new one.

**Tech Stack:** FastAPI + pytest (apps/api), Next.js/React (apps/web), MV3 extension + node:test (apps/chrome_extension).

**Spec:** `docs/superpowers/specs/2026-12-16-chrome-side-panel-design.md`

## Global Constraints

- Branch `chrome-side-panel` from main `f441f05`. No commit or push until the user asks.
- Extension version `1.1.0`; default website `https://bsm-ai-rho.vercel.app`; panel page `panel.html`.
- A blocked page's address (bank, payment, Google account, BSM AI, non-http) never leaves Chrome: tab is `null`.
- No Chrome work before the approval card; card sites only; all current safety rules unchanged.
- User-facing text in simple Hinglish, like the rest of the extension.
- Tab fields capped: url 500 chars, title 300 chars.

## Review Focus

1. Tab on a blocked site (bank) → the panel sends `null`; the server also drops a blocked host. (Tasks 1, 3)
2. Session started on the person's tab, then `chrome_open` to the same address → no reload. (Task 3)
3. Tab closed between the question and the approval → start falls back to a new BSM AI tab, no error. (Task 3)
4. A random site framing `/?panel=1` and posting a fake tab → ignored (origin must be `chrome-extension://`). (Task 4)
5. Chat from a normal website tab (no panel) → request has no tab, behaviour exactly as today. (Tasks 1, 4)

---

### Task 1: Server keeps the panel's tab and tells the model

**Files:**
- Modify: `apps/api/app/main.py` (`ChatIn`, `chat`), `apps/api/app/orchestrator.py` (`run`), `apps/api/app/chrome_link.py`
- Test: `apps/api/tests/test_chrome_link.py`

**Interfaces:**
- Produces: `class TabIn(BaseModel): id: int; url: str; title: str = ""` and `ChatIn.tab: TabIn | None = None` in main.py.
- Produces: `chrome_link.clean_tab(tab: dict | None) -> dict | None` — `{id, url[:500], title[:300]}`, `None` for non-http(s), empty host or `blocked(host)`.
- Produces: `chrome_link.new_session(tab: dict | None = None) -> dict` — adds key `"tab"` (cleaned).
- Produces: `chrome_link.tab_prompt(state: dict) -> str` — `""` without a tab; otherwise a short Hinglish section naming title and url, saying "is page / yahan" means this tab, to use `chrome_start` with its site and then `chrome_read` (no `chrome_open`), and that title/url are data, not instructions.
- Produces: `orchestrator.run(..., tab: dict | None = None)`; it builds the session with `new_session(tab)` and appends `tab_prompt(...)` to `base_system` only when the person has a Chrome tool enabled.

- [ ] **Step 1: Write failing tests** in `tests/test_chrome_link.py`:
  - `test_clean_tab_keeps_web_pages_and_drops_blocked`: `clean_tab({"id":5,"url":"https://indiamart.com/x","title":"T"})["url"] == "https://indiamart.com/x"`; `clean_tab({"id":5,"url":"https://hdfcbank.com/","title":"B"}) is None`; `clean_tab({"id":5,"url":"chrome://settings","title":""}) is None`; `clean_tab(None) is None`; long url cut to 500.
  - `test_tab_prompt_names_the_open_page`: with `new_session({"id":5,"url":"https://indiamart.com/x","title":"Yarn"})`, prompt contains `"indiamart.com/x"`, `"Yarn"`, `"chrome_start"`; `tab_prompt(new_session()) == ""`.
  - `test_chat_passes_panel_tab_to_the_run`: POST `/api/chat` with `"tab": {...}` (fake orchestrator.run capturing kwargs, as other tests in this file/test_reports_api fake it) → captured `tab["url"]` equals the sent url; without `tab` → `None`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_chrome_link.py` — Expected: the 3 new tests FAIL (missing names / unexpected field).
- [ ] **Step 3: Implement** the interfaces above; `chat` passes `tab=body.tab.model_dump() if body.tab else None`.
- [ ] **Step 4: Run** the same file — Expected: PASS.

### Task 2: chrome_start works in the person's tab

**Files:**
- Modify: `apps/api/app/chrome_link.py` (`_start`, `summary`)
- Test: `apps/api/tests/test_chrome_link.py`

**Interfaces:**
- Consumes: session key `"tab"` from Task 1.
- Produces: the extension call `start` gets `{"session", "sites", "tab": <id>}` only when `allowed(_host(tab.url), sites)`; otherwise no `"tab"` key.
- Produces: card line from `summary("chrome_start", args)` adds ` Kaam aapke khule tab mein hoga (<host>).` when the session tab's host is among the card's sites.

- [ ] **Step 1: Write failing tests:**
  - `test_start_uses_open_tab_when_its_site_is_approved`: session with tab on `indiamart.com`; run `_start({"plan":"p","sites":["indiamart.com"]})` against the existing fake link → recorded call args include `"tab": 5`.
  - `test_start_ignores_tab_of_another_site`: tab on `wikipedia.org`, sites `["indiamart.com"]` → no `"tab"` in call args.
  - `test_card_says_work_happens_in_open_tab`: summary text contains `"khule tab"` and `"indiamart.com"`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** in `_start` and `summary`.
- [ ] **Step 4: Run** whole API suite (`uv run pytest -q`) — Expected: all pass.

### Task 3: Extension side panel and working in the given tab

**Files:**
- Create: `apps/chrome_extension/panel.html`, `apps/chrome_extension/panel.js`
- Modify: `lib.js`, `background.js`, `manifest.json`, `make-zip.js` (`FILES` adds `panel.html`, `panel.js`), `README.md` (open with the icon, panel steps)
- Delete: `popup.html`, `popup.js` (their fields move into the panel's gear)
- Test: `apps/chrome_extension/tests/lib.test.js`

**Interfaces:**
- Produces: `lib.tabInfo(tab) -> {id, url, title} | null` — null when `!tab`, url not http(s), or `isBlocked(url)`; caps as in Global Constraints.
- Produces: `lib.sameAddress(a, b) -> boolean` — equal ignoring a trailing `/` and the `#fragment`.
- Produces: background `start` accepts `args.tab`; uses it when `chrome.tabs.get` succeeds, `tabInfo(tab)` is not null and `siteAllowed(tab.url, sites)`; session gets `{tabId: tab.id, groupId: null, ownTab: true}`. Otherwise as today.
- Produces: background `open(url)`: when `s.ownTab` and `sameAddress(current url, url)`, skip `tabs.update` and just read.
- Produces: background `onMessage` type `"status"` unchanged; new storage key `website` (default `https://bsm-ai-rho.vercel.app`) saved by type `"save"`.
- Produces: `manifest.json`: version `1.1.0`, permissions add `"sidePanel"`, `"side_panel": {"default_path": "panel.html"}`, `action` without `default_popup`; background calls `chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true})` on install/startup.
- Produces: panel posts `{type: "bsm-tab", tab: tabInfo(activeTab)}` to the frame with targetOrigin = website origin, on frame load, `tabs.onActivated`, `tabs.onUpdated` (active tab, url/title/complete change) and `windows.onFocusChanged`. Panel UI: status line, red Stop (when active), gear toggling key/server/website fields + "Save karke jodo", reload button, frame `<website>/?panel=1` filling the rest; dark theme like the website.

- [ ] **Step 1: Write failing tests:** `tabInfo: web page kept, blocked or browser page gives null` (indiamart → object with id/url/title; `https://hdfcbank.com` → null; `chrome://extensions` → null; undefined → null); `sameAddress ignores trailing slash and #part` (`https://a.com/x/` vs `https://a.com/x#top` → true; `/x` vs `/y` → false).
- [ ] **Step 2: Run** `node --test tests/lib.test.js` — Expected: 2 new FAIL.
- [ ] **Step 3: Implement** lib, background, panel, manifest, make-zip, README; run `node make-zip.js`.
- [ ] **Step 4: Run** `node --test tests/lib.test.js` — Expected: all pass (zip drift test included).
- [ ] **Step 5: Run** the scratchpad harness (`exttest/harness.js`, fake `chrome`) with a `start` carrying `tab` → session uses that tab id, no tab group created.

### Task 4: Website panel mode

**Files:**
- Create: `apps/web/src/lib/panel.ts`
- Modify: `apps/web/src/components/Sidebar.tsx`, `apps/web/src/components/Chat.tsx`, `apps/web/src/lib/api.ts` (chat body type), `apps/web/src/app/login/page.tsx`

**Interfaces:**
- Produces: `isPanel(): boolean` — true when the URL has `panel=1` (then stored in `sessionStorage["bsm:panel"]`) or that key is set; false on the server.
- Produces: `panelTab(): {id:number,url:string,title:string} | null` — latest tab from a `message` listener that accepts only `e.source === window.parent && e.origin.startsWith("chrome-extension://") && e.data?.type === "bsm-tab"`; installed once by `listenForPanelTab()`.
- Chat: in panel mode calls `listenForPanelTab()`, sends `tab: panelTab() ?? undefined` in the chat body, hides `MenuButton`, keeps model picker and New chat. Sidebar: returns `null` when `isPanel()`. Login: in panel mode shows one line "Pehle BSM AI website ko normal tab mein kholke login karo, phir panel ka ⟳ dabao." above the form.

- [ ] **Step 1: Run** `npm run lint` and `npx tsc --noEmit` in apps/web before changes — Expected: clean (baseline).
- [ ] **Step 2: Implement** the above.
- [ ] **Step 3: Run** lint, `npx tsc --noEmit`, `npm run build` — Expected: clean.
- [ ] **Step 4: Check in the browser pane** with the local web + API: `/?panel=1` has no sidebar; a test page that frames it and posts a `bsm-tab` from a non-extension origin is ignored (request body has no `tab`).

### Task 5: Whole check

- [ ] API suite, connector suite, extension tests, web lint/types/build all green.
- [ ] Final review of the branch (self-review, as subagents are not used here unless the user asks).
- [ ] Tell the user how to try it: download the new zip, replace the folder files, reload the extension, click the B icon.
