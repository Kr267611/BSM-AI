# BSM AI Chrome extension

BSM AI chat in Chrome's side panel, like Claude in Chrome. BSM AI works on the tab you are on (after your approval).

## Install (once)

1. If an older BSM AI extension is installed, remove it first in `chrome://extensions` (**Remove**).
2. On the BSM AI website, go to **Connectors** → **Chrome** → "Download the extension" (zip). Unzip it into a folder.
3. In Chrome open `chrome://extensions` → turn on **Developer mode** (top right) → **Load unpacked** → choose that folder.
4. Sign in to the BSM AI website with Google once in a normal tab.
5. Click the **B** icon in the toolbar (or the puzzle icon → BSM AI): the chat opens on the right.
6. Click **Connect this Chrome** at the top of the panel. When the top says "Connected", you are ready. An admin must
   turn on the "Chrome control" switch.

The website hands the key only to this extension (its ID is fixed by `key` in `manifest.json`). To connect as another
account, sign in to that account in the panel's chat, then ⚙ → **Connect this Chrome**. You can still paste a key by
hand: ⚙ → key from **Make a key by hand** on the Connectors page → **Save and connect**.

## Use

- Open the panel on any page and ask, for example "what does this page say" or "fill the party name in this form".
- The approval card shows the site; after you approve, BSM AI works in that same open tab.
- If the panel shows no sign-in, sign in to the website in a normal tab and click ⟳ in the panel.

It installs the same way in Microsoft Edge from `edge://extensions`.

## Safety

- The AI uses only the session's tab: your open tab (when you asked from the panel and approved its site), otherwise its
  own "BSM AI" tab.
- The address of an open banking, payment or account page is never sent to BSM AI.
- Every request needs an approval card first (plan + sites); every Send/Submit/Pay/Delete/Save needs a separate card.
- It never types into password, OTP, PIN or card number fields, or into a box from another site inside the page.
- It types like a real keyboard (Google Sheets and Docs ignore anything else), through Chrome's debugger on its own
  tab only. Chrome shows "BSM AI started debugging this browser" while it types; **Cancel** on that bar stops BSM AI.
- It does not work on the BSM AI site, Google account pages, or banking and payment sites.
- The blue bar at the top of the page, or **Stop** in the panel, stops it at once.

## Tests

`node --test tests/lib.test.js`
