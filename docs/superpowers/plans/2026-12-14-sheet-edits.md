# Sheet Edits in Plain Language — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff change shared-folder Google Sheets by describing the change in their own words; the server turns it into an exact cell plan, shows it on one approval card with live steps, writes only that plan, logs it and lets it be undone.

**Architecture:** The model only expresses intent through two agent tools that live in the API (`app/sheet_edit.py`), not in the MCP server, because the API knows who the user is and owns the database. `sheet_edit_preview` (read-only) resolves headings and rows through two new low-level gdrive MCP tools (`sheet_cells_get`, `sheet_cells_set`), saves a plan in `sheet_plans` and returns its table. `sheet_edit_apply(plan_id)` needs approval; its card is rendered from the saved plan, its input cannot be edited, and the server re-checks, writes, reads back and logs to `sheet_changes`.

**Tech Stack:** FastAPI, Postgres (`store.py`), FastMCP gdrive server (`mcp_servers/gdrive.py`), Google Sheets API v4, Next.js 16 / React 19 / Tailwind v4.

**Spec:** `docs/superpowers/specs/2026-12-14-sheet-edits-design.md` (includes "Who may edit", "Build-spec additions", "Live steps").

## Global Constraints

- No commit and no push until the user asks. Work on a new branch `sheet-edits` cut from the branch holding the Claude-skills work once that work is committed (ask the user; if they decline, build on `claude-skills` and say so).
- Never write a cell the person did not see on the card. Never guess between two matching rows or sheets: return candidates. Never overwrite a cell changed after the card was shown.
- At most 50 rows per plan ("Over 50 rows: refused, ask to narrow down"). Plans expire after 15 minutes. At most 3 previews per run.
- Apply/Undo allowed only for a Google sign-in whose Drive is connected (`google_login.drive_connected(email)`); otherwise: "Pehle Connectors page pe apni Google Drive jodo". Password login (no Google identity): "Sheet badalne ke liye Google se login karo". Enforced in server code, not the prompt.
- Writes use `valueInputOption=USER_ENTERED`. Formulas start with `=`; `{row}` is replaced by the row number.
- Scope: Google Sheets in the shared folder only. No formatting, no new tabs, no deleting rows or columns, no Excel files.
- Tests and fixtures use made-up sample data only; no real names from company sheets.
- All user-facing text in simple Hinglish, matching the app's existing tone.

## Review Focus

1. A number stored as text ("75" vs 75) or with formatting ("₹1,200", "82%") in a `where` comparison: compare on the unformatted value; non-numeric cells are skipped and counted, never silently treated as 0. → Task 2 `test_where_numeric_uses_raw_and_skips_text`.
2. A heading row that is not row 1, or a header with blank columns / duplicate names: duplicate headings are ambiguous and return needs-input. → Task 2 `test_duplicate_heading_needs_input`.
3. The model calls the old `sheet_update_cells` / `sheet_append_row` directly and bypasses the Drive-connected gate. They are hidden from the agent. → Task 1 `test_low_level_write_tools_hidden_from_agent`.
4. Approve clicked twice, or approve after a server restart: second click returns the first receipt; a plan whose approval was lost stays `pending` and expires, never half-written. → Task 3 `test_apply_twice_returns_same_receipt`.
5. A formula with `{row}` applied to many rows where the target column already holds formulas: card warns "formula column changing" and the read-back reports `#REF!`/`#ERROR!` per cell. → Task 3 `test_readback_errors_reported`.

---

### Task 1: Low-level cell tools in the gdrive MCP server

**Files:**
- Modify: `apps/api/mcp_servers/gdrive.py` (`GoogleBackend`, `SampleBackend`, two new tools)
- Modify: `apps/api/app/mcp_hub.py` (`agent_tools()` hides some tools)
- Test: `apps/api/tests/test_sheet_cells.py` (new)

