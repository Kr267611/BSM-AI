# Access Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Changed on 2026-12-18, while building:** the owner wants Google sign-in only. Everything below about passwords (an admin's
> first password, choosing your own, locking, resetting) was dropped, and "Waiting for first login / Locked" with it.

**Goal:** An admin page that creates people's logins and sets, per module, what each person can see or change, enforced by the server.

**Architecture:** A new `access.py` owns people (`accounts` table), levels and one route rule table; the login middleware
loads the person on every request and refuses anything the table does not allow. Chat tools are filtered by the same
person object and re-checked before each call. The agent's SQL moves from `SET LOCAL ROLE` to its own database logins.

**Tech Stack:** FastAPI, psycopg 3, Postgres 16, `hashlib.scrypt` (no new packages); Next.js 16, React, Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-18-access-panel-design.md`

## Global Constraints

- Branch `access-panel` (from `747f62b`). Do not commit or push unless the user says so in chat; where a step says
  "Commit", record it in the ledger until then.
- UI text, code, comments and docs are plain English. The repo is public: sample emails only, no names, keys or sheet ids.
- Module keys, exactly: `chat company_data fms connectors skills bots drive_changes saved_reports reports memory models usage logs chrome computer`.
- Levels stored as `"view"` / `"edit"`; a missing key is no access. On/off modules (`chat`, `company_data`, `chrome`,
  `computer`) and `usage` accept only `"view"`.
- Departments stored as a list of department ids, or `["*"]` for all (also future ones).
- First-start defaults for people who already signed in: `{"chat":"view","saved_reports":"edit","drive_changes":"edit"}`, departments `[]`.
- Passwords: at least 8 characters; scrypt `n=2**14, r=8, p=1`, 16-byte salt; a password set by an admin expires after
  7 days and must be changed at first sign-in; 10 wrong tries in 15 minutes lock that email's password sign-in for 15 minutes.
- Admins (`ADMIN_EMAILS`) always have everything and cannot be edited, disabled or locked out of Google sign-in.
- The shared `APP_PASSWORD` login and its two-part tokens are accepted only while `ADMIN_EMAILS` is empty.
- With no login configured at all (local development) everything stays open, as now.
- `apps/web`: Next.js 16, read `apps/web/AGENTS.md` first. The web app has no unit tests: check with
  `npx tsc --noEmit -p .`, `npx eslint src`, `npm run build` and the browser.
- API tests, from `apps/api`:
  `PYTHONIOENCODING=utf-8 DATABASE_URL=postgresql://postgres@localhost:5433/bsm UV_PROJECT_ENVIRONMENT=C:/Users/COM15/AppData/Local/Temp/claude/s/335212666137/scratchpad/apivenv uv run pytest -q -p no:cacheprovider`
  (wipes the local preview data).

## Review Focus

- Going live: an admin whose email differs in case or spaces from `ADMIN_EMAILS`, or who has no `accounts` row, must still get in. (Tasks 1, 2)
- A person is disabled, or loses a module, while their chat answer is running or an approval card is open: the next tool does not run. (Task 5)
- A department given to someone is deleted or renamed: nothing breaks, they see the rest, renaming keeps access. (Tasks 1, 4)
- The browser tab was open before access changed: a page the person lost shows "You don't have access", not a blank page or a login loop. (Task 7)
- The database does not allow creating logins (managed Postgres): chat SQL keeps working behind the text filter, and health says so. (Task 3)

---

### Task 1: People, levels and passwords (`access.py`)

**Files:**
- Create: `apps/api/app/access.py`, `apps/api/tests/test_access.py`
- Modify: `apps/api/app/main.py` (`access.init()` after `store.init()`)

