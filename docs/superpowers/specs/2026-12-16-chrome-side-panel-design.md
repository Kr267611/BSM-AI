# BSM AI chat inside Chrome (side panel), acting on the tab you are on

Approved by the user on 2026-12-16 ("Haan sahi hai, jis tab mein hoon usi mein kaam kare").

## Intent

Today the person chats on the BSM AI website, and the extension does the work in a separate "BSM AI" tab.
They want what Claude in Chrome has: click the BSM AI icon, a chat opens on the right side of Chrome, and
BSM AI works on the page they are already looking at ("is page pe kya likha hai", "is form mein party ka
naam bharo") without switching tabs.

## Goals

- Clicking the BSM AI toolbar icon opens a Chrome side panel with the BSM AI chat: model picker,
  streamed answer, approval cards, "Show steps", New chat. Same chat, same history as the website.
- A question asked from the panel is about the tab that is active in that window. The AI knows that
  tab's address and title, and after the approval card it works in that same tab.
- The extension's status (Juda hua / Key galat ...), Stop, and the key/server settings live at the top of
  the panel, replacing the popup.

## Non-goals

- No second chat UI written from scratch: the panel shows the website's own chat.
- No change to chats on the website: from a normal website tab, Chrome work still opens its own
  "BSM AI" tab as today.
- No reading of tabs the person did not ask about; no background watching of browsing.

## Anti-goals (a failure even if it works)

- BSM AI touching a tab before the approval card is approved, or on a site the card did not list.
- Bank, payment, Google-account or BSM AI pages ever being read or touched (rule stays as today).
- The address of a blocked page (bank, payment ...) being sent to the server or the model.

## Approaches considered

1. **Panel shows the website's chat in a frame (chosen).** One chat codebase; login, history, approval
   cards and streaming already work. Chrome gives a framed site the same login storage as its normal tab
   when the extension has host permission for it (it has `<all_urls>`). Cost: the website needs a compact
   "panel" mode, and the panel tells the framed page which tab is active.
2. **A new chat written inside the extension.** Full control of the look, but a second copy of streaming,
   approval cards, model picker and login to build and keep in step. Rejected: weeks of duplicate work.
3. **Panel only as a launcher for the website tab.** Cheap, but it is not a chat in Chrome, which is
   the whole request. Rejected.

## How it works (decided)

### Extension (version 1.1.0)

- `manifest.json`: add `sidePanel` permission and `"side_panel": {"default_path": "panel.html"}`; the
  action no longer has a popup; the background sets `openPanelOnActionClick`.
- `panel.html` / `panel.js`:
  - a thin top bar: status line (same texts as today), a red Stop button while a session runs, and a
    gear that shows the old popup fields (key, server) plus a new "Website" field
    (default `https://bsm-ai-rho.vercel.app`).
  - below it, a frame with `<website>/?panel=1` filling the rest.
  - it keeps the framed page told about the active tab of its window: on load, on tab switch and on
    page change it posts `{type: "bsm-tab", tab: {id, url, title}}` to the frame, only to the website's
    origin. For a blocked page (bank, payment, account, BSM AI, chrome:// ...) it posts
    `{type: "bsm-tab", tab: null}` so that address never leaves Chrome.
- `background.js`, `start` call: a new optional `tab` argument. If given, the tab still exists, its page
  is not blocked and its site is in the approved sites, the session uses that tab (no new tab, no tab
  group). Otherwise it behaves as today. In the person's own tab, `open` of the address the tab is
  already on does not reload it (a reload would wipe what they typed). Everything after that (checkPage on every action, Stop bar,
  final-click cards) is unchanged.

### Website

- Panel mode is on when the page was opened with `?panel=1`; it is remembered for that frame
  (sessionStorage) so it survives the chat's own address changes.
- In panel mode: no sidebar, compact header (title, model picker, New chat), and each chat request
  carries `tab: {id, url, title}` from the latest `bsm-tab` message. Only messages whose source is the
  parent frame and whose origin starts with `chrome-extension://` are accepted, so another site that
  frames BSM AI cannot feed it a tab.
- If not logged in inside the panel, the login page shows a one-line note: log in once on the website
  in a normal tab, then press the panel's reload.

### Server

- `ChatIn.tab` (optional): `{id: int, url: str (<= 500), title: str (<= 300)}`; ignored for password
  login and for blocked hosts.
- The Chrome session keeps it. When the person has a paired Chrome, the system prompt gains a short
  section: they are talking from the Chrome panel, their open tab is `<title>` at `<url>`; "is page",
  "yahan" mean that tab; to work on it, `chrome_start` with that site, then `chrome_read` directly.
  Title and address are marked as data, not instructions.
- `chrome_start`: if the session has a tab whose site is among the approved sites, the start call to
  the extension includes `tab: <id>`, and the approval card says the work happens in the open tab of
  that site.

## Safety (unchanged rules, restated for the new path)

- Approval card before any Chrome work; only the card's sites; final clicks get their own card;
  password/OTP/card fields refused; Stop ends the session.
- The active tab's address goes to the server only while the panel is open and the person sends a
  message, and never for blocked pages.

## Left to the builder

- Exact panel styling (match the website's dark theme), gear layout, and wording of the small notes.
- How the panel watches tab changes (`tabs.onActivated`, `tabs.onUpdated`, `windows.onFocusChanged`).

## Checks

- Server tests: tab carried into the session and the prompt; blocked tab dropped; start call carries
  the tab only when its site is approved; card wording.
- Extension tests (node): which tab info the panel may send (blocked pages give null).
- Website: type check, lint, build; manual look at `/?panel=1`.
- Real Chrome: the person reloads the extension, opens the panel on a page, asks about it.
