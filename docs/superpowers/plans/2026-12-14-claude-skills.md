# Claude skills (files, code, web search) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a Claude model answers, it can make xlsx/docx/pptx/pdf files, run code, and search/read the web; files show as download buttons under the answer.

**Architecture:** `AnthropicProvider.complete()` adds Claude's server tools and the container (skills + this chat's container id, found in the history's last Claude `raw`), resumes `pause_turn`, and returns server-tool notes, generated file ids and web-search counts. The orchestrator emits a `file` event per file; `/api/chat` saves it (via steps meta, as today) plus a `files` row; `GET /api/files/{id}` streams it to a logged-in owner of that chat. The web app renders file buttons and downloads with the login token.

**Tech Stack:** FastAPI, anthropic SDK 2.20 (`client.messages`, `client.beta.messages`, `client.files`), Postgres, Next.js/React.

**Spec:** `docs/superpowers/specs/2026-12-14-claude-skills-design.md`

## Global Constraints

- Tool types exactly: `{"type": "code_execution_20260521", "name": "code_execution"}`, `{"type": "web_search_20260318", "name": "web_search"}`, `{"type": "web_fetch_20260318", "name": "web_fetch"}`.
- Container: `{"skills": [{"type": "anthropic", "skill_id": s, "version": "latest"} for s in ("xlsx", "docx", "pptx", "pdf")]}`, plus `"id": <last container id>` once one exists.
- Settings `CLAUDE_CODE_EXEC` (code + file skills) and `CLAUDE_WEB_SEARCH` (web search + fetch), both default on (`"1"`); `"0"` turns off.
- Only the Anthropic provider changes behaviour; other providers and their tests stay untouched.
- `pause_turn`: append the paused content, resend; at most 5 resumes per `complete()` call.
- Web search cost: `usage.server_tool_use.web_search_requests` × `WEB_SEARCH_USD` (default 0.01; confirm against the pricing page at build time).
- Prompt rule (Claude only, appended to system): "Internet search/fetch mein kabhi company ke numbers, party ke naam, phone/email ya koi andar ki baat mat daalo; sirf general shabd."
- Download requires login and that the file's chat belongs to the caller (`_own`).
- No commit and no push until the user asks; the "Commit" steps mark where a commit would go.

## Review Focus

- A Claude reply that uses no server tool at all → identical request/answer as before except the added tools/container; must not error. (Task 1 test `test_plain_reply_unchanged`.)
- Second question in the same chat → the request reuses the first reply's container id. (Task 1 `test_reuses_container_from_history`.)
- History that falls back from Claude to Gemini and back → raw Claude blocks replayed only to Claude; Gemini sees text. (Already true; Task 1 `test_other_provider_history_ignored` keeps it pinned.)
- `pause_turn` that never finishes → stops after 5 resumes with an `LLMError`, which the fallback loop turns into the next model. (Task 1 `test_pause_turn_gives_up`.)
- Someone downloads another person's file id → 404/403, not the file. (Task 3 `test_file_download_other_user_blocked`.)

---

### Task 1: Provider sends server tools and reads what they did

**Files:**
- Modify: `apps/api/app/config.py`, `apps/api/app/llm/base.py`, `apps/api/app/llm/anthropic_provider.py`, `apps/api/.env.example`
- Test: `apps/api/tests/test_claude_tools.py` (new)

**Interfaces:**
- Produces: `Usage.web_searches: int = 0`; `LLMResult.files: list[dict]` (default empty; each `{"file_id", "name", "mime"}`); `LLMResult.raw` for Anthropic gains `"container": str | None`; `config.CLAUDE_CODE_EXEC: bool`, `config.CLAUDE_WEB_SEARCH: bool`, `config.WEB_SEARCH_USD: float`; `anthropic_provider.server_tools() -> list[dict]`; `anthropic_provider.container_for(messages: list[dict]) -> dict | None`; `AnthropicProvider.download(file_id: str) -> tuple[bytes, str, str]` (bytes, filename, mime).
- Notes for the steps view (strings in `LLMResult.notes`): `"Internet search: <query>"`, `"Web page padha: <url>"`, `"Code chalaya"`, `"File banayi: <name>"`.