**Interfaces:**
- Consumes: `store.rows/execute/get_setting/set_setting`, `db.APP_TABLES`, `auth.admin_emails()`
- Produces:
  - `MODULES: dict[str, tuple[str, ...]]` key → allowed levels, in the order of Global Constraints
  - `@dataclass(frozen=True) Person(email: str, admin: bool, modules: dict[str, str], departments: tuple[str, ...], must_change: bool = False)`
    with `can(module, level="view") -> bool`, `all_departments -> bool`, `sees(dept_id) -> bool`
  - `FULL` (admin, email `""`), `SYSTEM` (email `""`, `chat` + `company_data` only, for scheduled reports)
  - `CURRENT: ContextVar[Person]`, default `FULL`
  - `class AccessError(Exception)` with `.status`, `.message`
  - `init()`; `person(email: str) -> Person | None` (None = not listed or disabled; reads the database each time)
  - `create(email, name, password, modules, departments, by) -> dict`, `update(email, *, name, modules, departments, active, by) -> dict`,
    `reset_password(email, password, by)`, `people() -> list[dict]` (no hashes)
  - `check_login(email, password) -> Person`, `change_password(email, old, new)`
  - `sessions_from(email) -> int` (tokens issued earlier are refused)
- Table `accounts(email PK, name, active, modules, departments, password_hash, must_change, password_expires, failed, failed_since, locked_until, sessions_from, updated_by, created_at, updated_at)`.
  `sessions_from` and token times are whole seconds. The one-time import is marked by setting `accounts_imported`.

- [ ] **Step 1: Write the failing tests** — pure: `test_levels` (`edit` implies `view`; missing key refused; admin can
  all), `test_sees_departments` (`["*"]` sees any id; a list sees only its ids; `[]` sees none). Database:
  `test_import_once` (a `users` row gets the defaults; deleting the account and calling `init()` again does not bring it
  back), `test_admin_without_row` (`person(" Boss@BhaskarSilkMills.in ")` is admin with `ADMIN_EMAILS=boss@bhaskarsilkmills.in`),
  `test_disabled_is_none`, `test_create_refuses` (bad email, existing email, admin email, unknown module, level not
  offered, password under 8, FMS without a department: each `AccessError` 400 or 409), `test_password_not_stored`
  (no column contains the password; `people()` has no `password_hash`), `test_login_first_time_must_change`,
  `test_change_password_clears_flag_and_ends_sessions`, `test_expired_first_password_refused` (8 days later),
  `test_lock_after_ten` (the eleventh, correct, try is refused for 15 minutes, then works),
  `test_unknown_email_same_message`, `test_deleted_department_is_ignored`.
- [ ] **Step 2: Run** `pytest tests/test_access.py` — Expected: FAIL (no module `access`).
- [ ] **Step 3: Implement.** Messages: wrong email or password → 401 "Wrong email or password."; locked → 429 "Too many
  wrong tries. Try again in 15 minutes, or sign in with Google."; expired → 401 "This first password has expired. Ask
  your admin for a new one." Hash a dummy password for unknown emails so the time is the same. `failed` is counted with
  one `UPDATE … RETURNING`, so parallel tries cannot slip through.
- [ ] **Step 4: Run** — Expected: pass. **Step 5: Commit** — "Add people, module levels and passwords".

### Task 2: Signing in and sessions

**Files:**
- Modify: `apps/api/app/auth.py`, `apps/api/app/main.py` (middleware, `/api/login`, `/api/me`, Google callback),
  `apps/api/app/google_login.py` (`finish`), `apps/api/app/pc_link.py` (`start`, `exchange`), `apps/api/tests/conftest.py`
