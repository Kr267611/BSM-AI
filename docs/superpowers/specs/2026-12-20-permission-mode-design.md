# Permission mode (Ask every time / Auto)

## Why

Every write in chat shows an approval card today. For people who edit company sheets and their own Drive many times a
day, the card for each small change slows them down. Claude has a "Permission mode: Auto" in its + menu; the owner wants
the same in BSM AI, but with the risky actions still behind a card.

## What the person sees

- The **+** button in the question box opens a small menu: **Add a sheet from Drive** and **Permission mode**.
  - **Ask every time** (default): as today, every write shows a card.
  - **Auto**: in-company work runs without a card.
- The line under the question box says which mode is on.
- A call that ran without a card shows in the answer as **Auto done: <what changed>** (also in the steps list).
- People who may not use Auto see the + button as today (it opens the sheet list straight away) and always get cards.

## What runs without a card in Auto

| Action | Auto |
| --- | --- |
| Write to a company (shared folder) sheet, `sheet_edit_apply` | runs; Undo stays on Drive changes |
| Write to the person's own sheet, `mydrive_sheet_edit_apply` | runs; Undo stays |
| Drive file changes, `mydrive_change_apply` (rename, move, restore, Doc text) | runs |
| Drive plan with a **Move to Trash** in it | card |
| A set task on the person's **own** PC, `run_task` | runs |
| WhatsApp or any message, `wa_send` | card |
| Chrome: start on a website (`chrome_start`) and Send/Submit/Pay/Delete (`chrome_final_click`) | card (other Chrome steps never had a card) |
| Opening a URL on a PC (`open_url`) | card |
| Screen control of a PC | card |
| Tasks on a shared office PC | card |
| Any custom connector (MCP) write | card |

Rulings (made while designing, the owner can change them):

- Screen control still asks: with the mouse and keyboard the AI can reach anything on the screen, messages included.
- Trash still asks, like Delete in Chrome.
- Only the person's own PC: an office PC is shared, so its tasks still ask.
- Without Auto access the + button opens the sheet list straight away, as today (one click less for most staff).

## Who may use Auto

A new Access module **Auto mode in chat** (`auto_mode`, on/off). Admins always have it. The server decides: the chat
request carries `permission: "ask" | "auto"`, and the orchestrator skips a card only when the request said `auto`, the
person has `auto_mode` **at that moment** (access is re-read before every tool call), and the tool says this call may
run without a card. Hiding the menu item is only for looks.

## How it is built

- `Tool.auto: Callable[[dict], bool] | None` in `tools.py`. None = always asks. Set on the two sheet apply tools, on
  `mydrive_change_apply` (False when the plan has a Trash action) and on `run_task` of a personal PC.
- `orchestrator.run(..., auto=False)`. For a `needs_approval` tool: if auto, allowed and `tool.auto(args)` is True, it
  yields `{"type": "auto_approved", "tool", "summary", "card"}` and runs the tool; otherwise the card as today. An error
  inside `tool.auto` means: ask.
- `ChatIn.permission: Literal["ask", "auto"] = "ask"`. Scheduled reports and evals never pass auto.
- Web: `lib/permission.ts` (mode to send, the note under the box), + menu in `SheetPicker.tsx`, mode saved in
  `localStorage` (`bsm:permission`), `auto_approved` handled in `lib/turns.ts`, shown in `RunTrace.tsx` and under the
  answer in `Chat.tsx`, help text in `AccessForm.tsx`.
- CLAUDE.md and ARCHITECTURE.md describe the exception to the approval rule.

## Not in this change

- No per-tool or per-sheet Auto settings.
- No Auto for the Chrome side panel's own pages beyond what the shared chat already does.