Tests use a fake `client` on the provider (`p.client = Fake(...)` whose `messages.create` / `beta.messages.create` record kwargs and return objects with `to_dict()`, and `files.retrieve_metadata` returns `filename`/`mime_type`).

- [ ] **Step 1: Write failing tests** in `tests/test_claude_tools.py`:
  - `test_tools_and_skills_sent`: kwargs `tools` contain the three server tool dicts after the custom tools; `container["skills"]` ids == `["xlsx","docx","pptx","pdf"]`; no `"id"` key on first call.
  - `test_flags_turn_tools_off`: with `CLAUDE_CODE_EXEC=0` → no code tool, no `container`; with `CLAUDE_WEB_SEARCH=0` → no web tools.
  - `test_reuses_container_from_history`: history's last assistant `raw={"provider":"anthropic","content":[...],"container":"cont_1"}` → `container["id"] == "cont_1"`.
  - `test_other_provider_history_ignored`: assistant `raw={"provider":"gemini"}` → no container id.
  - `test_file_and_notes_collected`: response content with `server_tool_use` (`name:"web_search"`, `input:{"query":"cotton yarn rate"}`), `server_tool_use` (`name:"bash_code_execution"`), and `bash_code_execution_tool_result` whose `content.content == [{"type":"bash_code_execution_output","file_id":"file_9"}]`; metadata `Outstanding.xlsx` → `res.files == [{"file_id":"file_9","name":"Outstanding.xlsx","mime":...}]`, notes include `"Internet search: cotton yarn rate"`, `"Code chalaya"`, `"File banayi: Outstanding.xlsx"`; `usage.server_tool_use.web_search_requests=2` → `res.usage.web_searches == 2`; `res.raw["container"]` taken from response `container.id`.
  - `test_pause_turn_resumes`: first response `stop_reason:"pause_turn"`, second `end_turn` → two calls, second call's last message is the paused assistant content; result text from second; usage summed.
  - `test_pause_turn_gives_up`: always `pause_turn` → `LLMError` after 6 calls (1 + 5 resumes).
  - `test_plain_reply_unchanged`: plain text response → `files == []`, `notes == []`, text as given.
  - `test_cost_counts_web_searches` (in same file, against `catalog.cost_inr`): see Task 2.
- [ ] **Step 2: Run** `uv run pytest tests/test_claude_tools.py -q` → fails (no `files`, no tools).
- [ ] **Step 3: Implement.** Config flags via the existing `_f`/env helpers. In `complete()`: build kwargs as today, append `server_tools()`, set `container` from `container_for(messages)` when code exec is on, add a Claude-only system block with the file/search guidance and the privacy rule, loop on `pause_turn` (accumulate content blocks and usage across calls; final `raw.content` = all blocks in order). Parse block types `server_tool_use`, `bash_code_execution_tool_result`, `code_execution_tool_result`, `text_editor_code_execution_tool_result`; collect every nested `file_id`; look each up with `files.retrieve_metadata`. `download()` uses `client.files.download(file_id)` + metadata.
- [ ] **Step 4: Run** the file and the whole suite → all pass.
- [ ] **Step 5: Commit** `Claude: code, file skills and web search as server tools`.

### Task 2: Orchestrator emits files and counts search cost

**Files:**
- Modify: `apps/api/app/catalog.py`, `apps/api/app/orchestrator.py`
- Test: `apps/api/tests/test_claude_tools.py`, `apps/api/tests/test_fallback.py` (fake gains nothing; must still pass)

**Interfaces:**
- Consumes: `LLMResult.files`, `Usage.web_searches`, `config.WEB_SEARCH_USD`.
- Produces: `catalog.cost_inr(model, input, output, cache_read=0, cache_write=0, web_searches=0) -> float`; event `{"type": "file", "step": int, "file_id": str, "name": str, "mime": str}` yielded right after the `llm` event of the step that made it.

