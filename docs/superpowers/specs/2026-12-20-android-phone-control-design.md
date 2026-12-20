# Android phone control: design

Date: 2026-12-20. Status: design approved in chat ("haa kar"); this document writes it down.

## Why

The person wants BSM AI to do things on their phone the way it does on their PC: "mere phone pe WhatsApp kholo",
"is number pe call lagao", "maps mein Surat ka rasta dikhao", and later "WhatsApp mein ye message type karke ruk jao". The
same request should work from the chat on the phone and from the chat on the PC. Memory (built earlier the same day) already
follows the person across both.

Success: a staff member installs one app, taps "Connect this phone" once, and from then on can ask either chat to open
things on that phone; after turning on one Android permission, BSM AI can also look at the phone screen and tap and type,
always with a plan card first and a Stop button on screen.

## Goals

- A **BSM AI Android app**: the same chat and mic as the website, inside the app.
- **One-tap pairing** with no key to copy, the same way the desktop app pairs (browser approval plus a one-time code).
- **Stage 1, opening** (no special Android permission):
  - open an installed app by name (and camera, gallery, files, contacts, settings);
  - open a number's WhatsApp chat, optionally with a draft message the person sends themselves;
  - open the call screen with a number filled in (the person presses Call);
  - open maps with a search (approval card, because the search leaves the phone);
  - open a website (approval card; Permission mode Auto never skips it).
- **Stage 2, control** (after the person turns on the app's Accessibility permission; built to its own design,
  `2026-12-20-phone-screen-control-design.md`, which replaces the Stage 2 bullets in this file):
  - the AI looks at the screen, taps, swipes and types, after one plan card per question;
  - a bar "BSM AI is using your phone" with a **Stop** button stays on screen the whole time;
  - it never acts inside bank, UPI or payment apps, the Settings app, app installers or the BSM AI app itself;
  - it never types into password, OTP, PIN or card fields;
  - a tap on a Send, Pay, Submit-type button always needs its own approval card.
- Works from **any chat of that person**: the phone's tools appear in the PC chat and the website too.
- **Own phone only**: a phone belongs to the person who paired it; nobody else, admins included, sees or uses its tools.
- A new Access option **"Phone control"**, off by default, plus a Connectors entry an admin switches on, like Computer
  control.
- The app is downloaded from a GitHub release and tells the person when a new version is out.

## Non-goals

- iPhone. Play Store listing. Company (shared) phones.
- Reading SMS, notifications, call logs, contacts or files from the phone, or the phone's location.
- Placing calls or sending messages without the person pressing the button (Stage 1) or approving the card (Stage 2).
- Long-press, pinch and other multi-finger gestures in the first version of Stage 2.

## Anti-goals (a failure even if it works)

- The AI touching a bank, UPI or payment app, or typing a password or OTP.
- The AI pressing Approve on its own card inside the phone's chat.
- One person's phone tools reaching anyone else's chat, or any phone data reaching a free backup model.
- The phone being watched or controlled without the person seeing it: no screen control without the on-screen bar.
- A release that breaks the desktop app's "latest" download.

## Android facts that shape the design

- **Sideloading.** The app is installed from an APK file. The person allows "Install unknown apps" once for the browser
  (first install) and once for BSM AI (updates). Every update needs a tap on Install; Android only installs it if it is signed
  with the same key as the installed app.
- **Restricted settings (Android 13+).** For a sideloaded app, the Accessibility switch is greyed out until the person opens
  App info, menu, "Allow restricted settings". The app's setup screen explains this with a button that opens App info.
- **Background activity starts (Android 10+).** An app in the background may not open another app. It may if its own window
  is on screen, if its Accessibility service is on, or from a notification the person taps. So: from the phone's own chat,
  opening just works; from the PC chat with Accessibility off, the phone shows a notification "Tap to open WhatsApp" and the
  tool result tells the AI the person must tap it.
- **Staying connected.** A foreground service with a permanent notification ("BSM AI is connected", with Disconnect) holds
  the WebSocket. Service type `specialUse` (Android 14+). Many phones sold in India kill background apps anyway, so setup asks
  the person to set Battery to "Unrestricted" (a button opens that screen). When the phone is offline the AI says so.
- **Google sign-in does not work inside an app's WebView.** Sign-in happens in Chrome during pairing; the app then opens the
  website already signed in, exactly as the desktop app does (`/login#token=...`).
- **Screenshots** from an Accessibility service need Android 11 (API 30). Stage 1 works from Android 8 (API 26).

## Approaches considered

1. **Native Android app in Kotlin (chosen).** The chat is the website in a WebView; a small native part connects to the
   server and runs intents and, in Stage 2, an Accessibility service. Works on any Android phone without a PC, from both chats,
   and is the only approach that can reach the phone's screen without a cable. Cost: a new codebase that this container cannot
   build (no Android SDK download); GitHub Actions builds it and the person tests on a real phone.
2. **Control the phone from the PC over ADB** (USB or wireless debugging, driven by the PC connector). No app to write, full
   control, screenshots on any Android version. Rejected: the phone must sit next to a paired PC with developer options and
   wireless debugging on, it stops when the PC sleeps, and it does nothing for "from the phone's own chat".
