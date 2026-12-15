# BSM AI Chrome extension Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** BSM AI can read and act in the signed-in person's own Chrome through a paired extension, with approval cards.

**Architecture:** A Manifest V3 extension dials in to `/api/chrome/connect` (same call/result protocol as `office_pc.py`). A new server module `chrome_link.py` keeps per-person links, a per-question Chrome session (ContextVar, like `office_pc.SCREEN`) and the agent tools. The orchestrator gains image tool results and Chrome limits.

**Tech Stack:** FastAPI + Postgres (server), plain JS MV3 extension with `node --test` for its pure functions, Next.js (Connectors page).

**Spec:** `docs/superpowers/specs/2026-12-15-chrome-extension-design.md`

## Global Constraints

- All Chrome tools `claude_only=True`, plugin id `chrome`; plugin row "Chrome control", category "Browser", **enabled=0 by default**; only an admin may switch it.
- Keys `bsmcr_` + `secrets.token_urlsafe(32)`, only SHA-256 stored, shown once; close code 4401 for a bad/removed key.
- Only Google-login users (non-empty `CURRENT_USER`) can pair and get Chrome tools; a person's tools reach only their own devices.
- Session limits = `SCREEN_MAX_STEPS`, `SCREEN_MAX_SECONDS`, `SCREEN_MAX_COST_INR`.
- Read caps: text 15 000 chars, 300 elements.
- No commits/pushes until the owner asks. Hinglish user-facing copy.

## Review Focus

