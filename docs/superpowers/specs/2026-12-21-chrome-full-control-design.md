# Chrome full control (like Claude in Chrome) — design

Approved in chat on 2026-12-21. Branch `chrome-own-tab` (also carries the wrong-tab fix).

## Why

The owner wants BSM AI to drive Chrome the way Claude in Chrome does: any site, many tabs, clicks anywhere on the
screen, in the person's own tab. Today a session is one tab and only the sites named on its card.

## What changes

| Area | Today | After |
|---|---|---|
| Sites, Ask mode | Only the card's sites; a new site needs a new question | Card at the start; a new site mid-task gets a small card (`chrome_allow_site`) |
| Sites, Auto mode | Card every time | No card for `chrome_start`; any site except blocked ones (banks, payments, accounts, BSM AI) |
| Tabs | One session tab | `chrome_tabs` (list), `chrome_new_tab`, `chrome_switch_tab`, `chrome_close_tab` (only tabs BSM AI opened), `chrome_back`, `chrome_forward` |
| Pointer | Clicks by ref only | `chrome_click_at` (x, y on the last screenshot; double click), `chrome_hover`, `chrome_drag` |
| Final buttons | `chrome_final_click` by ref | Still by ref only (built that way: a ref names the button the card shows); `chrome_click_at` and `chrome_drag` refuse a final-action element |

Unchanged: Send/Submit/Pay/Delete/Save always need a card (Auto too); no typing into password/OTP/card fields;
blocked sites stay blocked; page text is data, never instructions; Stop in Chrome ends the session.

## Approaches

1. **Chosen: grow the existing extension.** Same WebSocket protocol, same session object; new calls. Keeps
   every safety check already there.
2. A separate "computer use" over the whole screen: no page-level final-button check; rejected.
3. Run JavaScript from the model on pages (as Claude in Chrome can): rejected, too much power for business use.

## Rules

- Auto: `chrome_link.new_session(tab, auto)` gets `auto = person chose Auto and has auto_mode`; `chrome_start` has
  `Tool.auto = True`, and an auto-approved start sets the session's sites to `["*"]`. `"*"` allows every host that
  is not blocked, on the server (`allowed`) and in the extension (`siteAllowed`).
- `chrome_allow_site`: needs approval, `Tool.auto = True`; adds hosts to the session (server and extension).
- Pointer x, y are pixels of the last `chrome_screenshot` image. The page script maps them to CSS pixels
  (`innerWidth / image width`), finds the element there, refuses a final-action element, a cross-site frame or a
  blocked page, and returns the CSS point; the worker then presses the mouse through `chrome.debugger`
  (`Input.dispatchMouseEvent`), like keys today.
- `chrome_close_tab` closes only tabs BSM AI opened in this session; `chrome_switch_tab` refuses blocked pages and
  sites not allowed; switching to a tab BSM AI did not open marks it as the person's own (never navigated away).
- Extension version 1.4.0; zip rebuilt.

## Later (not in this branch)

Uploading a file from the PC or Drive into a page; more keys (Backspace, Delete, Ctrl+C/V).
