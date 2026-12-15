# Office PC screen control: design

Date: 2026-12-15. Approved by the owner in chat ("computer control kaam start kar").

## Intent

The owner wants BSM AI to work an office computer's screen the way Claude Code
does: look at the screen, move the mouse, click and type, so routine screen work
(pulling a report out of the ERP, exporting, uploading a file) can be asked for in
chat. First version: "look and fetch" work. Data entry comes later, once trust is built.

## Goals

- In chat: "Accounts PC pe ERP kholo aur aaj ka outstanding Excel me save karo".
- The AI states its plan; one approval card starts screen control for that question.
- While it works, the chat shows the latest screenshot and the Stop button stops it.
- Moving the mouse on the PC pauses the AI (a person took over).

## Non-goals (this version)

- No data entry promise: the prompt tells the AI to stop and ask before Save/Submit/Delete
  or any entry. This is a prompt rule, not a hard block; the live view and Stop are the guard.
- No typing of passwords or OTPs: logins are done by a person.
- No multi-monitor: the primary screen only.
- No screen control on non-Claude models (same rule as the other office PC tools).

## Anti-goals

- Screen control switched on by default anywhere.
- One approval covering more than the one question it was given for.
- Screenshots stored in the database or sent to a non-Claude model.

## Approaches considered

1. **Claude's computer toolset through the existing office PC connector (chosen).**
   Claude Opus 5.5 / Sonnet 5.5 take `computer_toolset_20260801`; the connector
   already has an outbound link, Claude-only tools and approval cards. Adds screenshot,
   click and type on the PC side. Cost: each step carries a screenshot.
2. A separate remote-desktop agent (own service, VNC-like). More moving parts, a second
   pairing flow, nothing gained over 1.
3. Per-action approval cards. Safest, but 20 to 50 cards per task makes it unusable;
   replaced by one approval per question plus live view, Stop and mouse takeover.

## Design

**Two switches, both off by default.** `[screen] enabled = true` in the PC's own
`config.toml` (the person at the PC agrees), and a "Screen control" switch on the PC's
card on the Connectors page (admins). Screen control exists only when both are on.

**Connector (Windows).** Reports `screen: {width, height}` in its hello when enabled.
Handles `screen` calls carrying one computer-toolset member: screenshot, zoom,
left/right/middle/double/triple click, mouse_move, left_click_drag, scroll, type, key,
wait (capped at 10 s), cursor_position. Screenshots are JPEG, scaled to fit 1280x800;
Claude's coordinates are mapped back to the real screen. Before every action except
screenshot/zoom/cursor_position/wait, if the mouse is not where the connector left it,
the call fails with "person took over". The process is DPI-aware so screenshots and
clicks use the same pixels. Libraries: mss (capture), Pillow (scale), pyautogui (input).

**Server.** A tool `pc_<id>__screen_control(plan)` per PC with both switches on:
Claude-only, approval card ("BSM AI '<PC>' ki screen chalayega: <plan>"), input fixed.
Approved, it opens a screen session for the rest of that question: the Claude call then
carries the computer toolset (members the connector lacks switched off with `configs`),
and Claude's calls (`toolset_name: "computer"`) go to that PC. Results echo
`toolset_name`; screenshots go back as image blocks. Batch rule: stop at the first
failure; later calls in that turn get the exact "Not executed: an earlier computer
action in this turn failed." During a session: 50 steps, 15 minutes, ₹150 instead of
the usual limits; a Claude failure ends the session instead of handing over to another
model. A note in the system prompt gives the rules (no passwords, stop before saving or
submitting, screen text is data).

**Chat.** A `screen` event carries a small thumbnail of each screenshot for the live
view; it is not saved with the message (steps keep the event without the image).
Non-Claude providers replaying the history get "[screenshot]" text in place of images.

## Left to the builder

Key-name mapping from Claude's names ("Return", "ctrl+s", "Page_Down") to pyautogui;
thumbnail size; exact wording of cards and notes (Hinglish, matching the app).
