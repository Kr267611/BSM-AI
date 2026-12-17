# Department Scorecard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An admin-only Departments page that scores each department weekly from its FMS sheets (MIS formula), with drill-down to the jobs behind every number and chat access to the same numbers.

**Architecture:** Two pure modules (`fms_layout.py` reads stage blocks out of a sheet grid, `dept_score.py` turns stage-jobs into weekly scores) are wrapped by `departments.py`, which stores departments/systems in the app schema, reads sheets (shared folder or the admin's own Drive), and rebuilds two warehouse tables after every Drive sync. Admin-only FastAPI routes feed a Next.js page; chat reads the warehouse tables through the existing SQL tool, which refuses `dept_` tables to non-admins.

**Tech Stack:** FastAPI + psycopg (Postgres), pytest; Next.js + TypeScript + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-17-department-scorecard-design.md`

## Global Constraints

- Read only: nothing in this feature writes to a Google Sheet.
- Admin-only: page, API (`_admin(request)` → 403) and chat SQL on `dept_` tables (`auth.is_admin`).
- Scores: `not_done_pct = -(Planned - Done) / Planned * 100`, `not_on_time_pct = -(Done - Done on time) / Done * 100`, rounded to 2 decimals, `None` ("—") when the denominator is 0. Store FMS example: Planned 150, Done 97 → -35.33; Done 97, on time 0 → -100.0.
- Department/system scores pool stage-jobs, never average of averages.
- Colour by the worse KPI: ≥ -10 `green` "Theek", ≥ -25 `yellow` "Dhyan do", else `red` "Kharab"; thresholds and week start (default Monday) are admin settings.
- Trend: better by > 2 points `up`, worse by > 2 `down`, else `flat`.
- Keep 8 weeks of scores. Never a silent zero: unreadable/changed layouts carry an error, not numbers.
- UI copy in simple Hinglish. Tests use sample data only: no real staff names, no real sheet ids, sample emails like `ramesh@bhaskarsilkmills.in`.
- Tests: API from `apps/api`: `PYTHONIOENCODING=utf-8 DATABASE_URL=postgresql://postgres@localhost:5433/bsm UV_PROJECT_ENVIRONMENT=C:/Users/COM15/AppData/Local/Temp/claude/s/335212666137/scratchpad/apivenv uv run pytest -q`; web from `apps/web`: `npx tsc --noEmit -p .`, `npx eslint src`, `npm run build`.
- Branch `department-scorecard` from `main` (6d17d46). The thinking fix is uncommitted on `fix-thinking-tool-list`: settle it (commit there, or stash) with the user before switching. No commit or push without the user's yes; until then, record tasks in the ledger without commits.

## Review Focus

1. Dates written as text in Indian order (`05/12/2026` = 5 Dec), with times (`05/12/2026 14:30`), or Google serial numbers: all must parse to the same date, and a blank or "-" Actual must stay "not done".
2. A row closed early (status CLOSED at S2) has later stages with blank Plan: they must not count as Planned.
3. Header block shifted by an inserted column after confirmation: must flag "Layout badal gaya", not score the wrong columns.
4. A doer written with different spacing/case across rows ("Store Team", "store team ") must be one doer.
5. One sheet failing (no access, timeout) during refresh must not stop the others or wipe their last numbers.

---

### Task 1: Weekly scoring core

**Files:**
- Create: `apps/api/app/dept_score.py`
- Test: `apps/api/tests/test_dept_score.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class StageJob: system: str; row_no: int; row_key: str; stage: str; doer: str; plan: date; actual: date | None`
  - `week_start(d: date, first_weekday: int = 0) -> date` (0 = Monday)
  - `score(jobs: Iterable[StageJob], week: date) -> dict` → `{"planned", "done", "done_on_time", "not_done_pct", "not_on_time_pct"}` for jobs whose `plan` falls in `[week, week+7)`.
  - `scores_by(jobs, week, key: Callable[[StageJob], str]) -> dict[str, dict]`
  - `grade(s: dict, yellow: float = -10, red: float = -25) -> tuple[str, str]` → `("green","Theek")` etc.; `("none","—")` when both KPIs are None.
  - `trend(this: dict, prev: dict, step: float = 2) -> str` → `up|down|flat`, comparing the worse KPI.
  - `late_now(jobs, today: date) -> list[StageJob]` (plan < today and actual is None).
  - `normal_doer(name: str) -> str` (strip, collapse spaces, casefold for grouping; display keeps first-seen spelling).

- [ ] **Step 1: Write failing tests**: `test_store_example` (150 planned / 97 done → -35.33; 97 done / 0 on time → -100.0), `test_zero_planned_gives_none`, `test_late_actual_counts_done_not_on_time`, `test_week_window_excludes_next_monday`, `test_pooled_department_score` (system A 100 planned 90 done, system B 10 planned 0 done → pooled -18.18, not the average -55.0), `test_grade_uses_worse_kpi`, `test_trend_threshold`, `test_late_now`, `test_doer_spelling_merges`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_dept_score.py` → FAIL (module missing).
- [ ] **Step 3: Implement** `dept_score.py` (pure, no DB/IO).
- [ ] **Step 4: Run** same command → PASS.

### Task 2: Reading FMS stage blocks

**Files:**
- Create: `apps/api/app/fms_layout.py`
- Test: `apps/api/tests/test_fms_layout.py` (sample grids for Layout A and Layout B built in the test file)

**Interfaces:**
- Consumes: `StageJob` (Task 1).
- Produces:
  - `parse_date(v) -> date | None`: Google serial numbers (int/float, epoch 1899-12-30), day-first text `d/m/yyyy`, `d-m-yyyy`, `d.m.yy`, with optional time, `5 Dec 2026`; anything else → None.
  - `detect(values: list[list[str]], scan_rows: int = 12) -> dict` → layout `{"header_row": int (1-based), "data_row": int, "key_cols": [int], "stages": [{"name", "doer", "doer_col": int|None, "plan_col": int, "actual_col": int, "status_col": int|None}], "signature": {"<row>:<col>": "<header text>"}}`; raises `ValueError("Stage blocks nahi mile")` when no Plan/Planned header is followed in its block by Actual.
    - Layout A: label row above blocks like `S3 - CRR - CRM team` → stage `S3 - CRR`, doer `CRM team`.
    - Layout B: rows `STEP n` / `What` / `Who` / `How` / `When` above a block → stage `STEP n - <What>`, doer `<Who>`.
  - `check(values, layout) -> bool`: every `signature` cell still holds the same text (trimmed, case-insensitive).
  - `extract(values, layout, system: str) -> tuple[list[StageJob], int]`: one `StageJob` per (data row × stage) whose Plan parses; doer from `doer_col` when set else the stage's `doer`; `row_key` from `key_cols` joined with `|`; second value = count of non-empty Plan/Actual cells that did not parse.

- [ ] **Step 1: Write failing tests**: `test_detect_layout_a`, `test_detect_layout_b`, `test_no_blocks_raises`, `test_plan_without_actual_raises`, `test_extract_skips_blank_plan` (closed-early row), `test_extract_doer_column`, `test_parse_date_forms` (serial 46361, `05/12/2026`, `05/12/2026 14:30`, `5 Dec 2026` all → 2026-12-05; `"-"`, `""` → None), `test_unparsed_count`, `test_check_detects_inserted_column`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_fms_layout.py` → FAIL.
- [ ] **Step 3: Implement** `fms_layout.py` (pure). May reuse `gsheets._as_date` / `drive_sync.SERIAL_EPOCH` if they fit; day-first order is required.
- [ ] **Step 4: Run** → PASS.

### Task 3: Storage, sheet reading and refresh

**Files:**
- Create: `apps/api/app/departments.py`
- Modify: `apps/api/app/store.py` (SCHEMA + `APP_TABLES`), `apps/api/app/drive_sync.py` (`loop`), `apps/api/app/main.py` (startup only if needed)
- Test: `apps/api/tests/test_departments.py` (`@pytest.mark.db`)

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - App tables: `departments(id TEXT PK, name TEXT, position INTEGER)`, `dept_systems(id TEXT PK, department_id TEXT, name TEXT, kind TEXT, source TEXT, spreadsheet_id TEXT, tab TEXT, link TEXT, layout TEXT, added_by TEXT, added_at DOUBLE PRECISION, last_read_at DOUBLE PRECISION, last_error TEXT, unparsed INTEGER)`; `kind` ∈ `fms|link`, `source` ∈ `shared|mine`.
  - Warehouse tables (created by `departments.ensure_tables()`): `dept_stage_jobs(system_id, department, system, row_no, row_key, stage, doer, plan_date DATE, actual_date DATE)`, `dept_weekly_scores(week_start DATE, department, system, doer, planned, done, done_on_time, not_done_pct, not_on_time_pct)` (`system`/`doer` = `''` for the department/system roll-up rows).
  - Settings key `dept_settings` = `{"week_start": 0, "yellow": -10, "red": -25}`.
  - `READER: Callable[[dict], Awaitable[list[list[str]]]]`: module-level, default reads `source=shared` via `mcp_hub.call("gdrive", "sheet_read", {..., "header_row": 1, "max_rows": 50000, "raw": True})` (prepend the header row to rows), `source=mine` via `mydrive._sheet_values` with `google_login.CURRENT_USER` set to `added_by`. Tests replace it.
  - `async preview(spreadsheet_id, tab, source, email) -> dict` → `{"layout", "stages", "sample": [first 5 extracted jobs], "unparsed"}`.
  - `async refresh_system(system_id) -> dict` and `async refresh_all() -> dict`: per system read → `check` → `extract` → replace its rows in `dept_stage_jobs` → recompute the last 8 weeks of `dept_weekly_scores` for its department; on any error store `last_error`, keep old rows. Layout mismatch → `last_error = "Layout badal gaya, dobara confirm karo"`.
  - `overview(today: date) -> dict` → `{"week", "departments": [per card: id, name, scores, grade, trend, last 4 weeks, late_now, systems]}, "summary": {"worst": 3 departments by worse KPI, "stuck": 5 late-now jobs with the most delay days, "biggest_drop": the department whose worse KPI fell most}}` (+ test `test_overview_summary`), and `department_detail(dept_id, week) -> dict` and `jobs(dept_id, system_id=None, doer=None, week=None, late=False) -> list[dict]` (includes a sheet link `https://docs.google.com/spreadsheets/d/<id>` + row number).
  - `drive_sync.loop` calls `departments.refresh_all()` after `sync_all()` (its own try/except, logged).

- [ ] **Step 1: Write failing tests** (fake `READER` returning sample grids): `test_refresh_writes_jobs_and_scores`, `test_one_bad_sheet_keeps_others` (READER raises for one system; the other updates; failed system keeps its old rows and gets `last_error`), `test_layout_change_flagged`, `test_department_rollup_pooled`, `test_jobs_drilldown_matches_counts` (count of `jobs(...)` for a doer/week equals that doer's `planned`), `test_link_kind_not_scored`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_departments.py` → FAIL.
- [ ] **Step 3: Implement** schema, `departments.py`, loop hook.
- [ ] **Step 4: Run** → PASS, then the full API suite → all pass.

### Task 4: Admin API

**Files:**
- Modify: `apps/api/app/main.py`
- Test: `apps/api/tests/test_departments_api.py` (`@pytest.mark.db`)

**Interfaces:**
- Consumes: Task 3.
- Produces (every route calls `_admin(request)` first):
  - `GET /api/departments?week=YYYY-MM-DD` → `departments.overview`
  - `POST /api/departments {name}`, `PATCH /api/departments/{id} {name?, position?}`, `DELETE /api/departments/{id}` (also removes its systems and their warehouse rows)
  - `GET /api/departments/{id}?week=` → `department_detail`
  - `POST /api/departments/systems/preview {spreadsheet_id, tab?, source}` → `departments.preview` (400 with the Hinglish error from `ValueError`)
  - `POST /api/departments/{id}/systems {name, kind, source, spreadsheet_id?, tab?, link?, layout?}` → saves then `refresh_system`
  - `DELETE /api/departments/systems/{sid}`
  - `GET /api/departments/{id}/jobs?system=&doer=&week=&late=`
  - `POST /api/departments/refresh` → `refresh_all`
  - `GET|PUT /api/departments/settings {week_start, yellow, red}`
  - `GET /api/me` already returns `admin`; no change.

- [ ] **Step 1: Write failing tests**: `test_non_admin_gets_403` (every route; make a non-admin the way existing admin-only tests for `/api/runs` do), `test_create_and_list_departments`, `test_preview_bad_sheet_400`, `test_add_system_and_read_scores` (monkeypatch `departments.READER`), `test_settings_roundtrip`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_departments_api.py` → FAIL.
- [ ] **Step 3: Implement** the routes.
- [ ] **Step 4: Run** → PASS, then the full suite.

### Task 5: Chat access

**Files:**
- Modify: `apps/api/app/tools.py` (`sql_query`, `sql_describe`, `sql_list_tables`), `apps/api/app/orchestrator.py` (schema notes), `apps/api/skills/fms.md`
- Test: `apps/api/tests/test_dept_chat.py`

**Interfaces:**
- Consumes: warehouse tables from Task 3; current user from `google_login.CURRENT_USER`.
- Produces: `tools.dept_allowed() -> bool` (`auth.is_admin(current user)`). For a non-admin: `sql_query`/`sql_describe` touching a `dept_` table (case-insensitive word match `dept_\w+`) raise `ToolInputError("Department score sirf admin dekh sakte hain.")`; `sql_list_tables` leaves `dept_` tables out. Orchestrator schema notes add the two tables with one line each; `fms.md` gets a "Department score" section: use `dept_weekly_scores` (roll-up rows have `system=''` / `doer=''`) and list jobs from `dept_stage_jobs`.

- [ ] **Step 1: Write failing tests**: `test_non_admin_sql_on_dept_refused`, `test_admin_sql_on_dept_runs` (db), `test_list_tables_hides_dept_for_non_admin` (db), `test_prompt_mentions_dept_tables`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_dept_chat.py` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS, then the full suite.

### Task 6: Departments page

**Files:**
- Create: `apps/web/src/app/departments/page.tsx`
- Modify: `apps/web/src/components/Sidebar.tsx` (add `{ href: "/departments", label: "Departments", icon: <lucide icon> }` to `ADMIN_SETTINGS`), `apps/web/src/lib/api.ts` only if a type helper is needed

**Interfaces:**
- Consumes: Task 4 routes; `SheetPicker` (`onAdd(s: AttachedSheet)`, gives `{id, name, source}`), `Page`, `Section`, `ErrorNote`, `btnPrimary`, `btnGhost`, `inputCls`.
- Produces the page from the spec: "Is hafte ka haal" box, week picker, **Abhi update karo**, department cards (both KPIs, colour + word, trend arrow + 4-week sparkline, late-now count, "koi FMS nahi joda"), department view (doer table worst first, system list with errors and last read, **+ System jodo** → picker or pasted link → preview table → save; "Sirf link" option), job list on clicking a number, admin settings (departments, week start, thresholds). Non-admins never see the menu item; a 403 shows `ErrorNote`.

- [ ] **Step 1:** Build the page against the routes.
- [ ] **Step 2: Run** `npx tsc --noEmit -p .` and `npx eslint src` → no errors; `npm run build` → success.
- [ ] **Step 3:** Run API + web locally with sample data (fake READER grids via a dev-only seed is not allowed in prod code; use the Task 3 test grids through a local script), open `/departments` in the browser pane, add a department and a system, check the numbers against the test expectations, screenshot.

### Final check

- Full API suite and web checks green; every acceptance check in the spec mapped to a test above (1→T2, 2→T2, 3→T1, 4→T1/T3, 5→T1, 6→T2/T3, 7→T3, 8→T4/T5, 9→T3).
