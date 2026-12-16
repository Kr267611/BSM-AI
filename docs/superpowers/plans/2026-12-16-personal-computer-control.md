# Computer control for every staff member Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each staff member pairs their own Windows PC under "Computer control" and BSM AI works only on that person's own PC.

**Architecture:** Office PCs get an owner (`pc_devices.user_email`, NULL = company PC). Personal PCs are
paired by the person, governed by one admin switch (plugin `computer`), and their tools go only to their
owner's chat. The connector asks for its key on first run and ships as a zip from the website.

**Tech Stack:** FastAPI + pytest (apps/api), Python connector + pytest (apps/pc_connector), Next.js (apps/web).

**Spec:** `docs/superpowers/specs/2026-12-16-personal-computer-control-design.md`

## Global Constraints

- Branch `computer-control` from main `2163e25`. No commit or push until the user asks.
- Personal PC = row with `user_email` set; company PC = `user_email` NULL, behaviour unchanged except its screen tool is admin-only.
- Feature switch: plugin id `computer`, name "Computer control", category "Computer", off by default, admin-only toggle.
- Pairing a personal PC needs a Google login (password login refused, like Chrome).
- User-facing text in simple Hinglish.

## Review Focus

1. Staff A's chat must never list or call staff B's PC tools, even while B's PC is online. (Task 2)
2. Personal PCs must not appear as plugin cards for everyone (no `plugins` row per personal PC). (Task 1)
3. A removed personal PC disconnects at once and its key stops working. (Task 1)
4. Connector first run with an empty or wrong-prefix key asks again instead of writing a bad config. (Task 3)
5. Admin who is only the password login (ADMIN_EMAILS unset) still sees all PCs and the switch. (Task 1)

---

### Task 1: Owners, pairing and lists on the server

**Files:**
- Modify: `apps/api/app/office_pc.py` (schema, `create_device`, `list_devices`, `revoke_device`, `set_screen`), `apps/api/app/store.py` (PLUGINS row), `apps/api/app/main.py` (routes)
- Test: `apps/api/tests/test_personal_pc.py` (new)

**Interfaces:**
- Produces: `office_pc.create_device(name: str, owner: str | None = None) -> {id, name, key}` — owner set: no plugins row, `screen_enabled=1`.
- Produces: `office_pc.list_devices(email: str | None) -> list[dict]` — None = all (admin, rows carry `user_email`); else only that owner's PCs. Company PCs are listed only for admins.
- Produces: `office_pc.owner_of(device_id) -> str | None`; `revoke_device(device_id, email: str | None)` and `set_screen(device_id, enabled, email: str | None)` — `email=None` = admin, else must be the owner.
- Routes: `POST /api/pc/mine {name}` (Google user; 400 "Apna PC jodne ke liye Google se login karo." otherwise); `GET /api/pc/devices` any logged-in user (admin all, else own); `DELETE /api/pc/devices/{id}` and `PUT .../screen` owner or admin; `POST /api/pc/devices` stays admin-only; `PATCH /api/plugins/computer` admin-only.
- Store: PLUGINS row `("computer", "Computer control", "<Hinglish: staff apne PC jod ke BSM AI se screen chalwa sakein; har sawaal pe approval; admin hi on kare>", "Computer", "connected", 0, [], [])`.

- [ ] **Step 1: Write failing tests** (`pytestmark = pytest.mark.db`, H(email) bearer helper as in test_chrome_link):
  - `test_staff_pairs_own_pc_and_sees_only_it`: A and B each POST /api/pc/mine → GET as A lists only A's PC; key starts `bsmpc_`; no plugins row `pc_<id>` exists.
  - `test_password_login_cannot_pair_own_pc` → 400.
  - `test_only_owner_or_admin_removes_or_switches` (monkeypatch ADMIN_EMAILS=admin): B DELETE A's → 404; A PUT screen off → 200; admin DELETE → 200 and `device_for_key(key)` is None.
  - `test_admin_lists_everyone_with_owner` and password-login admin (ADMIN_EMAILS unset) also lists all.
  - `test_computer_switch_off_by_default_and_admin_only` (mirrors the Chrome test).
- [ ] **Step 2: Run** `uv run pytest -q tests/test_personal_pc.py` — Expected: FAIL (404 route / missing names).
- [ ] **Step 3: Implement** the interfaces; `ALTER TABLE pc_devices ADD COLUMN IF NOT EXISTS user_email TEXT` in SCHEMA; `INSERT` lists columns explicitly.
- [ ] **Step 4: Run** the file, then the whole suite — Expected: PASS (existing office PC tests unchanged).

### Task 2: Tools only for the owner