- [ ] **Step 1: Failing tests:** `test_cost_counts_web_searches` — Claude Sonnet, 0 tokens, 3 searches → `round(3*0.01*USD_INR, 4)`; `test_orchestrator_emits_file_event` — fake provider returning `files=[{"file_id":"f1","name":"a.xlsx","mime":"x"}]` (reuse the `agent` fixture pattern from `test_fallback.py`) → one event `{"type":"file","file_id":"f1","name":"a.xlsx",...}` before `answer`.
- [ ] **Step 2: Run** → fail.
- [ ] **Step 3: Implement** the extra cost term and the event loop in `orchestrator.run` after the `llm` yield.
- [ ] **Step 4: Run** full suite → pass.
- [ ] **Step 5: Commit** `Agent: file events and web search cost`.

### Task 3: Save files and serve downloads

**Files:**
- Modify: `apps/api/app/store.py` (table `files (file_id TEXT PRIMARY KEY, conversation_id TEXT, message_step INTEGER, name TEXT, mime TEXT, created_at DOUBLE PRECISION)`, add to `APP_TABLES`), `apps/api/app/main.py`
- Test: `apps/api/tests/test_api.py` (DB-marked)

**Interfaces:**
- Consumes: `file` event; `AnthropicProvider.download`.
- Produces: `GET /api/files/{file_id}` → bytes, `Content-Type` = mime, `Content-Disposition: attachment; filename*=UTF-8''<name>`.

- [ ] **Step 1: Failing tests:** `test_file_event_saved_and_downloadable` (monkeypatch `orchestrator.run` to yield a file event + answer + done, and the provider's `download` to return `(b"xx","a.xlsx","application/x")`; after chat, GET returns `b"xx"` with the header); `test_file_download_other_user_blocked` (other user's token → 404); `test_unknown_file_404`.
- [ ] **Step 2: Run** → fail.
- [ ] **Step 3: Implement**: in `/api/chat` `events()`, on `file` events insert a row (`ON CONFLICT DO NOTHING`); the event still goes into `steps`. Endpoint looks up the row, calls `_own(request, conversation_id)`, downloads via `get_provider("anthropic").download`, maps `LLMError`/SDK errors to 502 with a plain message.
- [ ] **Step 4: Run** suite with and without DB → pass / skip.
- [ ] **Step 5: Commit** `API: save generated files and download them`.

### Task 4: Web — file buttons under the answer

**Files:**
- Modify: `apps/web/src/lib/api.ts` (`AgentEvent` gains the `file` variant; `downloadFile(fileId: string, name: string): Promise<void>` — fetch with `authHeaders()`, 401 handling, blob → object URL → `<a download>`), `apps/web/src/lib/turns.ts` (`Turn.files: {file_id,name,mime}[]`, `applyEvent` case `file` appends, deduped by id), the component that renders an assistant answer (under the text, a row of buttons: file-type icon + name; click → `downloadFile`; failure shows the error inline), `apps/web/src/components/RunTrace.tsx` unaffected (notes already shown).
- Verify: `npm run lint` and `npx tsc --noEmit` clean; `npm run build` succeeds; in the browser preview (demo mode), replay a saved message whose meta has a file step → button appears.

- [ ] **Step 1:** Types + reducer case.
- [ ] **Step 2:** `downloadFile` helper.
- [ ] **Step 3:** Buttons in the answer view.
- [ ] **Step 4:** lint, tsc, build; browser check with a seeded message.
- [ ] **Step 5: Commit** `Web: download buttons for files the agent made`.

### Task 5: Docs

- Modify `apps/api/.env.example` (done in Task 1) and `docs/DEPLOY.md`: short section "Claude ki skills" — what turns on with `ANTHROPIC_API_KEY`, the two flags, cost note, privacy rule.
- Commit `Docs: Claude skills settings`.
