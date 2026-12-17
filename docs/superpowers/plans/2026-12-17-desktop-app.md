# BSM AI Desktop App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Windows app (`BSM-AI-Setup.exe`) that shows the BSM AI website, pairs the PC to the signed-in person
with no key handling, wakes on "Hey BSM" or Ctrl+Shift+Space into voice mode, and runs quick PC commands
(open app / file / website) without screenshots.

**Architecture:** A Python app (`apps/desktop`) with a pywebview (WebView2) window, a pystray tray icon, and the
existing `apps/pc_connector` running in-process on a thread. Pairing uses the native-app OAuth pattern
(browser + loopback + PKCE) against two new API routes. Voice reuses the website's voice mode; the app adds an
offline Vosk wake listener and a page bridge. Built with PyInstaller + Inno Setup on a GitHub Actions tag.

**Tech Stack:** Python 3.12, pywebview 5 (EdgeChromium), pystray, pynput, vosk + sounddevice, ctypes (DPAPI,
mutex, click-through), tkinter (border), PyInstaller, Inno Setup 6; FastAPI + Postgres (api); Next.js 16 (web).

**Spec:** `docs/superpowers/specs/2026-12-16-bsm-ai-desktop-app-design.md` (extended 2026-12-17 with voice and
quick commands).

## Global Constraints

- Branch `desktop-app` (based on `docs-architecture`). Do not commit or push unless the user says so in chat;
  where a step says "Commit", record it in the ledger instead until then.
- Windows 10/11 only; installer per-user, no admin rights; nothing on disk in plain text that is a secret
  (device key, login token): DPAPI (current user) in `%APPDATA%\BSM AI\`.
- No audio leaves the PC before the wake phrase or hotkey. The wake listener is offline.
- `open_url` needs the approval card (`read_only: False`); `open_app`, `find_files`, `open_file` don't.
- All PC tools stay Claude-only (server rule unchanged).
- UI text is simple Hinglish; code and comments plain English. Repo is public: no company names of people,
  sheet links or emails; tests use `ramesh@`, `suresh@`, `boss@bhaskarsilkmills.in`.
- Production URLs: web `https://bsm-ai-rho.vercel.app`, API `https://bsm-ai.onrender.com`; the app reads
  `BSM_WEB_URL`, `BSM_API_URL`, `BSM_PC_SERVER` to point at local servers for testing.
- Desktop download URL (fixed asset name so "latest" works):
  `https://github.com/Kr267611/BSM-AI/releases/latest/download/BSM-AI-Setup.exe`. First version `0.1.0`.
- API tests: from `apps/api`,
  `PYTHONIOENCODING=utf-8 DATABASE_URL=postgresql://postgres@localhost:5433/bsm UV_PROJECT_ENVIRONMENT=C:/Users/COM15/AppData/Local/Temp/claude/s/335212666137/scratchpad/apivenv uv run pytest -q -p no:cacheprovider`
  (wipes the local preview DB). Connector tests: from `apps/pc_connector`,
  `uv run --no-project --python 3.12 --with-requirements requirements.txt --with pytest pytest -q tests`.
  Desktop tests: from `apps/desktop`,
  `uv run --no-project --python 3.12 --with-requirements ../pc_connector/requirements.txt --with pytest pytest -q tests`.
  Web: from `apps/web`, `npx tsc --noEmit -p .`, `npx eslint src`, `npm run build`.
- Desktop modules import pywebview, pystray, pynput, vosk, sounddevice, winreg only inside the functions that
  use them, so the tests need only pytest + the connector's requirements.

## Review Focus

- Login expires or is revoked while the app is open: the website must not show the Google/password login
  inside the window (Google refuses embedded sign-in); the app shows its own "Dobara jodo" page. (Tasks 3, 8)
- No microphone, or the microphone is busy (a call): the app keeps running, the hotkey still works, the tray says
  why, and the listener retries every 30 s. (Task 7)
- Huge Desktop/Documents/Downloads or OneDrive folders: `find_files` stops after 20,000 entries and says there
  may be more, instead of hanging the chat. (Task 4)
- The person approves the link while signed in to a different Google account: the `/link` page names the
  account in the question, so they can cancel. (Task 2)
- Esc Esc pressed when BSM AI is not using the screen: nothing breaks, the tray says nothing is running. (Task 6)

---

### Task 1: Pairing link and desktop version (API)

