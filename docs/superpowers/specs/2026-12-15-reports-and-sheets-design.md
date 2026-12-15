# Reports as CSV / Google Sheet, and new sheets made by the AI — design

Date: 2026-12-15. Status: waiting for approval.

## Why

Staff ask BSM AI for reports (outstanding, dispatch, party-wise sales) and then need them outside the chat:
to send, to filter, to keep working on. Today the table stays in the chat; "Saved tables" (hidden in the
account menu) gives only a CSV of database answers. The owner also wants the AI to **make new sheets
itself, the way Claude does** (tabs, formulas, formatting), on every model, not only on Claude.

"Perfectly" means: the numbers in the file are exactly the numbers in the data (the model never retypes
rows), the file opens cleanly (Hindi and ₹ readable, numbers are numbers, header frozen), in one click.

## Goals

1. **Report card** under every answer that has a database table (today's "Save table" spot):
   report name, row count, buttons **CSV**, **Google Sheet**, **Save**.
2. **New Google Sheet tool for every model** (`mydrive_create_sheet`): the AI decides tabs, columns,
   rows or a database query per tab, formulas and formats; the server builds the sheet in the user's
   own Google Drive and the chat shows an **Open sheet** card.
3. **Claude's Excel → Google Sheet**: every Excel file Claude makes (download button today) gets a
   second button **Open in Google Sheets**, which converts it into a sheet in the user's Drive.
4. **"Saved tables" becomes "Reports"**, moved into the main sidebar; each saved report keeps its
   CSV / Google Sheet buttons and remembers the sheet link once made.

## Non-goals

- Editing existing sheets: stays exactly as today (preview + approval + undo).
- Charts made by the sheet tool. Charts come through route 3 (Claude makes Excel with charts, then convert).
- A company shared folder for reports (owner chose each user's own Drive).
- Excel files from free models (they have no code execution).
- Sharing a sheet with others automatically: the user shares it from Google as usual.

## Anti-goals (a failure even if it "works")

- A sheet whose numbers differ from the database because the model copied rows by hand.
- The app touching any of the user's other Drive files.
- A cryptic failure for someone who logged in with the company password instead of Google.

## Approaches considered

1. Sheet tool for all models (server builds the sheet from the AI's spec). Works everywhere; no charts.
2. Convert Claude's Excel into a Google Sheet. Richest result; Claude models only.
3. **Both (chosen by the owner)**: 1 for every model, plus 2's button on every Claude Excel file.

## How it works

### Google access

- Add the `https://www.googleapis.com/auth/drive.file` scope to Google sign-in (`google_login.SCOPES`).
  It lets the app create files and touch **only the files it created**; it is a non-sensitive scope.
- Existing users have tokens without it. When a sheet is needed and the scope is missing, the answer
  says, in Hinglish, "Google Sheet banane ke liye ek baar Google se dobara login karo", with a button
  that starts Google sign-in with consent (the existing `auth_url(..., consent=True)` flow).
- Someone signed in with the company password (no Google): CSV still works; the Sheet button and tool
  explain that Google sign-in is needed.
- Owner/staff action outside the code: add the scope on the Google Cloud OAuth consent screen
  (steps go in the README). Nothing is set from my tools.

### The sheet tool `mydrive_create_sheet` (all models)

Input (validated server-side):
- `title` (required, ≤ 100 chars).
- `tabs` (1–10). Each tab: `name`, and **either** `sql` (a read-only SELECT/WITH on company data) **or**
  `columns` + `rows` (for data that did not come from the database, e.g. from a Drive file or the PC).
- Optional per tab: `formulas` — cells like `{"cell": "E2", "formula": "=C2*D2", "fill_down": true}`
  or a totals row; `formats` — per column `rupee | number | percent | date | text`.

What the server does:
- `sql` tabs: runs the query with the existing read-only runner (`db.run_readonly`, which already
  refuses app tables), up to **10,000 rows**, and writes the result straight in. The model never copies rows.
- Creates the spreadsheet in the user's Drive with the user's token, writes values with
  `USER_ENTERED` in chunks of 2,000 rows, then one formatting pass: bold header with light fill,
  header row frozen, filter on the header, auto column width, the requested number formats
  (₹ `#,##,##0.00` Indian grouping, dates `dd-mm-yyyy`). Columns with no format given are guessed
  from the data (numbers right-aligned, money-looking names like amount/balance/rate → ₹).
- Returns `{url, spreadsheet_id, title, tabs: [{name, rows}]}`; the chat shows a **sheet card**
  (title, tabs with row counts, **Open sheet** button opening a new browser tab).
- Limits: 10 tabs, 10,000 rows per tab, 200,000 cells per sheet; over that the tool refuses with
  a Hinglish message to narrow the report.
- **No approval card**: it only makes a new file in the asker's own Drive. Editing old sheets keeps
  its approval.
- Records each created sheet (user, conversation, title, url, created_at) so Reports can list it.

### Report card (database answers)

- Shown where "Save table" is now, for the last `sql_query` result of the answer.
- **CSV**: server endpoint `GET /api/reports/csv?message=<id>&step=<id>` re-reads the SQL from the
  saved message (only for the owner of that chat), re-runs it read-only up to 10,000 rows, and returns
  UTF-8 with BOM (Excel shows Hindi and ₹ right), numbers unquoted, dates `dd-mm-yyyy`, file named
  after the report. The client never sends raw SQL to this endpoint.
- **Google Sheet**: same source, through the same sheet builder as the tool (one tab, auto formats).
- **Save**: saves to Reports (the existing `artifacts` table, plus the sheet link when one exists).

### Claude's Excel → Google Sheet

- `POST /api/files/{file_id}/to-sheet`: checks the file belongs to the user's chat (existing `_own`),
  downloads it from Claude (existing provider download), uploads it to the user's Drive with conversion
  to a Google Sheet (Drive multipart upload, target mimeType spreadsheet), returns the URL.
- Only for `.xlsx`/`.xls`/`.csv` files. The button sits next to the existing download button.

### Reports page

- Rename "Saved tables" to "Reports", move it from the account menu into the main sidebar.
- Lists saved reports and sheets the AI made (newest first): title, date, rows, **CSV**,
  **Google Sheet** (opens the stored link, or makes one), delete.

## Constraints

- Hinglish for all user-facing messages; no personal names or real emails in tests.
- Secrets stay in `.env`/Render; the new scope needs no new secret.
- Tests run against fake Google HTTP (no real Google calls in CI).
- No commit or push until the owner says so.

## Left to the builder

- Exact card layout and icons (match today's file buttons and approval card style).
- Column-type guessing rules beyond the ones named above.
- How the "login again" button looks in chat.
