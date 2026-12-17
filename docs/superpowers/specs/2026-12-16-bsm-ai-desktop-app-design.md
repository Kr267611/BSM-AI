# BSM AI desktop app for Windows

Asked for by the user on 2026-12-16 ("bsm ai bhi pc me install ho"), approach A chosen ("Haan, design banao"
after the A/B/C table): a Python app with a WebView2 window and an installer.

Extended on 2026-12-17 ("mere bolne khole ye saab kare", like Freefall): wake by voice ("Hey BSM"), and quick
PC commands (open an app, a file or a website) that need no screenshots, so everyday commands cost almost
nothing. Approved in chat ("Haan, plan likho") after the cost table.

## Intent

Today a staff member who wants BSM AI to work on their PC must install Python, download a zip, press
"Mera PC jodo", copy a key and paste it into a black window, and start it again after every restart. The user
wants it to feel like the Claude app: install one file, log in, done. Staff then chat in the app and BSM AI
works on that same PC.

## Goals

- One file, `BSM-AI-Setup.exe`, installs without admin rights. No Python, zip or key handling by the person.
- The app window is the BSM AI website (same chat, same features).
- Signing in once also pairs this PC to that person (personal PC, as built on 2026-12-16), with no key shown.
- Starts with Windows (tray icon), keeps the PC connected, reconnects by itself.
- While BSM AI drives the screen, a yellow border shows it; pressing Esc twice stops it at once.
- Saying "Hey BSM" (or pressing Ctrl+Shift+Space) brings the window up in voice mode: the person speaks, the
  question goes when they stop, the reply is spoken.
- "Notepad kholo", "Excel kholo", "April sales file kholo", "ye website kholo" work in 1-2 model calls with no
  screenshots.

## Non-goals

- Mac or Linux. Code signing (later, paid). Silent auto-update (later; the app only says a new version exists).
- UI Automation (reading button names) — later, separate design.
- Running the model on the PC: the brain stays on the server, keys stay on the server.
- Approving cards by voice (the person still clicks Approve). A custom-trained wake-word model.

## Anti-goals

- A link or code that lets someone else's PC get a person's login or pair as their PC.
- The app working on the screen with no visible sign, or with no instant way to stop.
- Any secret (device key, login token) in plain text on disk or in a log.
- Audio leaving the PC before the wake phrase or hotkey. The always-on listener is offline and can be switched off.
- A document or page making BSM AI send data out through a URL without the person seeing it.

## Approaches considered

1. **Python + pywebview (WebView2) + PyInstaller + Inno Setup (chosen).** Reuses `apps/pc_connector`
   unchanged in-process; WebView2 is already on Windows 10/11 with Edge; ~40-60 MB installer.
2. Electron: ~150 MB, bundles Chromium, connector would run as a separate Python child. Rejected for size and
   two runtimes.
3. Tauri/Rust like Freefall's Windows client: smallest, but a new language and the connector rewritten.
   Rejected. (Freefall bundles python.org embeddable Python into a WiX MSI; PyInstaller does the same job with
   less setup.)

## Design

### Sign-in and pairing ("Is PC ko jodo", native-app OAuth pattern)

Google often refuses sign-in inside embedded web views, so sign-in happens in the person's normal browser and
comes back to the app over loopback, protected with PKCE (as OAuth for native apps does):

1. App starts a one-shot listener on `127.0.0.1:<random port>`, makes `verifier` (random) and
   `challenge = sha256(verifier)`, and opens the default browser at
   `https://bsm-ai-rho.vercel.app/link?port=<port>&challenge=<challenge>&pc=<Windows computer name>`.
2. The `/link` page needs a Google login (normal flow). It shows "BSM AI app ko is computer (<pc>) pe apne
   account se jodo?" with **Haan, jodo** / Cancel.
3. **Haan, jodo** → `POST /api/pc/link {challenge, pc}` (Google user only) → server stores a one-time link
   `{code, challenge, user_email, pc, expires: 5 min}` and returns `code`; the page redirects the browser to
   `http://127.0.0.1:<port>/done?code=<code>` and says "Ho gaya, app pe wapas jao".
4. App receives `code`, calls `POST /api/pc/link/exchange {code, verifier}`. Server checks
   sha256(verifier) == challenge, not expired, unused; then creates the personal PC (owner = that email, name =
   "<First name> ka PC (<pc>)"), makes a login token for that email, deletes the link, and returns
   `{device_key, token, email, name}` once.