**Files:**
- Create: `apps/api/app/pc_link.py`
- Modify: `apps/api/app/main.py` (lifespan: `pc_link.init()` after `office_pc.init()`; three routes),
  `apps/api/app/auth.py` (`OPEN_PATHS` += `/api/pc/link/exchange`, `/api/desktop/version`)
- Test: `apps/api/tests/test_pc_link.py` (`pytestmark = pytest.mark.db`, cleanup like `test_personal_pc.py`)

**Interfaces:**
- Produces:
  - `pc_link.LIFE = 300`, `pc_link.MAX_OPEN = 5`, `pc_link.DESKTOP_VERSION = "0.1.0"`,
    `pc_link.DESKTOP_URL` (Global Constraints)
  - `class LinkError(Exception)` with `.status: int`, `.message: str`
  - `init() -> None`: `CREATE TABLE IF NOT EXISTS pc_links (code_hash TEXT PRIMARY KEY, challenge TEXT,
    user_email TEXT, pc TEXT, created_at DOUBLE PRECISION)` (only the SHA-256 of the code is stored)
  - `start(email: str, challenge: str, pc: str) -> str`: challenge must match `[A-Za-z0-9_-]{43}`; pc is one line,
    trimmed, 1–60 chars; deletes expired rows; ≥ `MAX_OPEN` open links for the email → `LinkError(429,
    "Bahut saare link khule hain. 5 minute baad dobara koshish karo.")`; returns `secrets.token_urlsafe(32)`.
  - `exchange(code: str, verifier: str) -> dict` → `{"device_id", "device_key", "token", "email", "name"}`.
    Any found code is deleted on use (right or wrong verifier). Refusals: `LinkError(400, "Link purana ya galat
    hai. BSM AI app mein dobara 'Is PC ko jodo' dabao.")` when missing, older than `LIFE`, or
    `base64url_nopad(sha256(verifier)) != challenge`. Device: `office_pc.create_device(name, owner=email)`,
    name `f"{first} ka PC ({pc})"` where `first` is the first word of `users.name`, else the email's local part
    capitalised. Token: `auth.make_token(email)[0]`.
  - Routes: `POST /api/pc/link {challenge, pc}` (needs a Google login: `_user(request)` empty →
    400 "PC jodne ke liye Google se login karo.") → `{"code"}`; `POST /api/pc/link/exchange {code, verifier}`;
    `GET /api/desktop/version` → `{"version", "url"}`. `LinkError` → `HTTPException(e.status, e.message)`.

- [ ] **Step 1: Write the failing tests** — `test_link_needs_google_login` (password login → 400, no token → 401);
  `test_exchange_pairs_personal_pc_and_logs_in` (verifier `"v" * 64`, challenge from it; exchange →
  `auth.token_user(token) == "ramesh@bhaskarsilkmills.in"`, `office_pc.device_for_key(key)["id"] == device_id`,
  `owner_of(device_id) == email`, `name == "Ramesh ka PC (OFFICE-PC1)"`, key starts `"bsmpc_"`);
  `test_wrong_verifier_refused_and_code_spent` (wrong → 400, then right → 400);
  `test_second_exchange_refused`; `test_link_older_than_five_minutes_refused` (monkeypatch `pc_link.time.time`
  +301 s); `test_sixth_open_link_refused` (429); `test_bad_challenge_and_pc_refused` (challenge `"abc"`,
  pc `"a\nb"` → 400); `test_code_is_not_stored` (no `pc_links` row contains the code);
  `test_exchange_and_version_work_without_login` (version → 200 with `version == "0.1.0"` and `url`).
- [ ] **Step 2: Run** `... pytest -q tests/test_pc_link.py` — Expected: FAIL (`No module named 'app.pc_link'`).
- [ ] **Step 3: Implement** `pc_link.py`, the routes and `OPEN_PATHS`.
- [ ] **Step 4: Run** the file, then the whole API suite — Expected: all pass.
- [ ] **Step 5: Commit** `apps/api/app/pc_link.py apps/api/app/main.py apps/api/app/auth.py apps/api/tests/test_pc_link.py` — "Add PC pairing link for the desktop app".

### Task 2: `/link` page and the app download button (web)

**Files:**
- Create: `apps/web/src/app/link/page.tsx`
- Modify: `apps/web/src/lib/api.ts`, `apps/web/src/components/Sidebar.tsx` (hide on `/link` like `/login`, line ~347),
  `apps/web/src/app/plugins/page.tsx` (Computer control card)

**Interfaces:**
- Consumes: Task 1 routes.
- Produces: `linkPc(challenge: string, pc: string): Promise<{ code: string }>`,
  `desktopVersion(): Promise<{ version: string; url: string }>` in `api.ts`.