**Interfaces:**
- Produces (MCP tools, called by the API through `mcp_hub.call("gdrive", tool, args)`):
  - `sheet_cells_get(spreadsheet_id: str, ranges: list[str]) -> {"ranges": [{"range": str, "values": list[list[str]], "formulas": list[list[str]]}]}` — read-only; one `values:batchGet` with `FORMATTED_VALUE` and one with `FORMULA`; plus `"raw"` grid from `UNFORMATTED_VALUE` for numeric compares.
  - `sheet_cells_set(spreadsheet_id: str, data: list[{"range": str, "values": list[list[str]]}]) -> {"updated_cells": int}` — one `values:batchUpdate`, `USER_ENTERED`.
- Produces: `mcp_hub.AGENT_HIDDEN: set[str] = {"gdrive__sheet_cells_set", "gdrive__sheet_update_cells", "gdrive__sheet_append_row"}`; `agent_tools()` skips these names.

- [ ] **Step 1: Write the failing tests** (SampleBackend, sample data only)
  - `test_cells_get_returns_values_formulas_raw`: after `sheet_cells_set` writes `=B2*2` into `C2` of the sample FMS sheet, `sheet_cells_get(..., ["FMS!C2"])` gives `formulas[0][0] == "=B2*2"` and `values` / `raw` present.
  - `test_cells_set_batch_writes_all_ranges`: two ranges in one call → `updated_cells == 2`, both read back.
  - `test_low_level_write_tools_hidden_from_agent`: with a fake gdrive server whose tools include the three hidden names and `sheet_read`, `[t.spec.name for t in mcp_hub.agent_tools()]` contains `gdrive__sheet_read` and none of `AGENT_HIDDEN`.
- [ ] **Step 2: Run** `uv run pytest tests/test_sheet_cells.py -q` → Expected: FAIL (tools / `AGENT_HIDDEN` missing).
- [ ] **Step 3: Implement** `GoogleBackend.batch_get(sid, ranges, render)` / `batch_set(sid, data)` and the SampleBackend equivalents (SampleBackend stores a formula string and evaluates nothing: its `values` equal the stored text), the two tools (`READ` and `WRITE` annotations), and `AGENT_HIDDEN` in `mcp_hub.agent_tools()`. Update `orchestrator.py` prompt line "WhatsApp, sheet write…" to say sheets are changed only with `sheet_edit_preview` then `sheet_edit_apply`.
- [ ] **Step 4: Run** the file → PASS; full suite `uv run pytest -q` → all pass.

### Task 2: Turning intent into an exact cell plan (pure code)

**Files:**
- Create: `apps/api/app/sheet_plan.py`
- Test: `apps/api/tests/test_sheet_plan.py`

**Interfaces:**
- Produces:
  - `@dataclass Cell(cell: str, row: int, key: str, column: str, before_value: str, before_formula: str, after: str)` — `cell` is A1 like `"Sheet1!C5"`; `before_formula` is `""` when the cell holds no formula.
  - `@dataclass NeedsInput(reason: str, options: list[str])` — reasons: `"column"`, `"rows_ambiguous"`, `"rows_none"`, `"too_many"`, `"duplicate_heading"`, `"bad_formula"`, `"bad_change"`.
  - `build(tab: str, header: list[str], values: list[list[str]], raw: list[list], formulas: list[list[str]], header_row: int, changes: list[dict]) -> tuple[list[Cell], list[str]] | NeedsInput` — second item is warnings; `values/raw/formulas` are the data rows below `header_row`.
- Change format (from the spec): `{"rows": {"match": {col: value}} | {"where": "<col> <op> <value>"} | {"new_row": true}, "set": {col: "value or =formula"}}`; ops `= != < <= > >= contains`.

