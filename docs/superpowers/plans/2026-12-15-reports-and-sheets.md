# Reports as CSV / Google Sheet + AI-made sheets — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff get any database report as a clean CSV or a Google Sheet in one click, and every model can make new Google Sheets; Claude's Excel files open in Google Sheets too.

**Architecture:** A new `app/gsheets.py` owns all Google Sheets/Drive writes (user's own token, `drive.file` scope), value conversion and CSV. `tools.py` gets the `mydrive_create_sheet` tool; `main.py` gets CSV / sheet / to-sheet / reports endpoints that read SQL only from the user's own saved messages. The web app turns "Save table" into a report card, shows a sheet card for the tool, adds the to-sheet button to Excel files, and renames Saved tables to Reports.

**Tech Stack:** FastAPI + requests + Postgres (api), Next.js 16 / React 19 (web).

**Spec:** `docs/superpowers/specs/2026-12-15-reports-and-sheets-design.md`

## Global Constraints

- New scope: `https://www.googleapis.com/auth/drive.file`, added to `google_login.SCOPES`.
- Limits: 10 tabs, 10,000 rows per tab, 200,000 cells per sheet; SQL tabs and CSV re-run SQL up to 10,000 rows.
- Money format `"₹#,##,##0.00"`, date format `dd-mm-yyyy`; header bold, light fill, frozen, filter, auto width.
- CSV: UTF-8 with BOM, numbers unquoted, dates `dd-mm-yyyy`.
- No approval card for creating a sheet; existing sheet edits keep their approval.
- All user-facing messages in Hinglish. Tests never call real Google (monkeypatch `gsheets._http`).
- Endpoints never accept raw SQL from the client: SQL is read from the caller's own saved message.
- No commit or push until the owner says so (branch `reports-sheets`).

## Review Focus

1. A data cell that starts with `=`, `+`, `-` text or `@` (e.g. a party name "=ABC") must stay plain text in the sheet and the CSV — test in Task 1 (`test_text_that_looks_like_formula_stays_text`).
2. User signed in with Google but without the new scope gets the "dobara Google se login karo" message, not a 403 crash — Task 1 (`test_missing_scope_asks_to_login_again`).
3. A message id from someone else's chat on CSV/sheet endpoints gets 404 — Task 2 (`test_report_csv_only_for_own_chat`).
4. A query with more than 10,000 rows: CSV/sheet carry the first 10,000 and say so — Task 1 (`test_sql_tab_capped_at_limit`).
5. Hindi text and ₹ survive the CSV round trip — Task 1 (`test_csv_has_bom_and_hindi`).

---

### Task 1: `gsheets.py` — scope, values, CSV, create, Excel conversion

**Files:**
- Create: `apps/api/app/gsheets.py`
- Modify: `apps/api/app/google_login.py` (FILE_SCOPE, SCOPES, `can_create_files`)
- Modify: `apps/api/app/store.py` (table `sheets_made`; `artifacts.sheet_url` column; add `sheets_made` to `APP_TABLES`)
- Test: `apps/api/tests/test_gsheets.py`

**Interfaces (produces):**
- `google_login.FILE_SCOPE: str`; `google_login.can_create_files(email: str) -> bool`.
- `gsheets.SheetError(ToolInputError)` — Hinglish, safe to show. `gsheets.RELOGIN` message constant (contains "dobara Google se login").
- `gsheets._http(email: str, method: str, url: str, *, json: dict | None = None, data: bytes | None = None, headers: dict | None = None) -> dict` — the only place that talks to Google.
- `gsheets.sql_rows(sql: str) -> tuple[list[str], list[list], bool]` — read-only, cap 10,000.
- `gsheets.guess_format(column: str, values: list) -> str` — `rupee|number|percent|date|text`.
- `gsheets.cell(value) -> dict` — Sheets `ExtendedValue`: numbers → `numberValue`, `date/datetime` → serial `numberValue`, bool → `boolValue`, `None` → `{}`, everything else `stringValue` (so "=x" stays text). Formulas only via the `formulas` field → `formulaValue`.
- `gsheets.build_tabs(tabs: list[dict]) -> list[dict]` — validates spec input, runs `sql` tabs, returns `[{"name","columns","rows","formats","formulas","truncated"}]`.
- `gsheets.create(email: str, title: str, tabs: list[dict], conversation_id: str = "") -> dict` → `{"url","spreadsheet_id","title","tabs":[{"name","rows","truncated"}]}`; one `spreadsheets.create`, then one `:batchUpdate` with `updateCells` (rows in chunks of 2,000), header format, frozen row, basic filter, number formats, `autoResizeDimensions`; inserts a `sheets_made` row.
- `gsheets.from_file(email: str, data: bytes, name: str, mime: str, conversation_id: str = "") -> dict` → `{"url","spreadsheet_id","title"}` via Drive multipart upload with target mimeType Google Sheet.
- `gsheets.csv_bytes(columns: list[str], rows: list[list]) -> bytes`.

- [ ] **Step 1: Write failing tests** in `tests/test_gsheets.py` (monkeypatch `gsheets._http` with a recorder; `google_login.can_create_files` → True unless the test says otherwise):
  - `test_csv_has_bom_and_hindi`: `csv_bytes(["Party","Amount","Date"], [["राम ट्रेडर्स ₹", 1500.5, date(2026,12,15)]])` starts with `b"\xef\xbb\xbf"`, decodes to contain `राम ट्रेडर्स ₹`, `1500.5` unquoted, `15-12-2026`.
  - `test_text_that_looks_like_formula_stays_text`: `cell("=ABC") == {"stringValue": "=ABC"}`; CSV of `"=ABC"` is `'=ABC`; `cell(-5) == {"numberValue": -5}`.
  - `test_guess_format`: `guess_format("balance_amount",[1,2]) == "rupee"`, `("qty",[1,2]) == "number"`, `("bill_date",[date(...)]) == "date"`, `("party",["A"]) == "text"`.
  - `test_create_builds_formatted_sheet`: `create("deepak@bhaskarsilkmills.in","Outstanding",[{"name":"Dec","columns":["Party","Balance"],"rows":[["A",10]]}])` returns the fake url; the batchUpdate body contains `frozenRowCount: 1`, a `setBasicFilter`, `autoResizeDimensions`, the rupee pattern on column B, and the header `textFormat.bold`.
  - `test_sql_tab_capped_at_limit` (db): monkeypatch `gsheets.ROW_LIMIT = 3`; a SQL tab over a 5-row query gives 3 rows and `truncated: True`.
  - `test_formulas_and_limits`: formula `{"cell":"C2","formula":"=A2*B2","fill_down":true}` on 3 rows produces `formulaValue` in C2..C4; 11 tabs → `SheetError`; a tab with both `sql` and `rows` → `SheetError`.
  - `test_missing_scope_asks_to_login_again`: `can_create_files` → False ⇒ `create(...)` raises `SheetError` whose text contains "dobara Google se login"; a Google 403 from `_http` gives the same message.
  - `test_from_file_converts_excel`: `from_file(...)` posts to the upload URL with `uploadType=multipart` and metadata mimeType `application/vnd.google-apps.spreadsheet`, returns the url.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_gsheets.py` (from `apps/api` with the env from the summary). Expected: collection error, no module `gsheets`.
- [ ] **Step 3: Implement** the interfaces above. `_http` gets the token from `google_login.access_token(email)`, maps 401/403 → `SheetError(RELOGIN)`, other non-2xx → Hinglish error with the status; `data` uploads send `multipart/related`.
- [ ] **Step 4: Run** the same command. Expected: all pass.

### Task 2: tool + endpoints

**Files:**
- Modify: `apps/api/app/tools.py` (tool `mydrive_create_sheet` in `MYDRIVE_TOOLS`, `plugin=None`, sync `run` using `google_login.CURRENT_USER`)
- Modify: `apps/api/app/main.py` (endpoints below; `/api/artifacts` returns `sheet_url`)
- Test: `apps/api/tests/test_reports_api.py`

**Interfaces:**
- Consumes Task 1 (`gsheets.create`, `gsheets.from_file`, `gsheets.csv_bytes`, `gsheets.sql_rows`).
- Tool input schema: `{title: string, tabs: [{name, sql?, columns?, rows?, formulas?, formats?}]}` (required `title`, `tabs`); result is `create(...)`'s dict plus `"kind": "sheet"`.
- `GET /api/reports/csv?message=<id>&step=<tool_call id>` → `text/csv` attachment named `<title>.csv`.
- `POST /api/reports/sheet {message, step, title?}` → `create(...)` result.
- `POST /api/files/{file_id}/to-sheet` → `from_file(...)` result; 400 unless name ends `.xlsx`/`.xls`/`.csv`.
- `GET /api/reports` → `{"saved": [...artifacts with sheet_url], "sheets": [...sheets_made for this user]}`.
- `PATCH /api/artifacts/{aid} {sheet_url}` to remember a made sheet.
- Helper `_report_sql(request, message_id, step_id) -> tuple[str, str]` → `(sql, title)`: message must belong to the caller's chat (`_own`), step must be a `tool_call` named `sql_query`; else 404.

- [ ] **Step 1: Failing tests** in `tests/test_reports_api.py` (db; `gsheets._http` monkeypatched):
  - `test_report_csv_from_saved_answer`: run a chat with a fake provider that calls `sql_query` on a seeded table, then CSV endpoint returns BOM + header + rows.
  - `test_report_csv_only_for_own_chat`: other user's token → 404.
  - `test_report_sheet_makes_sheet`: returns url; `/api/reports` lists it under `sheets`.
  - `test_tool_creates_sheet_without_approval`: agent run with the tool → no `approval_required`, `tool_result.result.url` present.
  - `test_to_sheet_only_for_spreadsheets`: a `.pdf` file → 400; `.xlsx` (provider download monkeypatched) → url.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_reports_api.py`. Expected: FAIL (404 routes / unknown tool).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** it, then the whole API suite `uv run pytest -q`. Expected: all pass.

### Task 3: web

**Files:**
- Modify: `apps/web/src/components/Chat.tsx` (report card replaces "Save table": CSV, Google Sheet, Save; sheet card for `mydrive_create_sheet` results; "Open in Google Sheets" next to spreadsheet file buttons; relogin link `${API_URL}/api/auth/google/start?consent=1&next=<current path>` when an error mentions "dobara Google se login")
- Modify: `apps/web/src/lib/turns.ts` (`sheetsMade(turn): {url,title,tabs}[]`; `lastSqlStep(turn): {id, result}`)
- Modify: `apps/web/src/lib/api.ts` (`downloadReportCsv(messageId, stepId, title)`)
- Move/rename: `apps/web/src/app/artifacts/page.tsx` → title "Reports", lists saved + sheets made, CSV and Google Sheet buttons
- Modify: `apps/web/src/components/Sidebar.tsx` ("Reports" in the main nav after Skills, out of the settings menu)

- [ ] **Step 1:** Implement; `npx tsc --noEmit` and `npx eslint src` clean.
- [ ] **Step 2:** Browser check on the local preview: ask a data question, the report card shows, CSV downloads with BOM; Reports page in the sidebar.

### Task 4: docs + final checks

- [ ] README (repo root, Google sign-in section): add the `drive.file` scope on the OAuth consent screen; users sign in with Google once more.
- [ ] Full API suite, connector suite, web tsc/eslint/build. Expected: all green.
- [ ] Self-review of the whole diff (no subagents: the owner has not asked for them).