**Files:**
- Modify: `apps/api/app/office_pc.py` (`agent_tools`, `_screen_tool`), `apps/api/app/tools.py` (call site), `apps/api/app/orchestrator.py` (card line)
- Test: `apps/api/tests/test_personal_pc.py`

**Interfaces:**
- Consumes: `user_email` column / `Link.device["user_email"]` from Task 1.
- Produces: `office_pc.agent_tools(user_email: str = "") -> list` — company PC: files/tasks as today, screen tool only if `auth.is_admin(user_email)`; personal PC: all its tools only when `device.user_email == user_email.lower()`, with `plugin="computer"` and description prefix `[Aapka PC: <name>]`.
- Card: screen_control on a personal PC → `BSM AI aapke PC '<name>' ki screen chalayega (mouse aur keyboard). Plan: ...`.

- [ ] **Step 1: Write failing tests** (put fake `Link`s in `office_pc.LINKS` with `screen={"width":1280,"height":720,"off":[]}`):
  - `test_personal_pc_tools_only_in_owner_chat`: A's tool names include `pc_<id>__screen_control`; B's list has no `pc_<id>` tool.
  - `test_company_pc_screen_only_for_admin`: company PC with screen switch on → staff gets its file tools but not `__screen_control`; admin gets it.
  - `test_computer_switch_off_hides_personal_tools`: via `tools.enabled_tools(None, A)` with plugin `computer` disabled → no personal tools; enabled → present.
  - `test_card_names_the_personal_pc`: `orchestrator._approval_summary("pc_<id>__screen_control", {"plan": "Notepad"})` contains `aapke PC` and the PC name.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the whole API suite — Expected: all pass.

### Task 3: Connector first run and zip

**Files:**
- Modify: `apps/pc_connector/connector.py` (`main`), `apps/pc_connector/README.md` (staff steps first)
- Create: `apps/pc_connector/make-zip.py` → `apps/web/public/bsm-pc-connector.zip` (files: connector.py, screen.py, requirements.txt, start-connector.bat, config.example.toml, README.md; top folder `bsm-pc-connector/`; fixed dates so same files → same bytes)
- Test: `apps/pc_connector/tests/test_connector.py`

**Interfaces:**
- Produces: `first_run_config(path: Path, ask=input, pc_name: str = platform.node()) -> None` — loops until a key starting `bsmpc_` is typed, writes `config.toml` with `server`, `key`, `pc_name`, `[folders]` empty, `[screen] enabled = true`; does nothing if the file exists. `main()` calls it before `load_config` when the file is missing.
- Produces: `make-zip.py` exposing `build() -> bytes` and `OUT`.

- [ ] **Step 1: Write failing tests:** `test_first_run_asks_key_and_writes_config` (answers `["", "abc", "bsmpc_x"]` → file loads with `load_config`, key `bsmpc_x`, screen enabled, no folders); `test_first_run_leaves_existing_config`; `test_zip_matches_files`.
- [ ] **Step 2: Run** `uv run --no-project --python 3.12 --with-requirements requirements.txt --with pytest pytest -q tests` — Expected: new tests FAIL.
- [ ] **Step 3: Implement**, run `python make-zip.py`.
- [ ] **Step 4: Run** — Expected: all pass.

### Task 4: "Computer control" card on the Connectors page

**Files:**
- Modify: `apps/web/src/app/plugins/page.tsx` (new `ComputerPanel` + `AddMyPcDialog`, beside `ChromePanel`; personal PCs not shown as plugin cards)
- Modify: `apps/web/src/lib/api.ts` only if a type is needed

**Interfaces:**
- Consumes: routes from Task 1.
- Card: title "Computer control"; admin sees the on/off switch (PATCH `/api/plugins/computer`) and every PC with owner email; staff see their own PCs (name, Online/Offline + last seen, Screen on/off, Remove) and "Mera PC jodo".
- Dialog: name (default "<first name> ka PC"), then key once with Copy, and steps: 1) download `/bsm-pc-connector.zip` and unzip, 2) Python 3.11+ (link), 3) double-click `start-connector.bat`, paste key. Note when the admin switch is off.

- [ ] **Step 1: Implement.**
- [ ] **Step 2: Run** eslint, `npx tsc --noEmit`, `npm run build` — Expected: clean (2 old warnings only).
- [ ] **Step 3: Check in the browser pane** with local api+web (password login "preview" = admin): card shows switch; "Mera PC jodo" as a Google user is not possible locally, so check the dialog's error for password login and the admin list.

### Task 5: Whole check

- [ ] API, connector, extension suites and web lint/types/build green.
- [ ] Self-review of the branch against Review Focus (no subagents unless the user asks).
- [ ] Tell the user: ADMIN_EMAILS must list the owner's Google email on Render, or only the password login is admin.
