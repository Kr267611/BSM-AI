# BSM AI Chrome extension

BSM AI chat in Chrome's side panel, like Claude in Chrome. BSM AI works on the tab you are on (after your approval).

## Install (once)

1. On the BSM AI website, go to **Connectors** → **Chrome** → "Download the extension" (zip). Unzip it into a folder.
2. In Chrome open `chrome://extensions` → turn on **Developer mode** (top right) → **Load unpacked** → choose that folder.
3. Sign in to the BSM AI website once in a normal tab.
4. Click the **B** icon in the toolbar (or the puzzle icon → BSM AI): the chat opens on the right.
5. In the panel click ⚙ → paste the key from **Connect Chrome** on the Connectors page → **Save and connect**. When the top
   says "Connected", you are ready. An admin must turn on the "Chrome control" switch.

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
- It never types into password, OTP, PIN or card number fields.
- It does not work on the BSM AI site, Google account pages, or banking and payment sites.
- The blue bar at the top of the page, or **Stop** in the panel, stops it at once.

## Tests

`node --test tests/lib.test.js`
