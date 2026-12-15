# Office PC Connector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A program on an office Windows PC connects out to BSM AI over a WebSocket so the AI can list/read files in allowed folders and run owner-listed tasks (with approval), on Claude models only.

**Architecture:** Server module `office_pc.py` owns device keys, the live connection registry and the agent tools it exposes; `/api/pc/connect` is the WebSocket. The PC program `apps/pc_connector/connector.py` reads a local `config.toml` (folders, tasks), announces its tools in a `hello`, and answers `call` messages. Tools are marked `claude_only`; the orchestrator hides them from non-Claude models.

**Tech Stack:** FastAPI WebSocket (server), Python 3.11 + `websockets>=14`, `openpyxl`, `pypdf` (PC), Next.js (Connectors page).

**Spec:** `docs/superpowers/specs/2026-12-15-office-pc-connector-design.md`

## Global Constraints

- PC never accepts inbound connections; it dials `wss://<api>/api/pc/connect` with `Authorization: Bearer <device key>`.
- Device key shown once; server stores only SHA-256 hash; Remove revokes and drops the connection.
- Folders are config **names**; resolved paths outside the folder are refused (`..`, absolute, links out).
- Limits: `list_files` max 500 entries; `read_file` max 5 MB file, 200 rows, 20,000 chars; task timeout max 300 s; task output max 20,000 chars.
- `run_task` always needs approval, card not editable (`fixed_input=True`); tasks run without a shell.
- Office PC tools only offered on Claude (`provider == "anthropic"`); otherwise the AI says "ye kaam Claude model pe hi hota hai".
- Pairing / removing devices: admins only (`auth.is_admin`). Using the tools: any logged-in user.
- Ping every 30 s; reconnect backoff 1 s → 60 s.
- No commit/push until the user asks (ledger only).

## Review Focus

1. PC goes offline mid-call → caller gets "Office PC offline" error within the timeout, not a hang. (Task 1 test `test_call_fails_when_pc_disconnects`)
2. Model falls back from Claude to Groq mid-answer → PC tools disappear from the next request and a queued PC call is refused. (Task 2 test `test_pc_tools_refused_on_non_claude`)
3. Same key connects twice (connector restarted) → newer connection wins, old one closed, no duplicate tools. (Task 1 test `test_second_connection_replaces_first`)
4. File path with `..\\..\\Windows` or `C:\\` or a link out → refused with a clear message. (Task 3 tests)
5. Task input not matching its declared choices/pattern (e.g. `; del *`) → refused before running. (Task 3 test `test_task_input_rejected`)

---

### Task 1: Server — devices, WebSocket link, tools

**Files:**
- Create: `apps/api/app/office_pc.py`
- Modify: `apps/api/app/main.py` (lifespan `office_pc.init()`, endpoints), `apps/api/app/tools.py` (`Tool.claude_only`, include `office_pc.agent_tools()` in `enabled_tools`)
- Test: `apps/api/tests/test_office_pc.py`

**Interfaces (produces):**
- `office_pc.init() -> None` creates `pc_devices(id TEXT PK, name TEXT, key_hash TEXT, created_at DOUBLE PRECISION, last_seen DOUBLE PRECISION, revoked INTEGER DEFAULT 0)`.
- `create_device(name: str) -> dict` → `{"id": 8-hex, "name", "key": "bsmpc_" + 43-char urlsafe}`; inserts plugin row `pc_<id>` (category "Office PC", status "offline", enabled 1).
- `revoke_device(device_id: str) -> bool`; `list_devices() -> list[dict]` (`id, name, online, last_seen, pc_name, tools`).
- `device_for_key(key: str) -> dict | None` (constant-time hash compare, not revoked).
- `class Link`: `async call(tool: str, args: dict, timeout: float) -> dict` raises `ToolInputError` on PC error/offline/timeout.
- `async serve(ws: WebSocket, device: dict) -> None` — runs one connection: expects `hello` first (10 s), registers in `LINKS[device_id]` (closing an older link), routes `result`/`error`, answers `ping` with `pong`, on exit fails pending futures with "Office PC offline ho gaya" and sets plugin status "offline".
- `agent_tools() -> list[Tool]` — per live link, `Tool(ToolSpec(f"pc_{id}__{name}", f"[Office PC: {device name}] {desc}", schema), arun=…, needs_approval=not read_only, fixed_input=not read_only, plugin=f"pc_{id}", claude_only=True)`.
- Messages: PC→S `{"type":"hello","version":"1","pc":str,"tools":[{"name","description","input_schema","read_only"}]}`, `{"type":"result","id","result":dict}`, `{"type":"error","id","error":str}`, `{"type":"ping"}`; S→PC `{"type":"call","id","tool","args"}`, `{"type":"pong"}`.
- Endpoints: `WS /api/pc/connect` (Bearer device key; bad key → close 4401 before accept-handshake completes), `POST /api/pc/devices {name}` (admin) → create_device, `GET /api/pc/devices` (admin), `DELETE /api/pc/devices/{id}` (admin). `GET /api/plugins` keeps `pc_` rows only for non-revoked devices and adds `pc: {online, last_seen, pc_name}`.