5. App stores device key and token with Windows DPAPI (current user) in `%APPDATA%\BSM AI\`, puts the token,
   email and name into the window's site storage (`bsm:token`, `bsm:email`, `bsm:name`) and loads the chat.

A phishing link cannot work: the code only ever goes to the localhost of the browser's own PC, and without the
app's verifier it is useless. Password login cannot pair (as today). The web token renews itself as the
website already does; the app saves the renewed token when it changes.

Logout in the app clears the token from the window and disk; "Is PC ko hatao" also revokes the device.

### The app (new `apps/desktop`)

- `main.py`: single instance; window (pywebview, WebView2) loading the website; tray icon (pystray) with
  "BSM AI kholo", "Computer control: chalu/band", "Abhi roko", "Windows ke saath chalu ho" (HKCU Run), "Band karo".
  Closing the window hides it to the tray.
- Connector: imports `apps/pc_connector/connector.py` and `screen.py` as they are, builds a `Config` in code
  (server, stored key, pc name, no folders, screen on) and runs `run_forever` on a background thread.
- Stop and visibility: a global Esc-Esc hook (within 0.6 s) marks the current screen session paused (the
  connector's existing "person took over" path, so the AI gets the same refusal); a click-through, always-on-top
  yellow border window is shown while screen actions arrive and hidden 3 s after the last one.
- Updates: on start, `GET /api/desktop/version`; if newer, a tray balloon and a link to the download.

### Voice ("Hey BSM")

The website already has voice mode (`components/VoiceMode.tsx`: records, sends when the person stops,
speaks the reply with ElevenLabs or the browser's own voice; text via Groq Whisper on the server). The app
only adds the trigger:

- `wake.py`: an offline listener (Vosk, small Indian-English model, Apache 2.0, bundled in the installer)
  with a grammar limited to the wake phrases, reading the default microphone at 16 kHz. Nothing is recorded
  or sent. On a wake phrase, or on the global hotkey Ctrl+Shift+Space, the app shows the window and calls
  `window.bsmDesktop.startVoice()` in the page.
- While voice mode is open the page tells the app (`voice_state(true/false)`) and the listener pauses, so
  two programs don't share the microphone.
- Tray item "Hey BSM sunna: chalu/band" (on by default; saved).
- openWakeWord was considered: its ready-made models are licensed non-commercial, so it is not used.
- Spoken replies cost nothing with the browser's own (Windows) voice; ElevenLabs is used only if its key is set.

### Quick PC commands (no screenshots)

New connector tools, offered by the desktop app's connector (the zip connector does not offer them):

| Tool | What it does | Approval |
|---|---|---|
| `open_app(name)` | Starts an app by name: Notepad, Calculator, Paint, File Explorer, plus every Start-menu shortcut (Excel, Word, Chrome, Tally, ERP...). No arguments are passed. | No (nothing leaves the PC, nothing is changed) |
| `find_files(query)` | Finds files by name in the person's Desktop, Documents and Downloads (max 20) | No (read only) |
| `open_file(path)` | Opens a found file in its own app; only inside those three folders and only documents (xlsx, xls, csv, docx, doc, pdf, txt, pptx, jpg, png) | No |
| `open_url(url)` | Opens an http/https address in the default browser | **Yes**: a URL can carry data out, so the card shows it |

Like every PC tool they are Claude-only; a quick command goes to the fast tier (Claude Haiku 5.5), a few paise.

### Server (apps/api)

- Table `pc_links (code, challenge, user_email, pc, created_at)`; codes 32 random bytes, 5-minute life,
  single use; `POST /api/pc/link` (Google login; rate-limited per user), `POST /api/pc/link/exchange`
  (no login; verifier proves it is the app).
- `GET /api/desktop/version` → `{version, url}` from settings in code.
- Personal-PC rules (owner only, admin switch "Computer control") unchanged.

### Website (apps/web)

- New `/link` page (step 2-3 above), panel/sidebar hidden like the login page.
- Connectors "Computer control" card: primary button **BSM AI app download karo**; the zip steps move under
  "Bina app ke (advanced)".

### Build and download

- `apps/desktop/build.ps1`: PyInstaller (one folder) → Inno Setup per-user installer `BSM-AI-Setup-<ver>.exe`
  (Start menu, desktop icon, auto-start on by default, uninstaller removes `%APPDATA%\BSM AI`).
- GitHub Actions job on Windows builds it on a `desktop-v*` tag and attaches it to a GitHub Release (the repo
  is public); the website links to the latest release asset. The exe is not committed to git.
- Unsigned: Windows shows "Unknown publisher / More info → Run anyway" until a code-signing certificate is bought.

## Checks

- Server tests: link needs Google login; exchange needs the right verifier, fails after 5 min or a second time;
  exchange creates a personal PC owned by that email and a token for that email; password login refused.
- App tests (no window): DPAPI store round-trip; loopback listener accepts one `code` then closes; link client
  against a fake server; Esc-Esc detector timing; border shows/hides from fake screen calls.
- Website: lint, types, build; `/link` page in the browser pane against the local API.
- Voice: wake-phrase matcher on sample texts; listener pauses while voice mode is open (fakes, no microphone).
- Quick commands: app names from fake Start-menu folders; paths outside the three folders, `..`, and
  programs (.exe, .bat, .lnk, .html) refused; non-http URLs refused.
- Installer: build on this PC, install, sign in, "mere PC pe Notepad kholo" end to end (with the user).

## Left to the builder

- Exact tray texts and icons; WebView2-missing message (link to Microsoft's installer).
- Rate-limit numbers for `/api/pc/link`.
- Extra wake phrases the model hears for "Hey BSM" (tune with the user's voice in the final check).