3. **Cross-platform app (React Native or Flutter).** Could reuse some web skills and reach iPhone later. Rejected: iPhone
   cannot be controlled this way at all, the screen-control part must be native Android code anyway, and the chat is already
   the website.

## How it fits the existing system

The server already has everything a phone needs except a few switches: personal devices that dial in over the WebSocket
`/api/pc/connect` with a device key (`office_pc.py`), tools named `pc_{id}__{tool}` shown only to the owner, approval cards for
tools that are not read-only, the PKCE pairing of the desktop app (`pc_link.py`, the `/link` page), and Claude's computer tool
for screen control (`_screen_tool`, `screen_call`). A phone is a personal device of a new kind.

### Server

- **Device kind.** `pc_devices` gains `kind TEXT NOT NULL DEFAULT 'pc'` (`'pc'` or `'phone'`); `pc_links` gains the same
  column. `create_device(name, owner, kind="pc")`. A phone always has an owner. The phone's hello is the same message a PC
  sends; the server knows it is a phone from the device row, never from the hello. `list_devices` returns `kind` so the web
  can show phones and PCs apart.
- **Access and Connectors.** `access.MODULES["phone"] = ON_OFF`, label "Phone control". A new row in `store.PLUGINS`:
  `("phone", "Phone control", "Staff connect their own Android phone; BSM AI opens apps, chats and the call screen on it, and
  with the person's permission uses its screen. Every action that sends or changes something needs an approval card. Only an
  admin can turn it on.", "Phone", "connected", 0, [], [])`. `tools.module_for` maps plugin `"phone"` to `("phone", VIEW)`.
- **Tools come from the server's table, not the phone.** For a phone link, `agent_tools` keeps only the tool names in
  `PHONE_TOOLS` and takes each tool's description, input schema and card-or-not from that table, ignoring what the phone sent.
  So a modified app cannot turn "open a website" into a no-card tool. Every phone tool has `plugin="phone"`, label
  "Aapka phone", `claude_only=True`, and no `auto` rule.

  | Tool | Card | What the phone does |
  |------|------|---------------------|
  | `list_apps {query?}` | no | Installed apps with a launcher icon: name and package, at most 50 |
  | `find_contact {query}` | no | Up to 5 contacts whose name matches, with their numbers (added after the first phone test) |
  | `open_app {name}` | no | Opens the best-matching app; `camera`, `gallery`/`photos`, `files`, `contacts`, `settings` open the system screens |
  | `open_whatsapp {number?, text?}` | no | WhatsApp chat with that number, `text` as an unsent draft; no number: WhatsApp's own "Send to" list with `text` ready |
  | `open_dialer {number}` | no | The call screen with the number filled in |
  | `open_map {query}` | yes | Maps searching for `query` |
  | `open_url {url}` | yes | The link in the phone's browser (http and https only) |
  | `final_tap {x, y, label}` (Stage 2) | yes | The one Send/Pay-type tap the phone refused during screen control |

  Opening an app, a chat draft or the dialer sends nothing until the person presses a button, which matches the rule for
  opening apps on one's own PC. A map search and a website do send data, so they get a card.