- [ ] **Step 1: Write the page.** Reads `port` (digits, 1024–65535), `challenge`, `pc` with `useSearchParams` inside
  `<Suspense>`. Bad params → "Ye link adhoora hai. BSM AI app se dobara 'Is PC ko jodo' dabao." No Google login
  (`getUserEmail() === ""`) → "PC jodne ke liye Google se login karo." + button to
  `/login?next=<this path+query>`. Otherwise the question
  "BSM AI app ko is computer (<pc>) pe apne account (<email>) se jodo?" with **Haan, jodo** / **Cancel**.
  Haan → `linkPc` → `window.location.href = "http://127.0.0.1:<port>/done?code=<encoded>"`; then show
  "Ho gaya. BSM AI app pe wapas jao." Cancel → `.../done?cancel=1`. Errors show the server's message.
- [ ] **Step 2: Connectors card.** In the Computer control card the main button becomes **BSM AI app download karo**
  (href = `desktopVersion().url`, version shown small); the existing zip steps and "Mera PC jodo" move inside
  `<details><summary>Bina app ke (advanced)</summary>…</details>`.
- [ ] **Step 3: Check** `npx tsc --noEmit -p .`, `npx eslint src`, `npm run build` — Expected: clean, `/link` in the
  route list.
- [ ] **Step 4: Browser check** (preview servers `api` + `web`). Make a Google-shaped token from `apps/api`:
  `uv run python -c "from app import auth; print(auth.make_token('ramesh@bhaskarsilkmills.in')[0])"` (same
  `.env`), put it in `localStorage` `bsm:token` and `bsm:email`, open
  `/link?port=50123&challenge=<43 chars>&pc=TEST-PC`. Expected: the question names `TEST-PC` and the email;
  **Haan, jodo** navigates to `http://127.0.0.1:50123/done?code=…`. With only the password login: the
  "Google se login karo" message. Connectors card shows the download button.
- [ ] **Step 5: Commit** the four files — "Add /link page and desktop download button".

### Task 3: Page ↔ app bridge (web)

**Files:**
- Create: `apps/web/src/lib/desktop.ts`
- Modify: `apps/web/src/lib/api.ts` (`setToken`, `handleUnauthorized`), `apps/web/src/components/Chat.tsx`,
  `apps/web/src/components/VoiceMode.tsx`