- [ ] **Step 1: Write the failing tests** (grid: header `Name, Score, Status, Total`, rows Asha 75 Active, Bala 45 Active, Chetan 49 Review, Asha K 90 Active)
  - `test_match_one_row_value`: match Name=asha (case/space-insensitive exact) set Score=82 → one Cell `row == 2`, `key == "Asha"`, `before_value == "75"`, `after == "82"`.
  - `test_match_two_rows_needs_input`: duplicate exact names → `NeedsInput("rows_ambiguous", [...two keys with row numbers...])`.
  - `test_match_none_offers_near`: match Name=ash → `NeedsInput("rows_none", ["Asha (row 2)", "Asha K (row 5)"])` (contains-match candidates, never picked).
  - `test_where_less_than`: `"Score < 50"` set Status=Review → rows 3 and 4 only.
  - `test_where_numeric_uses_raw_and_skips_text`: a row with Score `"n/a"` is skipped and warnings include `"1 row chhodi"`; a raw `82` formatted as `"82%"` compares as 82.
  - `test_formula_row_placeholder`: where `Score >= 0` set Total=`=B{row}*0.4` → Cell for row 2 has `after == "=B2*0.4"`.
  - `test_formula_must_start_with_equals`: set Total=`B{row}*2` → NeedsInput("bad_formula").
  - `test_unknown_column_lists_headings`: set Marks=1 → `NeedsInput("column", ["Name","Score","Status","Total"])`.
  - `test_duplicate_heading_needs_input`: header with two `Score` columns → NeedsInput("duplicate_heading").
  - `test_new_row_targets_first_empty_row`: new_row set Name=Dev, Score=70 → cells on row 6, `before_value == ""`.
  - `test_over_50_rows_refused`: 51 matching rows → NeedsInput("too_many").
  - `test_value_over_formula_warns`: target cell has a formula and `after` is plain → warning `"formula hat ke value aayegi"`; formula over formula → warning `"formula column badlega"`.
