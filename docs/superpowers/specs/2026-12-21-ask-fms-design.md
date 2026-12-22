# Ask FMS — design

## Why

The owners want one place, inside the FMS panel, where they can ask anything about FMS in plain words and get the
same numbers the panel shows: a doer, a system or sheet, the scoring logic, which formula sits where in a sheet,
which doers are weak and which are good in each department. Today the FMS Bot lives on the chat page, its
instructions point at old sample tables, and the chat cannot see the system list, multi-week scores, weak spots,
the score settings or a sheet's formulas.

## What the person sees

A new tab **Ask FMS** in the FMS panel (`/fms?tab=ask`). It is the FMS Bot's chat, inside the panel:
a message box, ready questions ("Weakest doers this month", "Which systems need setup?", "How is the score worked
out?", "Show late jobs in a system"), answers with tables, the usual steps and approval cards. "New chat" starts
over. The chat is saved like any other chat (it shows in the chat list with the FMS Bot mark).

## What the FMS Bot can do (new chat tools, all limited to the person's FMS departments)

| Tool | What it gives |
|---|---|
| `fms_systems` | Systems by name or department: state (Connected, Setup pending, Sheet won't open, Layout changed, Link only, Not rolled out), HOD / PC / owner, sheet link and tab, last read, last error, stages with their doers, last accuracy check. |
| `fms_scores` (extended) | Score of a department, a system, a doer, or a doer in a system, for one week or several weeks pooled; or the jobs behind it (filter system, doer, stage, late now). |
| `fms_weak_spots` | The weak spots tab's lists for 1–8 weeks; also the best doers (same lists, highest first). |
| `fms_scoring` | How the score works: the formula, what a stage-job is, Late / Pending, colour limits and week start from settings, the 5-job rule; with a system, also its skill (stages, doers, Rules tab). |
| `fms_sheet_rows` | Live rows of a system's sheet: header plus chosen rows, with each cell's value and formula, so the bot can say which formula is where (e.g. a Plan date column). At most 30 rows per call. |
| `fms_refresh` | Read a system's sheet again now (people with FMS edit). Changes nothing outside BSM AI. |

Existing FMS Bot actions stay: WhatsApp reminders and sheet edits, always with an approval card.

## Rules

- Everyone with the FMS module gets these tools; each answer covers only their departments. The `dept_` SQL
  tables stay as they are for people with full company data.
- Ask FMS needs the Chat module too (it is a chat); without it the tab says so.
- The bot answers in the language of the question.
- A sheet's rows are read only for systems the person may see; a sheet from someone's own Drive is read with the
  login of the admin who added it, as the panel already does.

## Non-goals

- Setting up systems, importing the list or running the accuracy check from chat: those stay buttons in the panel.
- Writing to sheets without a card.

## Approaches

1. **FMS Bot chat embedded in the panel + new FMS tools (chosen).** Reuses the chat, steps, cards and history.
2. A separate small chat only for the panel: duplicate code, no cards or history.
3. A link from the panel to the chat page with the FMS Bot: leaves the panel, which the owners did not want.

## Builder's calls

- Tools live in `fms_chat.py` (pure-ish functions over `departments`), registered in `tools.FMS_TOOLS`
  (module fms:view, `fms_refresh` fms:edit). Sheet rows use `sheet_edit.IO.get` (shared folder) or
  `drive_edit.UserSheetIO(added_by)` (own Drive).
- `Chat` gets an `embedded` mode with a fixed bot: no URL changes, own "New chat" button, bot starters.
- FMS Bot instructions are rewritten around the new tools; the bot's starter questions are updated.
