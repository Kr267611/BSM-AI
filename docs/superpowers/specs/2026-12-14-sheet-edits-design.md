# Sheet edits in plain language — design

## Why

Staff want to change Google Sheets (for example "Master Scoring") by typing what they want in their own words —
Hinglish, Hindi or English, any phrasing — and have the agent make the change after one confirmation.
Today the agent must write an exact cell address (`FMS!H5`) itself, the approval card shows only that address,
there is no record of changes, and nothing can be undone. One wrong row or column number changes the wrong cell.

## Goals

- The person describes changes in plain language; they never need to know cell addresses, row numbers or exact
  column headings. Examples that must work:
  - "Master Scoring mein Ramesh ka score 82 kar do aur Suresh ka status Review"
  - "jinka score 50 se kam hai unka status 'Review' kar do"
  - "Total column mein formula lagao: score ka 40% plus attendance ka 60%"
  - "Ramesh ki row mein grade daalo, 80 se upar A warna B" (agent writes the `=IF(...)` formula)
  - "naya banda jodo: Amit, score 70, status Active"
- One confirmation card for the whole request, showing exactly what the agent understood:
  row, name/key, column, before, after. Nothing is written before "Haan, badlo".
- Values and formulas both. The card shows the formula text, before and after.
- Every write is recorded (who, when, sheet, cell, before, after) and can be undone from a "Sheet changes" page.

## Non-goals (this round)

- People's own Drive sheets (needs a wider Google permission) — later, separately.
- Excel (.xlsx) files — later: agent writes a changed copy, never the original.
- Formatting, colours, new tabs, deleting rows or columns.

## Anti-goals

- Never write a cell the person did not see on the card.
- Never guess between two matching rows or two matching sheets: ask.
- Never overwrite a cell someone else changed after the card was shown.

## Approaches

1. **Keep the address tool, improve the card and add a log.** Fastest (half a day) but the model still writes
   addresses, so the wrong-cell risk stays.
2. **Server finds rows and columns (chosen).** The model sends intent: sheet, tab, which rows (a key value or a
   simple condition) and what to set per column (value or formula). The server resolves headings and rows,
   builds the card, and writes only what the card showed. 1–2 days. Picked by the user.
3. Sync sheet to a database table, edit there, write back. Rejected: two copies of the data can drift.

## How it works

- New tool `sheet_edit` (in `mcp_servers/gdrive.py`, needs approval) replaces direct use of
  `sheet_update_cells` / `sheet_append_row` in the prompt; those stay for backward compatibility.
- Input from the model: spreadsheet (name or id), tab (optional), and a list of changes. Each change:
  - rows: `{"match": {"<column>": "<value>"}}` or `{"where": "<column> <op> <value>"}` (ops: = != < <= > >= contains),
    or `{"new_row": true}`;
  - set: `{"<column>": "<value or =formula>"}`; a formula may use `{row}` for the row number
    (`=B{row}*0.4+C{row}*0.6`) so one change fills a whole column correctly.
- Column names match headings loosely (case, spaces, Hindi/English synonyms the model passes); an unmatched
  column stops the change with the list of real headings so the model can retry or ask.
- Server reads current values **and formulas** of the target cells, then sends the approval card:
  `row | key | column | before | after`, a count, and warnings (formula being replaced by a plain value; formula
  column changing). Over 50 rows: refused, ask to narrow down.
- On approve: re-read the same cells; if any differs from "before", do not write — say the sheet changed and
  rebuild the card. Otherwise write in one batch (`USER_ENTERED`), then read results back; report errors like
  `#REF!` / `#ERROR!` with an Undo button.
- Log table `sheet_changes` (id, run_id, user, spreadsheet, tab, cell, before, after, at, undone_at).
  "Sheet changes" page lists them; Undo writes "before" back (formula text if it was a formula) after the same
  "changed since?" check.

## Who may edit (decided 2026-12-14)

- Any person signed in **with Google who has also connected their Drive on the Connectors page** may approve
  sheet edits (and Undo). The log records their Google email. Others signed in with Google may preview only and get
  "Pehle Connectors page pe apni Google Drive jodo".
- Writes still go through the service account, so this is the app's own gate: Google's per-sheet View/Edit
  sharing is NOT checked. Any approved person can change any sheet in the shared folder. (Option "write with each
  person's own Google permission" was offered and not chosen.)
- Password login (one shared identity) may preview but **not** apply: the apply tool refuses with
  "Sheet badalne ke liye Google se login karo". Scheduled/report runs keep auto-rejecting every approval.
- Enforced in the server at `sheet_edit_apply` and the Undo endpoint, not in the prompt.

## Build-spec additions (from reading the current code)

- Split the tool in two: `sheet_edit_preview` (read-only) saves a plan in a new `sheet_plans` table and returns
  `plan_id` + the table; `sheet_edit_apply(plan_id)` needs approval and its card renders the **saved plan**, never
  model text. Today's approval endpoint accepts an edited `input`; for apply, an edited input is refused.
- Pending approvals live in memory today, so plans are stored in the database with status
  pending/applying/applied/rejected/stale/expired/unknown and expire after 15 minutes (proposed).
  `plan_id` is the operation key: approving twice returns the first receipt; the switch to "applying" is atomic.
- `new_row` resolves the exact empty row at preview and writes that range (no append), so a repeat cannot
  add a duplicate row.
- After a timeout on write: re-read. All cells = after → applied; all = before → stale, new preview and new card;
  mixed → unknown, show which cells changed and offer Undo; never retry the write blindly. If the write succeeded
  but saving the log failed, retry only the log save.
- Row matching: trimmed, case-insensitive exact match; zero or several matches return candidates, never a pick.
  Numeric `where` conditions skip blank/text cells and the card counts them as skipped. At most 3 previews per run.
- Undo also checks "cell still equals after"; it restores formula text; for a new row it clears the cells.

- Decided while planning: the old `sheet_update_cells` / `sheet_append_row` tools stay in the MCP server but are
  hidden from the agent, otherwise the model could write around the card and the Drive-connected rule.

## Live steps, like Claude (user asked 2026-12-14)

- The chat already opens the step list while a run is working, but hides it when an approval card appears
  (`Chat.tsx`: `showSteps = open ?? (running && !approval)`). For this feature the steps stay visible above the card.
- Each stage shows one plain Hinglish step line as it happens, for example:
  "Sheet padh raha hun: Master Scoring › Sheet1" → "Column mile: Name, Score, Status" →
  "Rows mili: Ramesh (row 5), Suresh (row 9)" → "Aapki approval ka intezaar: 2 badlaav" →
  "Approve hua · dobara check: sheet nahi badli" → "Likh diya: 2 cells" → "Wapas padha: koi error nahi".
  Failures show as their own step ("Sheet badal gayi thi, naya card bana raha hun").
- Saved in the message's steps so the same list shows when the chat is opened later.

## Left to the builder

Exact card layout, page styling, how loose heading matching is beyond case/space, test fixtures (sample data only).