**Interfaces:**
- Produces (the app's `Bridge` in Task 8 implements the Python side with the same names):
  - `type DesktopApi = { save_token(token: string): Promise<void>; voice_state(on: boolean): Promise<void>;
    signed_out(): Promise<void> }`
  - `desktopApi(): DesktopApi | null` → `window.pywebview?.api ?? null`
  - `onDesktopVoice(start: () => void): () => void` sets `window.bsmDesktop = { startVoice: start }`, returns cleanup
  - global type declarations for `window.pywebview` and `window.bsmDesktop` in `desktop.ts`

- [ ] **Step 1: Wire it.** `setToken(t)` also calls `desktopApi()?.save_token(t)` (empty string = cleared).
  `handleUnauthorized`: in the app, call `desktopApi()!.signed_out()` instead of going to `/login`.
  `Chat.tsx`: `useEffect(() => onDesktopVoice(() => setVoiceOpen(true)), [])`. `VoiceMode.tsx`: on mount
  `desktopApi()?.voice_state(true)`, on unmount `voice_state(false)`.
- [ ] **Step 2: Check** tsc, eslint, build — Expected: clean.
- [ ] **Step 3: Browser check.** Before load, stub with JS:
  `window.pywebview = {api: {calls: [], save_token(t){this.calls.push(['t', t])}, voice_state(o){this.calls.push(['v', o])}, signed_out(){this.calls.push(['out'])}}}`,
  then `window.bsmDesktop.startVoice()`. Expected: voice overlay opens, calls has `['v', true]`; closing adds
  `['v', false]`; logging in adds `['t', <token>]`; removing the token and calling any API adds `['out']` and
  the page stays (no redirect to `/login`).
- [ ] **Step 4: Commit** the four files — "Let the desktop app start voice mode and keep the login".

### Task 4: Quick PC commands (connector)

**Files:**
- Create: `apps/pc_connector/opener.py`, `apps/pc_connector/tests/test_opener.py`
- Modify: `apps/pc_connector/connector.py` (`Config`, `tool_list`, `handle`, `_brief`),
  `apps/pc_connector/tests/test_connector.py`, `CLAUDE.md` (the approval rule becomes: "Every action that
  changes something or sends data outside the app … must go through an approval card. Opening an app or a
  document on the person's own PC is neither; opening a URL can send data, so it needs the card.")

**Interfaces:**
- Produces:
  - `BUILTIN = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe", "file explorer": "explorer.exe"}`
  - `DOC_EXT = {".xlsx", ".xls", ".xlsm", ".csv", ".docx", ".doc", ".pdf", ".txt", ".pptx", ".jpg", ".jpeg", ".png"}`
  - `MAX_FOUND = 20`, `MAX_DEPTH = 4`, `MAX_SCAN = 20_000`
  - `class OpenError(Exception)`
  - `class Opener(start_menu: list[Path], roots: list[Path], launch: Callable[[str], None] | None = None,
    browse: Callable[[str], object] | None = None)` — `None` means `os.startfile` / `webbrowser.open`, looked
    up when called (so tests run on Linux CI)
    - `apps() -> dict[str, str]`: lower-case name → target; `.lnk` stems found recursively under `start_menu`,
      skipping stems containing "uninstall", "readme", "help"; `BUILTIN` wins on a clash
    - `open_app(name) -> {"opened": name}`: exact (case-insensitive) match, else a single "contains" match;
      none → `OpenError("'<name>' naam ka app nahi mila. Milte-julte: <up to 8>")`; several →
      `OpenError("Kaunsa? <list>")`. No arguments are ever passed to the app.
    - `find_files(query) -> {"files": [{"path", "name", "modified"}], "more": bool}`: query 1–100 chars,
      case-insensitive substring of the file name, `DOC_EXT` only, depth ≤ `MAX_DEPTH`, hidden/dot folders
      skipped, newest first, at most `MAX_FOUND`; stops after `MAX_SCAN` entries with `more: True`
    - `open_file(path) -> {"opened": name}`: resolved path inside one of `roots`, suffix in `DOC_EXT`, an existing
      file; else `OpenError("Ye file nahi khol sakte: sirf Desktop, Documents, Downloads ki documents.")`
    - `open_url(url) -> {"opened": url}`: scheme http/https, a host, ≤ 2000 chars, no whitespace; else
      `OpenError("Sirf http/https website khul sakti hai.")`
  - `default_opener() -> Opener`: start menus `%ProgramData%\Microsoft\Windows\Start Menu\Programs` and
    `%APPDATA%\Microsoft\Windows\Start Menu\Programs`; roots `~/Desktop`, `~/Documents`, `~/Downloads`,
    `~/OneDrive/Desktop`, `~/OneDrive/Documents` (those that exist)
  - `connector.Config.opener: Opener | None = None`; `connector.OPEN_TOOLS = ("open_app", "find_files", "open_file", "open_url")`;
    `tool_list` adds the four (descriptions in Hinglish; `open_app`'s lists up to 60 app names; `open_url`
    `read_only: False`, the rest `True`); `handle` routes them through `asyncio.to_thread`, `OpenError` →
    `ConnectorError`; `_brief` logs `name`, `query`, and only the host of a URL.

- [ ] **Step 1: Write the failing tests** in `test_opener.py` with fake `launch`/`browse` that record calls and a
  `tmp_path` start menu (`Microsoft Excel.lnk`, `Excel Viewer.lnk`, `Uninstall Tally.lnk`, `Tally.lnk`):
  `test_apps_include_builtins_and_shortcuts`, `test_uninstall_shortcuts_skipped`, `test_open_app_exact_match`,
  `test_open_app_single_partial_match` ("tally"), `test_open_app_ambiguous_asks` ("excel" → "Kaunsa?"),
  `test_open_app_missing`, `test_find_files_docs_only_newest_first`, `test_find_files_depth_and_hidden`,
  `test_find_files_caps_at_twenty`, `test_find_files_stops_after_scan_limit` (monkeypatch `MAX_SCAN = 5`),
  `test_open_file_refuses_outside_roots_and_dotdot`, `test_open_file_refuses_programs` (`.exe .bat .lnk .html`),
  `test_open_url_refuses_other_schemes` (`file:`, `javascript:`, `ftp:`, no host, space), `test_open_url_opens_https`.
  In `test_connector.py`: `test_tool_list_with_opener` (4 tools; `open_url` not read-only),
  `test_handle_routes_open_app`, `test_open_tools_refused_without_opener` ("allowed nahi").
- [ ] **Step 2: Run** connector tests — Expected: FAIL (`No module named 'opener'`).
- [ ] **Step 3: Implement** `opener.py` and the connector wiring.
- [ ] **Step 4: Run** connector tests — Expected: all pass (old ones too).
- [ ] **Step 5: Commit** — "Add quick open commands to the PC connector".

### Task 5: Secrets on disk and pairing client (desktop)

**Files:**
- Create: `apps/desktop/secrets_store.py`, `apps/desktop/pairing.py`, `apps/desktop/tests/conftest.py`
  (puts `apps/desktop` and `apps/pc_connector` on `sys.path`), `apps/desktop/tests/test_secrets_store.py`,
  `apps/desktop/tests/test_pairing.py`

**Interfaces:**
- Produces:
  - `secrets_store.APP_DIR = Path(os.environ["APPDATA"]) / "BSM AI"`; `protect(data: bytes) -> bytes`,
    `unprotect(blob: bytes) -> bytes` (ctypes `CryptProtectData`/`CryptUnprotectData`, current user);
    `class Store(folder: Path)`: `save(name, value: str)`, `load(name) -> str | None` (missing or unreadable →
    None), `delete(name)` — secrets as `<name>.bin`; `settings() -> dict`, `save_settings(d: dict)` as plain
    `settings.json` (email, name, device_id, wake_on — nothing secret)
  - `pairing.WEB_URL`, `pairing.API_URL` (env overrides, Global Constraints)
  - `make_pkce() -> tuple[str, str]`: verifier `secrets.token_urlsafe(48)`, challenge base64url-no-pad SHA-256
  - `link_url(port: int, challenge: str, pc: str) -> str` → `f"{WEB_URL}/link?port=…&challenge=…&pc=…"` (URL-encoded)
  - `class Loopback`: `start() -> int` (binds `127.0.0.1`, port 0), `wait(timeout: float) -> str | None`:
    the first `GET /done?code=…` returns the code, `?cancel=1` or timeout returns None; other paths get 404 and
    it keeps waiting; answers with a small Hinglish HTML page; closes after one result
  - `class PairingError(Exception)`; `exchange(code: str, verifier: str) -> dict` (stdlib `urllib`, POST JSON to
    `API_URL/api/pc/link/exchange`, server `detail` → `PairingError(detail)`)
  - `pair(pc: str, open_browser=webbrowser.open, timeout: float = 600) -> dict | None` (None = cancelled)

- [ ] **Step 1: Write the failing tests** — store (skip unless `sys.platform == "win32"`):
  `test_round_trip`, `test_file_does_not_contain_value`, `test_missing_and_corrupt_load_none`,
  `test_settings_round_trip`. Pairing: `test_pkce_challenge_matches_verifier`,
  `test_link_url_encodes_pc_name` ("Accounts PC 2"), `test_loopback_returns_code` (real `urllib` GET),
  `test_loopback_ignores_other_paths`, `test_loopback_cancel_and_timeout_give_none`,
  `test_loopback_binds_localhost_only`, `test_exchange_ok_and_error` (a `http.server` fake: 200 JSON; 400
  `{"detail": "Link purana ya galat hai…"}` → `PairingError` with that text),
  `test_pair_opens_browser_and_exchanges` (fake `open_browser` hits the loopback URL from the link it is given).
- [ ] **Step 2: Run** desktop tests — Expected: FAIL (modules missing).
- [ ] **Step 3: Implement** both modules.
- [ ] **Step 4: Run** desktop tests — Expected: all pass.
- [ ] **Step 5: Commit** — "Add desktop app secret store and pairing client".

### Task 6: Stop with Esc Esc and the yellow border (desktop)

**Files:**
- Create: `apps/desktop/watch.py`, `apps/desktop/border.py`, `apps/desktop/hotkeys.py`,
  `apps/desktop/tests/test_watch.py`

**Interfaces:**
- Consumes: `screen.Screen` (`paused: set[str]`, `call(member, args, session)`, `.b`), `screen.ScreenError`,
  `screen.TAKEN_OVER`.
- Produces:
  - `class EscEsc(window: float = 0.6, clock=time.monotonic)`: `press() -> bool` — True on a second press within
    `window`, then starts over
  - `class ScreenWatch(screen, on_action: Callable[[], None])`: `call(member, args, session)` remembers `session`,
    calls `on_action()`, delegates; `stop() -> bool` adds the last session to `screen.paused` (False when there
    is none); other attributes (`b`, …) pass through to `screen` so `connector.hello` still works
  - `class BorderTimer(hide_after: float = 3.0)`: `touch(now: float)`, `visible(now: float) -> bool`
  - `class Border`: `touch()`; own thread with a tkinter borderless, topmost, `#FFC400` 6 px frame on the
    primary screen, transparent middle, click-through (`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW`
    via ctypes), polled every 200 ms against a `BorderTimer`
  - `hotkeys.start(on_stop: Callable[[], None], on_voice: Callable[[], None])` — pynput: Esc through an `EscEsc`
    → `on_stop`; Ctrl+Shift+Space → `on_voice`; returns the listener

- [ ] **Step 1: Write the failing tests** (the fake backend needs only `size()` and `position()`; use member
  `wait` with `{"duration": 0}`) — `test_esc_twice_quickly_stops` (0.5 s apart → True),
  `test_esc_slow_does_not_stop` (0.7 s), `test_third_press_starts_over`, `test_watch_notifies_and_delegates`
  `test_stop_pauses_current_session` (after `stop()`
  a `left_click` in that session raises `ScreenError(TAKEN_OVER)`), `test_stop_with_no_session_returns_false`,
  `test_watch_passes_backend_through` (`watch.b is screen.b`), `test_border_timer_hides_after_three_seconds`.
- [ ] **Step 2: Run** — Expected: FAIL. **Step 3: Implement.** **Step 4: Run** — Expected: pass.
- [ ] **Step 5: Manual:** `uv run --with pynput python -c "import hotkeys,time; hotkeys.start(lambda: print('stop'), lambda: print('voice')); time.sleep(20)"`
  then press Esc Esc and Ctrl+Shift+Space — Expected: "stop", "voice". A short script showing `Border().touch()`
  — Expected: yellow frame, clicks go through it, gone 3 s later.
- [ ] **Step 6: Commit** — "Add Esc Esc stop and screen border to the desktop app".

### Task 7: "Hey BSM" wake listener (desktop)

**Files:**
- Create: `apps/desktop/wake.py`, `apps/desktop/tests/test_wake.py`

**Interfaces:**
- Produces:
  - `GRAMMAR = ["hey b s m", "hi b s m", "ok b s m", "okay b s m", "[unk]"]`
  - `is_wake(text: str) -> bool`: lower-case, punctuation removed, `b s m` / `b.s.m` / `bsm` read as `bsm`;
    True when `hey|hi|ok|okay` is directly followed by `bsm`
  - `class WakeListener(on_wake, on_error, open_source=None, make_recognizer=None, cooldown=2.0, retry=30.0, clock=time.monotonic)`
    - `open_source() -> source` with `.read() -> bytes` (0.25 s of 16 kHz mono int16) and `.close()`;
      default: `sounddevice.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=4000)`
    - `make_recognizer() -> rec` with `.AcceptWaveform(bytes) -> bool`, `.Result()`, `.PartialResult()`
      (JSON strings), `.Reset()`; default: Vosk `Model(MODEL_DIR)` + `KaldiRecognizer(model, 16000, json.dumps(GRAMMAR))`
    - `start()`, `stop()`, `pause()` (closes the source, so the microphone is free), `resume()`
    - a wake (final or partial text) → `on_wake()`, `Reset()`, ignore wakes for `cooldown` seconds
    - opening the source fails → `on_error("Mic nahi mila ya koi aur use kar raha hai. Ctrl+Shift+Space se bolo.")`,
      retry every `retry` seconds; no model folder → `on_error("Hey BSM ka model nahi mila. Ctrl+Shift+Space se bolo.")`, no retry
  - `MODEL_DIR`: `Path(sys._MEIPASS) / "vosk-model"` when frozen, else `Path(__file__).parent / "build" / "vosk-model"`

- [ ] **Step 1: Write the failing tests** — `is_wake`: True for "hey b s m", "Hey BSM", "hi b.s.m.",
  "hey b s m notepad kholo"; False for "b s m", "hey", "they b s m", "hey bsmx". Listener with fakes (no
  microphone): `test_wake_calls_once_with_cooldown`, `test_partial_result_also_wakes`,
  `test_pause_closes_source_and_resume_reopens`, `test_mic_error_reports_and_retries` (fake clock),
  `test_missing_model_reports_without_retry`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — pass.
- [ ] **Step 5: Manual** (model downloaded by Task 9's build script, or by hand into `build/vosk-model`): a
  20-second script printing "WAKE" — say "Hey BSM" 5 times and 5 other sentences. Expected: at least 4 of 5
  wakes, no false wake. Add phrases the recognizer hears to `GRAMMAR`/`is_wake` if needed (ledger them).
- [ ] **Step 6: Commit** — "Add offline Hey BSM wake listener".

### Task 8: The app (desktop)

**Files:**
- Create: `apps/desktop/main.py`, `apps/desktop/start.html` (local page: "Is PC ko jodo" button, also shown
  after sign-out), `apps/desktop/bsm.ico`, `apps/desktop/requirements.txt` (`-r ../pc_connector/requirements.txt`,
  `pywebview>=5`, `pystray>=0.19`, `pynput>=1.7`, `vosk>=0.3.45`, `sounddevice>=0.4`),
  `apps/desktop/tests/test_main.py`

**Interfaces:**
- Consumes: Tasks 3–7 (`DesktopApi` names; `Store`; `pair`; `ScreenWatch`, `Border`, `hotkeys.start`;
  `WakeListener`; `connector.Config`, `connector.run_forever`, `connector.DEFAULT_SERVER`, `screen.Screen`,
  `opener.default_opener`).
- Produces:
  - `start_url(token: str, name: str, email: str) -> str` →
    `f"{WEB_URL}/login#token=…&name=…&email=…&next=%2F"` (the login page already takes a
    fragment token; the fragment never reaches a server log)
  - `newer(current: str, latest: str) -> bool` (dotted numbers; anything unparsable → False)
  - `set_autostart(on: bool, exe: str, reg=None)`: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value
    `"BSM AI"` = `f'"{exe}" --tray'`; `reg=None` means `winreg`
  - `class Bridge(store, listener, show_start_page)` — the `js_api` object: `save_token(token)` ("" → delete),
    `voice_state(on)` → `listener.pause()` / `resume()`, `signed_out()` → delete token, `show_start_page()`,
    `pair()` (called by `start.html`) → `pairing.pair(socket.gethostname())`, saves `device_key`, `token`,
    settings, starts the connector, loads `start_url(...)`
  - `main()`: single instance (ctypes named mutex `BSM-AI-Desktop`; a second launch sets named event
    `BSM-AI-Show` and exits; the first shows its window); window `webview.create_window("BSM AI", …, js_api=bridge)`
    with `private_mode=True` (nothing from the site kept on disk; the token comes from the store); `--tray` starts
    hidden; closing hides to tray; connector thread `asyncio.run(run_forever(cfg))` with
    `Config(server=BSM_PC_SERVER or DEFAULT_SERVER, key, pc_name=socket.gethostname(), folders={}, tasks={},
    screen=ScreenWatch(Screen(), border.touch), opener=default_opener())`; `"refused"` → delete key, tray
    "Ye PC hata diya gaya. App mein dobara jodo."; wake/hotkey → show window +
    `window.evaluate_js("window.bsmDesktop && window.bsmDesktop.startVoice()")`; Esc Esc → `watch.stop()` (False →
    tray "Abhi BSM AI kuch nahi chala raha"); tray menu: BSM AI kholo, Abhi roko, Hey BSM sunna (chalu/band,
    saved), Windows ke saath chalu ho, Is PC ko hatao (`DELETE /api/pc/devices/{id}` with the token, then clear
    the store), Logout, Band karo; on start `GET /api/desktop/version` and a tray note when `newer`.
  - WebView2 missing (pywebview cannot start the EdgeChromium window): a Windows message box "Microsoft Edge
    WebView2 chahiye" with Microsoft's WebView2 download page, then exit.
  - Microphone: allow the microphone for the `WEB_URL` origin only (EdgeChromium: handle
    `CoreWebView2.PermissionRequested` on the native control after the window is shown). If pywebview does not
    expose it, WebView2's own prompt is acceptable: ledger which one was used.

- [ ] **Step 1: Write the failing tests** — `test_start_url_puts_login_in_fragment` (special characters
  encoded; nothing after `?`), `test_newer_versions`, `test_autostart_sets_and_removes` (fake `reg`),
  `test_bridge_saves_and_clears_token`, `test_bridge_voice_state_pauses_listener`,
  `test_bridge_signed_out_clears_token_and_shows_start_page`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** all desktop tests — pass.
- [ ] **Step 5: Manual against the local preview servers** (`BSM_WEB_URL=http://localhost:3000`,
  `BSM_API_URL=http://localhost:8000`, `BSM_PC_SERVER=ws://localhost:8000/api/pc/connect`; in the browser that
  opens, sign in with a made Google-shaped token as in Task 2):
  `uv run --no-project --python 3.12 --with-requirements requirements.txt python main.py`. Expected: start page →
  **Is PC ko jodo** → browser `/link` → Haan → the app shows the chat, signed in; Connectors shows this PC online;
  "Notepad kholo" (with a Claude key in the local `.env`) opens Notepad with no card; Ctrl+Shift+Space opens
  voice mode; a second launch brings the window up; `%APPDATA%\BSM AI\*.bin` don't contain the key text.
- [ ] **Step 6: Commit** — "Add the BSM AI desktop app".

### Task 9: Installer, release build, CI and docs

**Files:**
- Create: `apps/desktop/build.ps1`, `apps/desktop/installer.iss`, `apps/desktop/README.md`,
  `.github/workflows/desktop.yml`
- Modify: `.github/workflows/ci.yml` (job `desktop` on `windows-latest` running the desktop test command),
  `.gitignore` (`apps/desktop/build/`, `apps/desktop/dist/`), `docs/ARCHITECTURE.md` (repo map + section 12),
  `apps/pc_connector/README.md` ("Apna PC jodo" points to the app first)

**Interfaces:**
- `build.ps1 -Version <x.y.z>`: downloads and unpacks `https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip`
  into `build/vosk-model` (cached); PyInstaller one-folder, windowed, name `BSM AI`, icon `bsm.ico`,
  `--paths ../pc_connector`, `--add-data build/vosk-model;vosk-model`, `--add-data start.html;.`; then
  `ISCC installer.iss /DAppVersion=<x.y.z>` → `dist/BSM-AI-Setup.exe`
- `installer.iss`: `PrivilegesRequired=lowest`, `DefaultDirName={localappdata}\Programs\BSM AI`, Start menu +
  optional desktop icon, `HKCU\…\Run` value `BSM AI` = `"{app}\BSM AI.exe" --tray` (`uninsdeletevalue`),
  `[UninstallDelete]` `{userappdata}\BSM AI`, output name `BSM-AI-Setup`
- `desktop.yml`: on tag `desktop-v*`, `windows-latest`, `permissions: contents: write`; setup-uv;
  `choco install innosetup -y --no-progress`; `build.ps1 -Version <tag without desktop-v>`;
  `softprops/action-gh-release@v2` with `apps/desktop/dist/BSM-AI-Setup.exe`
- `pc_link.DESKTOP_VERSION` must equal the tag's version (README release steps say so)

- [ ] **Step 1: Check the model URL** — `curl -sI https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip`
  — Expected: 200. If not, pick the current small Indian-English model from the Vosk models page and ledger it.
- [ ] **Step 2: Write** the files above. README: staff steps in Hinglish (download, "Run anyway" on the
  Unknown-publisher screen, Is PC ko jodo, Hey BSM / Ctrl+Shift+Space, Esc Esc, tray menu) and a developer part
  (run from source, tests, release by tag).
- [ ] **Step 3: Local build** — `powershell -File apps/desktop/build.ps1 -Version 0.1.0` (Inno Setup installed
  locally) — Expected: `dist/BSM-AI-Setup.exe`, roughly 60–120 MB.
- [ ] **Step 4: Install check on this PC** — install (no admin prompt), start from the Start menu, quit, uninstall.
  Expected: app runs, tray icon, uninstall removes `%APPDATA%\BSM AI` and the Run value.
- [ ] **Step 5: Run every check** — API suite, connector tests, desktop tests, web tsc/eslint/build — Expected: pass.
- [ ] **Step 6: Commit** — "Add desktop installer, release build and docs".

### Task 10: End-to-end with the user (production)

Needs the user's yes for each outward step: push to `main` (deploys Task 1–3) and pushing tag `desktop-v0.1.0`
(builds the release).

- [ ] **Step 1:** After the deploy, on the user's PC: download from the Connectors card, install, **Is PC ko jodo**
  with their Google account. Expected: chat signed in; PC online on Connectors.
- [ ] **Step 2:** "Hey BSM" → "Notepad kholo" → Notepad opens, reply spoken. "Downloads mein <file> kholo" → opens.
  "<site> kholo" → approval card shows the URL → Approve → opens in the browser.
- [ ] **Step 3:** "Mere PC pe Notepad kholo aur 'test' likho" → screen session card → Approve → yellow border →
  Esc Esc stops it. Usage page shows the cost of each.
- [ ] **Step 4:** Restart Windows → the app starts in the tray and the PC is online again. Tune wake phrases if
  "Hey BSM" was missed; ledger the result.
