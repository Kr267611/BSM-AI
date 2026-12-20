# Connect Chrome Without a Key Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Connect this Chrome" button in the side panel that gets a Chrome key from the signed-in chat frame, so nobody copies a key.

**Architecture:** The panel asks its chat frame with `postMessage({type: "bsm-pair"})`; the web app (in panel mode) checks the sender is the BSM AI extension's fixed origin, calls the existing `POST /api/chrome/devices`, and posts `{type: "bsm-key", key}` or `{type: "bsm-key", error}` back to that origin only; the panel saves the key through the background's existing `save` message.

**Tech Stack:** Chrome MV3 extension (plain JS, `node --test`), Next.js 16 web app (pure `.ts` modules tested with `npm test`), FastAPI unchanged.

**Spec:** `docs/superpowers/specs/2026-12-20-chrome-connect-button-design.md`

## Global Constraints

- Extension ID `oagfbncmihdlcaafmlibdjljbfcoaaej`, fixed by `manifest.json` `key`; version `1.3.0`.
- The web app posts a key only to `chrome-extension://oagfbncmihdlcaafmlibdjljbfcoaaej`, only after a `bsm-pair` request from `window.parent` with that origin.
- The panel accepts `bsm-key` only from its frame's `contentWindow` and the website origin.
- No new API route. UI text plain English. Rebuild the zip with `node make-zip.js`.

## Review Focus

1. Another extension frames the site with `?panel=1` and sends `bsm-pair`: no key leaves the page.
2. The chat frame is on the login page or signed in with the setup password: the panel shows a clear reason, not a spinner forever.
3. A person clicks the button twice quickly: at most one request in flight.
4. The old extension (other ID) still installed: it keeps working with its pasted key.

---

### Task 1: Extension side

**Files:** Modify `apps/chrome_extension/manifest.json`, `lib.js`, `panel.html`, `panel.js`, `README.md`; Test `apps/chrome_extension/tests/lib.test.js`; rebuild `apps/web/public/bsm-ai-chrome.zip`.

**Interfaces — Produces (lib.js):**
- `needsPairing(status: string, hasKey: boolean): boolean` — true when there is no key, or the status starts with "The key is wrong" or "This key is now in use".
- `pairAnswer(data, origin: string, website: string): {key: string} | {error: string} | null` — null unless `origin` equals the website's origin and `data.type === "bsm-key"`; `{key}` when `data.key` is a string starting `bsmcr_`; otherwise `{error}` with `data.error` (clipped to 200) or a default text.

- [ ] Step 1: failing tests in `lib.test.js` for both functions (wrong origin → null; other type → null; good key; error text; no key and no error → default error) and a manifest test: version `1.3.0` and `key` present.
- [ ] Step 2: `npm test` — FAIL (functions missing).
- [ ] Step 3: implement; `panel.html` gets `<button id="connect" class="hidden">Connect this Chrome</button>` under the header; `panel.js` shows it when `needsPairing`, on click posts `{type: "bsm-pair"}` to the frame (website origin), status "Connecting this Chrome…", waits up to 15 s for `bsm-key`, saves via `save`, shows the error or "The chat did not answer: sign in with Google in the chat below, then try again." on timeout; manifest `key` + version; README install steps.
- [ ] Step 4: `npm test` PASS; `node make-zip.js`.

### Task 2: Web side

**Files:** Create `apps/web/src/lib/extension.ts`; Modify `apps/web/src/lib/panel.ts`, `apps/web/src/app/plugins/page.tsx` (instructions text); Test `apps/web/tests/extension.test.mjs`.

**Interfaces — Produces (extension.ts, pure):**
- `EXTENSION_ID = "oagfbncmihdlcaafmlibdjljbfcoaaej"`, `EXTENSION_ORIGIN = "chrome-extension://" + EXTENSION_ID`.
- `isPairRequest(fromParent: boolean, origin: string, data: unknown): boolean`.
- `deviceName(platform: string | undefined): string` — `"Chrome on Windows"`, or `"Chrome"` when empty.

- [ ] Step 1: failing tests: `isPairRequest` true only for parent + exact origin + type `bsm-pair`; `deviceName`; and the ID computed from `../chrome_extension/manifest.json` `key` (sha256 of the DER, first 32 hex chars mapped 0-f → a-p) equals `EXTENSION_ID`.
- [ ] Step 2: `npm test` FAIL. Step 3: implement; `panel.ts` `listenForPanelTab` also answers `bsm-pair` by `post("/api/chrome/devices", {name})` and posting `{type: "bsm-key", key}` or `{type: "bsm-key", error}` to `EXTENSION_ORIGIN`; Connectors text says to click **Connect this Chrome** in the panel (pasting a key still works).
- [ ] Step 4: `npm test && npx tsc --noEmit && npx eslint src && npm run build` PASS.

### Task 3: Browser check

- [ ] Load the unpacked extension (from the rebuilt zip) in Chromium against local servers with a signed-in Google test user; click **Connect this Chrome**; expect "Connected (Chrome on …)" and a new device row; a page from another origin posting `bsm-pair` gets no key; setup-password login shows the reason. Run API, web, extension and desktop suites.