- [ ] **Step 1: Write failing tests** (`db` marker, TestClient WebSocket with a fake PC): `test_pairing_returns_key_once_and_hash_stored`, `test_bad_or_revoked_key_refused`, `test_hello_makes_agent_tools` (names `pc_<id>__list_files`, run_task needs approval + fixed_input, all `claude_only`), `test_call_round_trip`, `test_pc_error_becomes_tool_error`, `test_call_fails_when_pc_disconnects`, `test_second_connection_replaces_first`, `test_devices_endpoints_admin_only`, `test_plugins_lists_pc_row_with_online`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_office_pc.py` → FAIL (no module).
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** the file → PASS; full suite → all pass.

### Task 2: Orchestrator — Claude-only gate

**Files:** Modify `apps/api/app/orchestrator.py`; Test `apps/api/tests/test_office_pc.py`.

**Interfaces:** consumes `Tool.claude_only`. Produces `visible_specs(tools: list[Tool], provider: str) -> list[ToolSpec]` in orchestrator (drops `claude_only` unless provider is `"anthropic"`), used for every LLM step (recomputed after a model fallback); a `claude_only` tool call from a non-Claude model returns error text "Office PC ka kaam sirf Claude model pe hota hai. Model chooser me Claude chuno." without calling the PC. System prompt gains one line when any `claude_only` tool is enabled and the model is not Claude: tell the user to pick Claude for office PC work.

- [ ] **Step 1: Failing tests** `test_visible_specs_hides_pc_tools_for_groq`, `test_pc_tools_refused_on_non_claude` (fake provider asks for a pc tool → result error text above, fake PC never called).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS + full suite.

### Task 3: PC connector program

**Files:**
- Create: `apps/pc_connector/connector.py`, `config.example.toml`, `requirements.txt` (`websockets>=14`, `openpyxl>=3.1`, `pypdf>=5`), `start-connector.bat`, `README.md` (Hinglish setup + Task Scheduler auto-start)
- Test: `apps/pc_connector/tests/test_connector.py`

**Interfaces (produces):**
- `load_config(path: Path) -> Config`; `Config(server: str, key: str, pc_name: str, folders: dict[str, Path], tasks: dict[str, Task])`; `Task(name, description, command: list[str], inputs: list[TaskInput], timeout: int ≤300, output_folder: Path | None)`; `TaskInput(name, kind: "text"|"date"|"choice", choices: list[str] | None, pattern: str | None)`. `{input}` placeholders in `command` items are replaced by validated values.
- `class ConnectorError(Exception)`.
- `safe_path(cfg, folder: str, rel: str = "") -> Path`.
- `list_files(cfg, folder, subpath="", pattern="*") -> dict` (`entries[{name,type,size,modified}]`, `truncated`).
- `read_file(cfg, folder, path, sheet=None, max_rows=200) -> dict` (`kind: text|csv|excel|pdf`, `columns`/`rows` or `text`, `truncated`).
- `run_task(cfg, task, inputs: dict) -> dict` (`exit_code, output, output_files[{name,size,preview}]`) — `subprocess.run(argv, shell=False, timeout=…)`; preview of each new output file via `read_file` logic (rows/text, capped). *(Ruling: files come back as previews, not downloads, in v1 — current chat downloads are stored by Claude's Files API.)*
- `tool_list(cfg) -> list[dict]` — `list_files`/`read_file` (read_only, `folder` enum of names), `run_task` only if tasks exist (`task` enum).
- `async handle(cfg, msg: dict) -> dict | None`; `async run_forever(cfg)` (connect with header, send hello, ping 30 s, backoff 1→60 s, log every call to `connector.log`).

- [ ] **Step 1: Failing tests** `test_safe_path_refuses_dotdot_absolute_and_unknown_folder`, `test_safe_path_refuses_link_out` (skip if symlinks unavailable), `test_list_files_limit_and_pattern`, `test_read_csv_excel_text_limits`, `test_read_file_too_big`, `test_task_runs_with_inputs_no_shell`, `test_task_input_rejected`, `test_task_timeout_kills`, `test_task_output_file_preview`, `test_tool_list_hides_run_task_without_tasks`, `test_handle_call_and_error`.
- [ ] **Step 2: Run** `uv run --with websockets --with openpyxl --with pypdf --with pytest pytest -q apps/pc_connector/tests` → FAIL.
- [ ] **Step 3: Implement.** **Step 4: Run** → PASS.

### Task 4: Connectors page — add / show / remove office PC

**Files:** Modify `apps/web/src/app/plugins/page.tsx` (+ `apps/web/src/lib/api.ts` types).

**Interfaces:** consumes the Task 1 endpoints and `Plugin.pc`. "Add office PC" button (shown when `/api/me` says admin) → dialog asks name → shows key once with Copy and the 3 setup steps; `pc_` rows show Online/Offline + last seen + PC name; Remove calls `DELETE /api/pc/devices/{id}`.

- [ ] **Step 1:** Implement; `npx tsc --noEmit`, `npx eslint`, `npm run build` clean.
- [ ] **Step 2:** End to end on this machine: local API + connector with a temp `config.toml` (one folder of sample files, one harmless task); Connectors page shows Online; chat (demo provider can't call tools — verify tool calls through the API test path and the page state) ; Remove → connector gets 4401 and stops retrying with a clear log line.

## Self-review notes

- Spec coverage: pairing/revoke (T1, T4), outbound WS + ping/backoff (T1, T3), tools + limits + path safety (T3), approval + fixed input (T1), offline message (T1), Claude-only (T2), plugin row/switch (T1, T4), README/Task Scheduler (T3). Spec item "task files as downloads" changed to previews by ruling above.