1. Another person's Chrome: a run for user A must never call user B's link (test: B online, A paired-offline → OFFLINE, B's fake gets nothing).
2. Tools after Stop: extension sends `stopped`; next call refused until a new approved `chrome_start` (test in Task 1).
3. `chrome_open` to an unapproved or blocked host (bank, BSM AI site) refused server-side before the extension is called (test).
4. A final click whose button text no longer matches: extension refuses (Node test on `textMatches`).
5. Typing into password/OTP/card fields refused by the extension (Node test on `isSecretField`).

---

### Task 1: Server — `chrome_link.py`, routes, orchestrator

**Files:**
- Create: `apps/api/app/chrome_link.py`, `apps/api/tests/test_chrome_link.py`
- Modify: `apps/api/app/main.py` (routes, init, plugin toggle admin gate), `apps/api/app/store.py` (plugin row), `apps/api/app/tools.py` (`enabled_tools` adds `chrome_link.agent_tools(user_email)`), `apps/api/app/orchestrator.py` (session set per run, limits, image results, approval summaries)

**Interfaces (produces):**
- `chrome_link.init() -> None` (table `chrome_devices(id, user_email, name, key_hash, created_at, last_seen, revoked)`, APP_TABLES)
- `create_device(email: str, name: str) -> {"id","name","key"}`; `list_devices(email: str | None) -> list[dict]` (None = all, admin); `revoke_device(device_id, email | None) -> bool`; `device_for_key(key) -> dict | None`
- `async serve(ws)`: accept, first msg `{"type":"hello","key","browser","version"}` within 10 s; messages `ping`→`pong`, `result`/`error` answer calls, `stopped {session}` marks that session stopped.
- Server→extension calls: `{"type":"call","id","tool","args"}`; tools `start{session,sites}`, `open{session,url}`, `read{session,query}`, `click{session,ref}`, `type{session,ref,text,clear}`, `select{session,ref,value}`, `scroll{session,direction}`, `key{session,key}`, `screenshot{session}`, `final_click{session,ref,button_text}`, `stop{session}`.
- `SESSION: ContextVar[dict|None]`; `new_session() -> {"id","device":None,"sites":[],"stopped":False}`
- `agent_tools(email: str) -> list[Tool]`: empty unless email has a non-revoked device. Names `chrome_start`, `chrome_open`, `chrome_read`, `chrome_click`, `chrome_type`, `chrome_select`, `chrome_scroll`, `chrome_key`, `chrome_screenshot`, `chrome_final_click`. Approval: `chrome_start`, `chrome_final_click` (both `fixed_input`).
- `hosts(sites: list[str]) -> list[str]`; `blocked(host: str) -> bool`; `allowed(host, sites) -> bool` (exact or subdomain).
- Routes: `POST /api/chrome/devices {name}` (Google user; 400 for password login), `GET /api/chrome/devices`, `DELETE /api/chrome/devices/{id}` (own, admin any), `WS /api/chrome/connect`.
- Orchestrator: a tool result dict with `"image"` (base64 JPEG) goes to the model as an image block + the rest as text; the UI event gets `thumb` instead of `image`.

- [ ] **Step 1: Failing tests** in `tests/test_chrome_link.py` (db, fake extension via `client.websocket_connect`):
  `test_pairing_key_once_hash_only`, `test_password_login_cannot_pair` (400), `test_hello_with_bad_key_closes_4401`,
  `test_tools_only_for_owner` (A gets tools, B with no device gets none), `test_start_needs_approval_and_tools_refused_without_session`,
  `test_start_calls_only_own_chrome` (Review 1), `test_open_refuses_unapproved_and_blocked_hosts` (Review 3: "hdfcbank.com", "bsm-ai-rho.vercel.app"),
  `test_stopped_session_refuses_next_call` (Review 2), `test_read_result_is_marked_as_data`, `test_screenshot_reaches_model_as_image` (orchestrator with fake provider),
  `test_chrome_switch_admin_only`, `test_chrome_off_by_default`.
- [ ] **Step 2:** `uv run pytest -q tests/test_chrome_link.py` → FAIL (module missing).
- [ ] **Step 3:** Implement as above; reuse `office_pc.Link` for call/answer/fail_all (import it, don't copy). OFFLINE copy: "Aapka Chrome extension juda nahi hai: Chrome kholo aur extension ka popup dekho."
- [ ] **Step 4:** `uv run pytest -q` → all pass.

### Task 2: Extension `apps/chrome_extension`

**Files:** `manifest.json` (MV3; permissions `tabs`, `tabGroups`, `scripting`, `storage`; host_permissions `<all_urls>`; minimum_chrome_version 116), `background.js` (WebSocket, reconnect, call dispatcher, session + tab group), `content.js` (snapshot, actions, banner, injected on demand), `lib.js` (pure functions, ES module, also loaded by content via `importScripts`-free copy: content reads `globalThis.BSM_LIB`), `popup.html/js` (server URL, key, status, Stop), `README.md`, `tests/lib.test.mjs`, `package.json` (`"test": "node --test tests"`).

**Interfaces (lib.js, pure):**
- `hostOf(url) -> string`; `isBlocked(url) -> boolean` (chrome://, edge://, chrome web store, accounts.google.com, myaccount.google.com, BSM AI hosts, banks/payments list)
- `isSecretField({type, autocomplete, name, id, label}) -> boolean`
- `isFinal({tag, type, text, inForm, formHasSearch}) -> boolean` (final words list incl. Hinglish)
- `textMatches(actual, expected) -> boolean` (case/space-insensitive contains)
- `isSearchField({type, role, name, id, placeholder}) -> boolean` (Enter allowed only here)
- `clip(text, n) -> string`

- [ ] **Step 1:** Failing Node tests for each function incl. Review 4 and 5 cases.
- [ ] **Step 2:** `node --test tests` → FAIL.
- [ ] **Step 3:** Implement lib, then background/content/popup on top of it.
- [ ] **Step 4:** `node --test tests` → pass; load content.js + lib.js into a local test page in the preview browser and run read/click/type/guards by hand (snapshot refs, password refusal, banner).

### Task 3: Website — Connectors "Chrome" card, zip, labels

**Files:** `apps/web/src/lib/api.ts` (types + calls), new `apps/web/src/components/ChromeCard.tsx`, Connectors page (render card), `RunTrace.tsx` labels, `apps/web/scripts/zip-extension.mjs` + `prebuild` script writing `public/bsm-ai-chrome.zip`, `.github/workflows` job running the extension tests.

- [ ] Card: install steps + download link; **Chrome jodo** (name → key shown once with copy button); list own Chromes (online/last seen, Remove); for password-login: "Google se login karke Chrome jodo".
- [ ] `npx tsc --noEmit`, `npx eslint src`, `npx next build`; browser check of the card on the preview.

### Task 4: Docs and checks

- [ ] `docs/DEPLOY.md` section "Chrome extension" (switch, install, Stop, what is blocked).
- [ ] All suites: API, connector, extension Node tests, web build. Self-review of the diff against Review Focus.