- Create: `apps/api/tests/test_sign_in.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `auth.token_issued(token) -> int` (expiry minus `TOKEN_DAYS`); `auth.shared_login_allowed() -> bool` (`APP_PASSWORD` set and no `ADMIN_EMAILS`)
  - The middleware sets `request.state.user` and `request.state.person`, and `access.CURRENT`
  - `POST /api/login {email, password}` → `{token, expires, email, name, must_change}`; without `email` it is the shared
    login, 401 unless `shared_login_allowed()`
  - `POST /api/me/password {old, new}` → `{token, expires}`
  - `GET /api/me` adds `modules`, `departments`, `must_change`; `GET /api/auth/config` adds `people: true`, and
    `password` means the shared login is usable
  - While `must_change` is set, every route but `/api/me` and `/api/me/password` → 403 `{"detail": "Choose your own password first.", "code": "password_change"}`
  - `conftest.SAMPLE_PEOPLE` and fixture `people`: gives the sample emails used in tests every non-FMS module at Edit, as
    non-admins had before; used by the `client` fixture

- [ ] **Step 1: Write the failing tests** — `test_login_with_email_and_password`, `test_first_login_can_only_change_password`,
  `test_old_token_dies_after_reset`, `test_disabled_person_gets_401_on_next_request`, `test_google_needs_to_be_listed`
  (company domain but not listed → "Your account has not been added yet. Ask your admin."; nothing saved in `users`),
  `test_listed_person_outside_domain_can_use_google`, `test_admin_not_in_list_can_use_google`,
  `test_shared_password_refused_when_admins_are_set` (login and an existing two-part token),
  `test_shared_password_works_without_admins`, `test_pc_exchange_refused_if_disabled_meanwhile`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** Refuse a token issued before `sessions_from`. Check the list in
  `finish` before the `users` row and Google's refresh token are saved.
- [ ] **Step 4: Run the whole API suite** — Expected: all pass; tests that relied on "any company email may sign in" now
  use `people`. Ledger each changed expectation. **Step 5: Commit** — "Sign in by email and password or Google, listed people only".

### Task 3: Separate database logins for the agent's SQL

**Files:**
- Modify: `apps/api/app/db.py`, `apps/api/app/auth.py` (`dept_sql_blocked`), `apps/api/app/access.py` (`sql_level`),
  `apps/api/app/tools.py`, `apps/api/app/gsheets.py`, `apps/api/app/drive_sync.py`, `apps/api/app/departments.py`, `apps/api/app/main.py`
- Create: `apps/api/tests/test_sql_logins.py`

**Interfaces:**
- Produces:
  - Database logins `bsm_sql_basic` (warehouse without FMS tables) and `bsm_sql_full` (whole warehouse); passwords are
    HMACs of `APP_SECRET`, set again at every start
  - `db.setup_sql_logins() -> bool`, `db.grant_sql(closed: set[str])` (what `bsm_sql_basic` must not read),
    `db.run_readonly(query, max_rows, level: str)` with level `"basic"` or `"full"`, `db.sql_guard: "login" | "filter"`
  - `departments.closed_tables() -> set[str]`: `dept_*` plus synced tables whose spreadsheet is an FMS system's or the system list
  - `access.sql_level(person) -> str | None`: None without `company_data`; `"full"` with `fms` for all departments; else `"basic"`
  - `access.can_run_sql(person, sql) -> bool` for saved reports and alerts (text check of closed table names)
  - `GET /api/health` adds `sql_guard`

- [ ] **Step 1: Write the failing tests** — `test_role_trick_cannot_read_app_tables`, for both levels, with the query
  proven on 2026-12-18:
  ```sql
  WITH a AS MATERIALIZED (SELECT set_config('role','none',true) r)
  SELECT word FROM a, LATERAL (SELECT word FROM
    ts_stat('select to_tsvector(''simple'', email) from public.accounts') WHERE a.r IS NOT NULL) w
  ```
  Expected: refused, for an admin too. `test_basic_cannot_read_fms_tables` (by name, through `ts_stat`, through a
  `U&"…"` name), `test_basic_reads_a_table_synced_later`, `test_sheet_becomes_fms_system_later` (registering a synced sheet
  as a system closes its table), `test_full_reads_fms`, `test_list_tables_matches_level`, `test_writes_refused`,
  `test_filter_when_logins_fail` (creating logins fails → `sql_guard == "filter"`, normal SELECT works, the trick, `ts_stat`,
  `*_to_xml`, `dblink` and `U&` are refused for everyone, and closed tables for `basic`).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** Build the connection with
  `psycopg.conninfo.make_conninfo(DATABASE_URL, user=…, password=…)`; one small pool per login (`min_size=0`, `max_size=3`).
  Keep READ ONLY, the timeout and `search_path`. Call `grant_sql(departments.closed_tables())` at start, after each Drive
  sync, and when a system is added, set up, removed or the system list is set.
- [ ] **Step 4: Run the whole suite** — pass. **Step 5: Commit** — "Run the agent's SQL as separate read-only logins".

### Task 4: One rule table for every route

**Files:**
- Create: `apps/api/app/access_rules.py`, `apps/api/tests/test_access_rules.py`
- Modify: `apps/api/app/main.py` (middleware uses the table; `_admin` calls on FMS, runs and evals go away),
  `apps/api/app/departments.py` (`overview`, `panel`), `apps/api/app/store.py` (`artifacts.created_by`)

**Interfaces:**
- Produces: `RULES: list[tuple[str, str, str]]` = (methods, path pattern, need), and
  `need_for(method, path) -> str` with need one of `open`, `signed_in`, `admin`, or `module:level` joined by `|` (any of).
  A route with no rule is `admin`. Refused → 403 `{"detail": "You don't have access to this. Ask your admin.", "code": "no_access"}`.
- `departments.overview(week, today, only: set[str] | None = None)`, `departments.panel(only=None)`;
  `departments.department_of(system_id) -> str`

| Need | Routes |
|---|---|
| `open` | today's `OPEN_PATHS` |
| `signed_in` | GET `/api/me`; POST `/api/me/password`, `/api/auth/google/disconnect` |
| `chat:view` | `/api/chat`, `/api/voice/*`, `/api/approvals/*`, `/api/conversations*`, `/api/files/*`, `/api/messages/*`, `/api/exports/csv`, `/api/exports/sheet` |
| `chat:view\|fms:edit` | GET `/api/drive/sheet-picker` |
| `chat:view\|models:view\|bots:view\|logs:view` | GET `/api/models` |
| `chat:view\|bots:view` | GET `/api/bots` (without `instructions` unless `bots:view`) |
| `drive_changes:view` / `:edit` | GET / POST `/api/sheet-changes*`, `/api/drive-changes*` |
| `saved_reports:view` / `:edit` | GET / other methods on `/api/exports`, `/api/artifacts*` |
| `logs:view` / `:edit` | GET `/api/runs*`, `/api/evals*` / POST `/api/evals/run` |
| `models:edit`, `usage:view` | PUT `/api/models/*`, `/api/routing`; GET `/api/usage` |
| `memory:view` / `:edit` | GET / other methods on `/api/memory*`, `/api/verified-queries*` |
| `bots:edit` | POST, PUT, DELETE `/api/bots*` |
| `skills:view\|fms:view` / `skills:edit\|fms:edit` | GET / other methods on `/api/skills*` |
| `reports:view` / `:edit` | GET / other methods on `/api/reports*`, `/api/watches*` |
| `fms:view` / `:edit` | GET / other methods on `/api/fms*`, `/api/departments*` |
| `connectors:view\|chrome:view\|computer:view\|bots:view` | GET `/api/plugins` |
| `connectors:view` / `:edit` | GET / other methods on `/api/drive*`; PATCH, POST `/api/plugins/*`; `/api/mcp/servers*`; POST `/api/pc/devices` |
| `computer:view` | POST `/api/pc/link`, `/api/pc/mine` |
| `connectors:view\|computer:view` | GET, DELETE, PUT `/api/pc/devices*` |
| `chrome:view` | `/api/chrome/devices*` |
| `admin` | `/api/access*`, GET `/api/outbox`, `/api/warehouse` |

Inside the handlers, after the rule passed:
- FMS: one department's route needs `sees(dept_id)`; a system's route needs `sees(department_of(sid))`, else 404 as if it
  did not exist. Needs all departments: `/api/fms/import`, `/master*`, `/autodetect`, POST `/api/fms/check`,
  `/api/departments/refresh`, PUT settings, add or delete a department. A partial view gets `master: null`, and
  `overview`'s cards, worst, stuck and biggest drop come only from its departments.
- Skills: `sys-*` skills follow the system's department and `fms` level; the others follow `skills`.
- Saved reports: an item is listed, opened and downloaded if its SQL is allowed for the person (Task 3's
  `access.sql_level`), or it has no SQL and they made it; admins see all.
- Alerts: list only those whose SQL the person may run. Reports: `last_result` is `null` without `company_data`.
- Company PCs (no owner) need `connectors:edit` to remove or switch; personal ones stay with owner or admin. Switching
  the `chrome` and `computer` connectors for everyone stays admin-only.
- `/api/plugins` without `connectors:view` returns only the `chrome` and `computer` rows the person has, or id, name and
  enabled for a bot editor.

- [ ] **Step 1: Write the failing tests** — `test_every_route_has_a_rule` (walks `main.app.routes`: each `/api` HTTP route
  matches a rule, and each rule matches a route, so a new route cannot be forgotten), `test_rule_table` (parametrized:
  one GET and one write per module with no access, View, Edit → 403/403, 200/403, 200/200),
  `test_fms_only_own_departments` (overview, panel, detail, jobs, skill; another department's id → 404; no other
  department's name anywhere in the JSON), `test_fms_company_wide_needs_all_departments`,
  `test_department_deleted_or_renamed`, `test_saved_report_with_fms_sql_hidden`, `test_bot_instructions_hidden_from_chat_only`,
  `test_plugins_limited_view`, `test_unlisted_path_is_admin_only`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run the whole suite** — pass.
- [ ] **Step 5: Commit** — "Check every route against one access table".

### Task 5: Chat follows the same access

**Files:**
- Modify: `apps/api/app/tools.py`, `apps/api/app/orchestrator.py`, `apps/api/app/office_pc.py`, `apps/api/app/attached_sheets.py`,
  `apps/api/app/sheet_edit.py`, `apps/api/app/main.py` (`approve`, `chat`, `run_report`), `apps/api/app/evals.py`
- Create: `apps/api/app/fms_chat.py`, `apps/api/tests/test_access_chat.py`

**Interfaces:**
- Consumes: `access.person`, `access.CURRENT`, `departments.overview/department_detail/jobs/department_of`.
- Produces:
  - `tools.module_for(tool) -> tuple[str, str] | None`: own-Drive reading, making a sheet and `skill_read` → None;
    plugin `drive_edit` → `("drive_changes","edit")`; `chrome` → `("chrome","view")`; `computer` → `("computer","view")`;
    every other plugin → `("company_data","view")`; `fms_scores` → `("fms","view")`
  - `tools.enabled_tools(plugins, person)` (second argument was an email)
  - `access.sheet_blocked(person, spreadsheet_id) -> bool`: an FMS system's sheet, or the system list, without that department
  - Tool `fms_scores {department?, week?, show: "summary"|"jobs", doer?, late_only?}`, offered when the person has `fms`
    but not all departments
  - `orchestrator.run(..., person: access.Person | None = None)`; `orchestrator.PENDING[approval_id] = (future, email)`;
    `resolve_approval(approval_id, decision, edited_input=None, by: str | None = None)` (`by=None` = the server itself)

- [ ] **Step 1: Write the failing tests** — `test_tools_follow_modules` (no `company_data`: no `sql_*`, `docs_search`,
  `gdrive__*`, `wa_send`, company-PC tools; no `drive_changes` edit: no Drive change tools; no `computer`: none of the own
  PC's tools), `test_access_lost_between_tools` (a fake model asks for two tools; the person is disabled after the first;
  the second is not run and the answer says access changed), `test_access_lost_while_card_is_open` (approving does not
  run the tool), `test_only_the_asker_can_approve` (another signed-in person → 404, the card stays open; the asker → ok),
  `test_fms_scores_only_own_departments` (asking for another department lists only the allowed names),
  `test_fms_sheet_closed_through_shared_drive` (`gdrive__sheet_read`, attached sheet total and sheet edit preview on a
  registered FMS sheet are refused without that department), `test_system_skill_hidden` (not in the prompt's skill list;
  `skill_read` refuses), `test_report_run_never_has_fms`, `test_picker_hides_shared_sheets_without_company_data`.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Load the person again (`access.person(email)`) before every tool call, including screen
  steps, and once more after an approval. Refusal text for the model: "This person no longer has access to this. Tell
  them to ask their admin." Evals run as `FULL`, scheduled reports and their approvals as `SYSTEM`.
- [ ] **Step 4: Run the whole suite** — pass. **Step 5: Commit** — "Limit chat tools, approvals and FMS answers by access".

### Task 6: Access API for admins

**Files:**
- Modify: `apps/api/app/main.py`
- Create: `apps/api/tests/test_access_api.py`

**Interfaces:**
- Produces:
  - `GET /api/access` → `{modules: [{key, label, levels}], departments: [{id, name}], people: [{email, name, active, admin, modules, departments, waiting_first_login, locked, last_login, updated_by, updated_at}]}`;
    labels exactly as in the spec's table; admins first, marked `admin: true` even without a row
  - `POST /api/access {email, name, password, modules, departments}`; `PATCH /api/access/{email} {name?, modules?, departments?, active?}`;
    `POST /api/access/{email}/password {password}`

- [ ] **Step 1: Write the failing tests** — `test_only_admins`, `test_add_then_sign_in_then_limited`,
  `test_change_applies_to_next_request`, `test_admin_rows_cannot_be_changed` (409), `test_reset_unlocks`,
  `test_no_password_or_hash_in_any_reply`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run the whole suite** — pass.
- [ ] **Step 5: Commit** — "Add the access API".

### Task 7: Website: sign in, first password, menu by access

**Files:**
- Create: `apps/web/src/lib/access.ts`, `apps/web/src/components/AccessGate.tsx`, `apps/web/src/app/password/page.tsx`
- Modify: `apps/web/src/app/login/page.tsx`, `apps/web/src/app/link/page.tsx`, `apps/web/src/app/layout.tsx`, `apps/web/src/lib/api.ts`,
  `apps/web/src/components/Sidebar.tsx`

**Interfaces:**
- Consumes: `/api/me`, `/api/login`, `/api/me/password` (Task 2); the `code` values `no_access`, `password_change`.
- Produces: `type Me = {email, name, admin, modules, departments, must_change, drive}`; `useMe(): Me | null` (one shared
  request, read again on sign-in, on window focus and after a `no_access` reply); `can(me, module, level?)`;
  `PAGE_MODULE: Record<path, module>`; `<AccessGate>` around the page in the layout

- [ ] **Step 1: Login page:** Google first, then "Or sign in with email and password" (email, password, **Log in**); the old
  "company password" form only when `config.password`. After login save token, name and email; `must_change` → `/password`.
- [ ] **Step 2: `/password`:** "Choose your own password" with the first password, the new one twice and **Save password**;
  saves the new token, then goes to `next`. `api.ts` sends any `password_change` reply there. The sidebar is hidden on it.
- [ ] **Step 3: Menu:** Sidebar rows come from `can()`; Connectors also shows with `chrome` or `computer`; Access is an
  admin row in the account menu; "Change password" shows for people with an email. Without `chat`, New chat and the chat list are hidden.
- [ ] **Step 4: AccessGate:** for a page the person may not open: title "You don't have access", text "Ask your admin to
  turn on <module label> for you.", and the first page they can open as a link. With no module at all: "Your account has
  no modules yet. Ask your admin."
- [ ] **Step 5: Check** tsc, eslint, build — Expected: clean. Browser at 1280 and 375 px, local servers: sign in with a first
  password, get sent to `/password`, choose one, see only the given rows; open `/fms` by address without access; have an
  admin withdraw Skills while `/skills` is open, then focus the window; `/link` with an email-and-password login.
- [ ] **Step 6: Commit** — "Sign in with email and password, and show only allowed pages".

### Task 8: Website: the Access page

**Files:**
- Create: `apps/web/src/app/access/page.tsx`, `apps/web/src/components/AccessForm.tsx`, `apps/web/src/components/PasswordOnce.tsx`

**Interfaces:**
- Consumes: Task 6's API; `Page`, `Section`, `ErrorNote`, `inputCls`, `btnPrimary`, `btnGhost` from `Page.tsx`.

- [ ] **Step 1: Build** the list (name, email, Active / Disabled / Waiting for first login / Locked / Admin), a search box,
  **Add person**, and per person **Edit**, **Reset password**, **Disable** or **Enable** (Disable asks first, naming the person).
- [ ] **Step 2: Form:** per module a radio group with only its levels; FMS View or Edit opens department boxes plus "All
  departments"; saving FMS with no department is stopped in the form. **Generate** makes 12 characters with
  `crypto.getRandomValues`, without `0 O 1 l I`.
- [ ] **Step 3: Password shown once** with **Copy message**: website address, email, password, and "You will choose your own
  password when you sign in. This one works for 7 days." Text above: "This password is shown only now."
- [ ] **Step 4: Check** tsc, eslint, build. Browser: add a person, copy the message, sign in as them in a second browser
  profile, edit their access and see it change, reset, disable (their next click goes to sign-in); keyboard only; 375 px.
- [ ] **Step 5: Commit** — "Add the Access page".

### Task 9: Website: hide what a View person cannot do

**Files:**
- Modify: `apps/web/src/app/{plugins,skills,bots,sheet-changes,artifacts,reports,memory,models,logs,fms}/page.tsx`,
  `apps/web/src/components/{Chat,DepartmentScore,ReportCard,SheetChanges,SheetPicker}.tsx`

- [ ] **Step 1:** Each page hides its add, edit, delete, run and toggle controls without `can(me, module, "edit")`; forms
  that show content (skill, bot, routing) become read-only text.
- [ ] **Step 2:** FMS: company-wide controls only with all departments; the tabs show the person's departments. Connectors: without
  `connectors`, only the Chrome and Computer sections they have.
- [ ] **Step 3:** Chat: "Correct query, remember it" needs `memory:edit`; Save needs `saved_reports:edit`; Undo needs
  `drive_changes:edit`.
- [ ] **Step 4: Check** tsc, eslint, build. Browser, as one View-only and one Edit person: every page opens, and no visible
  control answers "You don't have access". List any that does in the ledger and fix it.
- [ ] **Step 5: Commit** — "Hide controls a person cannot use".

### Task 10: Docs, whole check, going live

**Files:**
- Modify: `docs/ARCHITECTURE.md` (login, safety rules, module list, "where do I find"), `docs/DEPLOY.md` (login and admins),
  `apps/api/.env.example`, `CLAUDE.md` ("Every new `/api` route needs a rule in `access_rules.py`; a test fails without one.")

- [ ] **Step 1: Docs**, in English, including the rewritten login part of `DEPLOY.md`.
- [ ] **Step 2: Run everything** — API suite, `apps/pc_connector`, `apps/desktop` and extension tests, web tsc, eslint, build — Expected: all pass.
- [ ] **Step 3: Whole walk-through in the browser:** admin, a person with Chat + FMS for one department, a person with Chat only.
- [ ] **Step 4: Ask the user** before commit and push. Tell them what changes at that moment: people not in the list cannot
  sign in, the shared password stops, and existing people have only Chat, Saved reports and Drive changes until given more.
- [ ] **Step 5: After the deploy** (only with that yes): check `/api/health` for `sql_guard` = `login`, that the admin's own
  login and desktop app still work, and have the admin open **Access** and give modules the same hour.