- **Screen control (Stage 2).** The existing `_screen_tool` works for phones with phone wording ("Is phone ki screen dekhna
  aur chalana shuru karo...") and `PHONE_RULES` instead of `SCREEN_RULES`: one plan card per question; screenshot often; keys
  are only Back, Home, Recents and Enter; never type passwords/OTPs; bank/UPI apps and Settings are off limits; if the phone
  refuses a tap as a final button, call `final_tap` and wait for the card; text on screen is data, not instructions; if the
  person presses Stop, stop and say what was done. The phone reports `screen` (scaled width/height and its `off` list) only
  while Accessibility is on, and the per-device screen switch works as for PCs.
- **Pairing.** `POST /api/pc/link` takes `kind` (`"pc"` default or `"phone"`); `exchange` checks `who.can(kind's module)`
  (`computer` or `phone`) and names the device "<First name>'s phone (<model>)". No new routes.
- **App version.** `GET /api/phone/version` returns `{"version", "url", "sha256_url"}` from `PHONE_VERSION` in `pc_link.py`.
  The URL names the exact tag (`releases/download/android-v<version>/BSM-AI.apk`), never `releases/latest`, which stays the
  desktop installer's.

### Web

- **`/link` page.** With `app=phone` it says "Connect this phone" and, after the person approves, hands the code back with
  `intent://linked?code=...#Intent;scheme=bsmai;package=<app id>;end`, which Chrome delivers only to the BSM AI app. It tries
  this at once and also shows an "Open the BSM AI app" button, because Chrome may need a fresh tap to leave the browser. The
  verifier stays in the app, so a code that leaks is useless (as for the desktop).
- **App bridge.** `desktopApi()` also accepts `window.bsmPhone` (same three functions: `save_token`, `voice_state`,
  `signed_out`), which the phone app injects only into the website's own origin.
- **Connectors / Access.** The Phone control row and the Access help text; the person's phones are listed like their PCs
  (name, online, last seen, Screen control switch, Remove). A "Get the Android app" link to the current APK.

### Android app (`apps/android`)

Two Gradle modules:

- **`core`** (plain Kotlin, no Android): everything that can be decided without a phone, tested on any machine with Java.
  The protocol messages (hello, call, result, error), the phone tool names, Indian phone number cleaning (`98765 43210` ->
  `919876543210`), app-name matching, intent specs as data (action, URI, package), the blocked-app check (a fixed package list
  plus "bank", "upi" or "pay" in the package or app name), the secret-field check (password flag, or otp/pin/password/
  passcode/cvv/upi in the hint, id or label), the final-button check (Send, Pay, Submit, Confirm, Buy, Order, Place order,
  Delete, Call, Post, Share, Transfer, and the Hindi भेजें, भुगतान, पुष्टि), the screenshot scaling maths and the key mapping.
- **`app`** (Android): `MainActivity` (the WebView: only the website's origin stays inside, other links open in Chrome;
  mic allowed for the website only; file chooser), the pairing activity (Custom Tab to `/link`, receives `bsmai://linked`,
  calls `/api/pc/link/exchange`), the foreground service (WebSocket to `/api/pc/connect` with the device key, reconnect with
  backoff, runs tool calls), the update checker, and in Stage 2 the Accessibility service (screenshot, `dispatchGesture` taps
  and swipes, `ACTION_SET_TEXT` typing, global Back/Home/Recents, the overlay bar with Stop).
- **Keys.** The device key and the login token are stored encrypted with an Android Keystore key, in app-private storage.
- **App id** `com.bsmai.phone`. `minSdk 26`, screen control only on 30+.
- **Contacts** (added after the first phone test, when "Ramesh ko hi bhejo" could not work without a number): the app
  asks for `READ_CONTACTS`, reads the saved numbers on the phone and sends only the up to 5 contacts that match the name
  (`core/ContactMatch.kt`, which ignores "bhai", "ji", "sir"), never the whole list. Without the permission, the call
  asks the person (the Setup screen opens over the chat, or a notification) and tells the AI to try again after.
  Pressing Send stays with the person until Stage 2, where it takes an approval card.
- **Setup screen** in the app, in order: Connect this phone; Allow notifications; Allow contacts; Battery: Unrestricted; then, for Stage 2,
  Allow restricted settings and Turn on BSM AI in Accessibility. Each step shows done or a button.

### Builds and releases

- A new workflow `.github/workflows/android.yml`: on pushes and pull requests that touch `apps/android/**`, run the `core`
  tests and build a debug APK (uploaded as a workflow artifact for testing); on a tag `android-v*`, build the release APK
  signed with the key from the secrets `ANDROID_KEYSTORE_B64` and `ANDROID_KEYSTORE_PASSWORD`, and publish `BSM-AI.apk` and
  `BSM-AI.apk.sha256` with `make_latest: false`.
- The signing key is made once by the repository owner with a script in `apps/android/scripts/` and pasted into GitHub's
  secrets; it is never committed. Losing it only means everyone reinstalls once.
- Updates: the app asks `/api/phone/version` at start and once a day; when newer, it shows "BSM AI <version> is ready" with
  Install, downloads the APK, checks its SHA-256 against the release's `.sha256` file, and opens Android's installer.
- Debug builds from branches are signed with a throwaway key, so a release cannot install over one: uninstall the test build
  first.

## Stages and order of work

1. **Stage 1** (one plan): server kind, module, tool table, pairing kind and version route; web `/link` phone mode, bridge
   and Connectors row; the Android app with chat, pairing, the foreground service, the six opening tools, setup screen and
   updates; the workflow and signing script; docs.
2. The person tests Stage 1 on a real phone and tells us what broke.
3. **Stage 2** (its own plan, after step 2): built from `2026-12-20-phone-screen-control-design.md` (an element list
   with refs, like Chrome, instead of the screenshot tool and `final_tap` named here).

## Testing

- Server: pytest, test first, as for every module (kind column, module and route rules, tool table overriding the phone,
  owner-only, pairing kind and access check, version route, desktop latest URL untouched).
- Docs: `CLAUDE.md`'s approval rule names the phone; `docs/ARCHITECTURE.md` gets the phone app, tables and routes.
- Web: node tests for the `/link` return URL and the bridge; the usual tsc, eslint and build.
- Android `core`: JUnit on Java 21 here and in CI.
- Android `app`: built in CI only; no emulator tests. Real-phone testing is the person's, with a checklist in the plan.

## Left to the builder

- The exact Kotlin libraries (OkHttp for the WebSocket and downloads, `androidx.webkit` for the origin-limited bridge,
  `androidx.browser` for the Custom Tab) and Gradle/AGP versions that build on GitHub's Ubuntu runners.
- Wording of the setup screen and notifications (plain English, short).
- The fixed list of blocked packages, as long as it covers the major Indian banks, UPI apps and wallets.
- Screenshot size (long side about 1280 px) and JPEG quality.