- [ ] **Step 2: Run** `uv run pytest tests/test_sheet_plan.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `build(...)`. Heading match: lowercase, trim, collapse spaces/underscores/hyphens. Column letters from header index (A, B, …, AA). `key` = the match column's value, else the first column's value.
- [ ] **Step 4: Run** → PASS; full suite → pass.

### Task 3: Plans, apply, reconcile, log, Undo (server logic)

**Files:**
- Create: `apps/api/app/sheet_edit.py`
- Modify: `apps/api/app/store.py` (two tables, `APP_TABLES`)
- Test: `apps/api/tests/test_sheet_edit.py` (needs DB; skips without it like other DB tests)

**Interfaces:**
- Consumes: `sheet_plan.build`, `Cell`, `NeedsInput` (Task 2); gdrive `drive_search`, `sheet_info`, `sheet_cells_get`, `sheet_cells_set` (Task 1).
- Produces:
  - Tables: `sheet_plans(plan_id TEXT PK, run_id TEXT, user_email TEXT, spreadsheet_id TEXT, spreadsheet_name TEXT, tab TEXT, cells JSONB, warnings JSONB, plan_hash TEXT, status TEXT, created_at DOUBLE PRECISION, expires_at DOUBLE PRECISION, receipt JSONB)`; `sheet_changes(id TEXT PK, plan_id TEXT, run_id TEXT, user_email TEXT, spreadsheet_id TEXT, tab TEXT, cell TEXT, before_value TEXT, before_formula TEXT, after TEXT, at DOUBLE PRECISION, undone_at DOUBLE PRECISION, undo_of TEXT)`.
  - `class SheetIO(Protocol)`: `async find(name_or_id) -> list[dict]`, `async tabs(sid) -> list[dict]`, `async get(sid, ranges) -> dict`, `async set(sid, data) -> dict`; `McpSheetIO` calls `mcp_hub.call("gdrive", ...)`; tests pass a `FakeSheetIO` (in-memory grid, can be told to raise on `set` after writing or before writing).
  - `RUN: ContextVar[dict]` (`{"run_id": str, "previews": int}`), set by the orchestrator per run.
  - `async preview(args: dict, io: SheetIO) -> dict` → `{"status": "ready", "plan_id", "spreadsheet", "tab", "rows": [Cell as dict], "count", "warnings", "steps": [str]}` or `{"status": "needs_input", "reason", "options", "steps"}`.
  - `async apply(args: dict, io: SheetIO, user_email: str) -> dict` → `{"status": "applied"|"stale"|"expired"|"rejected"|"unknown"|"not_allowed", "written", "errors": [{"cell","value"}], "change_ids", "steps": [str]}`.
  - `card(plan_id: str) -> dict` → `{"spreadsheet","tab","rows","count","warnings"}` from the saved plan.
  - `async undo(plan_id: str, io: SheetIO, user_email: str) -> dict` (same statuses).
  - `can_write(email: str) -> str | None` → `None` when allowed, else the exact Hinglish message from Global Constraints.

- [ ] **Step 1: Write the failing tests**
  - `test_preview_saves_plan_and_steps`: preview → status ready, a `sheet_plans` row `pending`, `steps` include `"Sheet padh raha hun: Sample Scoring › Sheet1"` and `"Rows mili: Asha (row 2)"`.
  - `test_preview_two_sheets_same_name_needs_input`: `find` returns two sheets → needs_input with both names; no plan saved.
  - `test_fourth_preview_in_run_refused`: 4th call in one `RUN` → needs_input reason `"too_many_previews"`.
  - `test_apply_writes_logs_and_reads_back`: apply → status applied, sheet cell = after, one `sheet_changes` row with before/after and the user's email, plan status `applied`.
  - `test_apply_password_user_not_allowed` / `test_apply_without_drive_not_allowed`: status not_allowed with the exact messages; grid unchanged.
  - `test_apply_stale_when_sheet_changed`: change the fake cell after preview → status stale, nothing written, step `"Sheet badal gayi thi, naya card banao"`.
  - `test_apply_expired`: `expires_at` in the past → status expired, nothing written.
  - `test_apply_twice_returns_same_receipt`: second apply on an applied plan → identical receipt, `set` called once; the pending→applying switch is one `UPDATE … WHERE status='pending' RETURNING`.
  - `test_timeout_after_write_reconciles_applied`, `test_timeout_before_write_marks_stale`, `test_partial_write_marks_unknown`: FakeSheetIO raises on `set` after writing all / none / some cells → applied (logged) / stale / unknown with the changed cells listed; `set` never called a second time.
  - `test_log_failure_after_write_retries_log_only`: make the first `sheet_changes` insert fail → log saved on retry, `set` called once.
  - `test_readback_errors_reported`: fake read-back returns `#REF!` → `errors == [{"cell": "Sheet1!D2", "value": "#REF!"}]`.
  - `test_undo_restores_formula_and_marks_undone`; `test_undo_refused_if_changed_since`; `test_undo_new_row_clears_cells`.
- [ ] **Step 2: Run** `uv run pytest tests/test_sheet_edit.py -q` → FAIL.
- [ ] **Step 3: Implement.** `plan_hash` = sha256 of the cells JSON; apply re-reads the plan's cells and compares to `before_value`/`before_formula`. Unknown outcome lists cells whose read value equals `after`. Undo writes `before_formula or before_value` back and records its own `sheet_changes` rows with `undo_of`.
- [ ] **Step 4: Run** → PASS; full suite with DB and without DB → pass / skips.

### Task 4: Agent wiring — tools, locked card, run context

**Files:**
- Modify: `apps/api/app/tools.py` (`Tool` gains `card: Callable[[dict], dict] | None = None`, `fixed_input: bool = False`; register two tools)
- Modify: `apps/api/app/orchestrator.py` (set `sheet_edit.RUN`; add `"card"` to `approval_required`; ignore edited input when `fixed_input`; `_approval_summary` for apply)
- Test: `apps/api/tests/test_sheet_edit_agent.py`

