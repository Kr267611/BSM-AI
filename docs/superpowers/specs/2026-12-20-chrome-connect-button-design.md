# Connect Chrome without a key: design

Approved in chat on 2026-12-20 ("Build it").

## Why

Connecting the Chrome extension means making a key on the Connectors page, copying it, opening the panel's settings
and pasting it. The desktop app connects with one click and no key; Chrome should too. The chat inside the side panel
is already signed in to the website (the frame shares the site's storage because the extension has host permission),
so the website can make the key and hand it to the extension.

## What the person sees

- The side panel shows a **Connect this Chrome** button under the status line when the extension has no key, or when
  the server said the key is wrong or is in use in another Chrome.
- Click: the status says "Connecting this Chrome…"; the chat below makes a key for the signed-in Google account and
  gives it to the extension; the extension saves it and connects; the status says "Connected (…)".
- If the chat is not signed in with Google, the status says why ("Sign in with Google in the chat below, then click
  Connect this Chrome again.") using the server's own message when there is one.
- The settings (gear) stay: a key can still be pasted, and the server and website addresses changed.

## Rules

- The website gives a key only to the BSM AI extension: the request must come from the parent frame, from the origin
  `chrome-extension://oagfbncmihdlcaafmlibdjljbfcoaaej`, and the key is posted only to that origin. The ID is fixed by a
  public `key` in `manifest.json` (no private key is kept or needed for unpacked installs).
- The panel takes a key only from its own chat frame, from the website origin it loaded.
- One click makes one key (one device row, named "Chrome on <platform>"). Nothing else changes on the server: the
  existing `POST /api/chrome/devices` (Google sign-in required) makes it.
- Extension version 1.3.0 (approved). Everyone reinstalls once from the new zip; the old extension keeps working
  until removed. No desktop release.

## Approaches

1. **Button in the panel; the website makes the key; postMessage with fixed origins** (chosen): no new server route,
   one click, the key never crosses into another extension.
2. A `/link` page with a one-time code and PKCE like the desktop app, via `chrome.identity.launchWebAuthFlow`: more
   moving parts and a new server route; the auth window may not see the site's saved login.
3. A button inside the chat UI: the person looks at the panel's status line when it is not connected, so the button
   belongs there.

## Not doing

- Removing old devices automatically; the Connectors page already lists and removes them.
- Chrome Web Store packaging.