**Interfaces:**
- Consumes: `sheet_edit.preview/apply/card/RUN`, `McpSheetIO` (Task 3).
- Produces: agent tools `sheet_edit_preview` (no approval) and `sheet_edit_apply` (`needs_approval=True`, `fixed_input=True`, `card=lambda a: sheet_edit.card(a["plan_id"])`), both with the gdrive plugin id so they appear only when the Drive plugin is enabled. Event `approval_required` gains `card: dict | None`.

- [ ] **Step 1: Write the failing tests** (Fake provider pattern from `tests/test_fallback.py`; FakeSheetIO monkeypatched in)
  - `test_approval_event_carries_card_from_saved_plan`: model calls preview then apply → `approval_required["card"]["rows"][0]["after"] == "82"`.
  - `test_edited_input_ignored_for_apply`: approve with `input={"plan_id": "other"}` → the original plan is applied.
  - `test_reject_writes_nothing`: reject → plan `rejected`, grid unchanged.
  - `test_scheduled_run_never_writes`: run through the report path (`main.py` auto-reject) → no `sheet_changes` rows.
  - `test_old_write_tools_not_offered`: tool names sent to the provider exclude `AGENT_HIDDEN`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** On reject, set the plan to `rejected`. **Step 4: Run** → PASS; full suite → pass.

### Task 5: API for the "Sheet changes" page

**Files:**
- Modify: `apps/api/app/main.py`
- Test: `apps/api/tests/test_api.py` (append)

**Interfaces:**
- Produces: `GET /api/sheet-changes` → `[{id, plan_id, user_email, spreadsheet_id, tab, cell, before_value, before_formula, after, at, undone_at}]`, newest first, max 200; a person sees their own; `ADMIN_EMAILS` see all. `POST /api/sheet-changes/{plan_id}/undo` → `sheet_edit.undo(...)` result; 403 with the Global Constraints message when `can_write` refuses; 404 for a plan that is not theirs (admins may undo any).

- [ ] **Step 1: Write the failing tests**: `test_sheet_changes_lists_own_only`, `test_admin_sees_all_changes`, `test_undo_endpoint_requires_connected_drive` (password login → 403), `test_undo_endpoint_restores` (fake_google user with Drive → 200, status applied).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS; full suite → pass.

### Task 6: Web — card, live steps, Sheet changes page

**Files:**
- Modify: `apps/web/src/lib/api.ts` (types: `approval_required.card`, `SheetChange`, `getSheetChanges()`, `undoSheetPlan(planId)`)
- Modify: `apps/web/src/lib/turns.ts` (a tool step keeps `lines: string[]` from `result.steps`)
- Modify: `apps/web/src/components/Chat.tsx` (steps stay visible while an approval card shows: `showSteps = open ?? (turn.status === "running")`; StepList prints `lines`; approval card renders `card` as a table `row | naam | column | pehle | baad` with count and warnings, buttons "Haan, badlo" / "Rehne do"; after an applied result shows an Undo button)
- Create: `apps/web/src/app/sheet-changes/page.tsx` (list + Undo per plan; link in the sidebar next to Connectors)

- [ ] **Step 1:** `npx tsc --noEmit` and `npm run lint` → 0 errors (the 2 old warnings may remain).
- [ ] **Step 2: Browser check (demo mode, sample sheet):** ask "Sample Scoring mein Asha ka score 82 kar do" → step lines appear one by one; card shows 1 row 75→82; steps stay visible above the card; "Haan, badlo" → "Likh diya: 1 cells" and Undo; `/sheet-changes` lists it; Undo restores 75. Reload the chat → same steps and table. Screenshot.

### Task 7: Docs

**Files:**
- Modify: `docs/DEPLOY.md` (section "8. Sheet mein badlaav")

- [ ] **Step 1:** Write in Hinglish: who can approve (Google login + Drive joda), password login only previews, robot account writes so per-sheet View/Edit sharing is not checked → keep only editable sheets in the shared folder, 50-row limit, Undo page, scheduled runs never write.
- [ ] **Step 2:** Full checks: `uv run pytest -q` (with and without DB), `npx tsc --noEmit`, `npm run lint` → clean.
