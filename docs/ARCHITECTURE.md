# BSM AI architecture

This is the map of the whole project for a new developer (or an AI coding assistant). Read it once top to
bottom; after that, use the "Where do I find..." table at the end.

Setup steps for the servers are in [DEPLOY.md](DEPLOY.md). The model and budget plan is in
[MODEL-PLAN.md](MODEL-PLAN.md). The reasoning behind each feature is in `docs/superpowers/specs/` (one design
doc per feature, dated) and `docs/superpowers/plans/` (how it was built).

---

## 1. What BSM AI is

BSM AI is a business assistant for a textile company (Bhaskar Silk Mills). Staff ask questions in Hinglish,
Hindi or English in a chat. The assistant answers from company data:

- the ERP data (purchase orders, invoices, parties) through read-only SQL,
- FMS sheets (Flow Management System: who must finish which step of which order, by when) in Google Drive,
- company documents (SOPs, policies) through search,
- the person's own Google Drive, when they sign in with Google.

It can also act: change a Google Sheet, rename or move Drive files, drive the person's own Chrome or PC
screen, send a WhatsApp message (demo only today). **Every action that changes something waits for the person
to press Approve on a card in the chat.** Every answer shows its steps: which model, which tool, which query,
how many rows, how long and how much it cost.

An FMS panel and department scorecard compute each department's weekly MIS score from
the FMS sheets and check it against the company's own scoring sheets.

---

## 2. The big picture

```
  Browser (staff)                    Staff PC (optional)           Staff Chrome (optional)
  Next.js web app on Vercel          apps/pc_connector             apps/chrome_extension
        |  HTTPS + SSE                     | WebSocket (dials out)       | WebSocket (dials out)
        v                                  v                             v
  +-------------------------------------------------------------------------------------+
  |  FastAPI backend on Render  (apps/api)                                              |
  |                                                                                     |
  |  main.py  -> routes, login check                                                    |
  |  orchestrator.py  -> the agent loop: route -> model -> tools -> approval -> answer  |
  |  router.py + catalog.py -> which model;  llm/*  -> one adapter per AI provider      |
  |  tools.py -> SQL, docs search, skills, sheets, Drive, Chrome, PC, MCP tools         |
  |  drive_sync.py (every 15 min) -> Drive docs into search, chosen sheets into SQL,    |
  |                                  department scores refresh                          |
  +-------------------------------------------------------------------------------------+
        |                     |                           |                      |
        v                     v                           v                      v
  Postgres + pgvector   AI providers                Google APIs            MCP servers
  (Render, bsm-db)      Anthropic (main), xAI,      Drive/Sheets/Docs      gdrive (built in,
  public = app state    OpenAI, Gemini, Groq,       OAuth sign-in          shared folder) +
  warehouse = data      Zhipu, OpenRouter                                  any HTTPS server
```

Two deploys, both automatic on every push to `main`:

| Part | Host | URL |
|---|---|---|
| Backend `apps/api` | Render, service from `render.yaml`, Singapore | https://bsm-ai.onrender.com |
| Database | Render Postgres 16 `bsm-db`, internal only | (via `DATABASE_URL`) |
| Web `apps/web` | Vercel, root directory `apps/web`, region `bom1` | https://bsm-ai-rho.vercel.app |

The web app talks only to the backend (`NEXT_PUBLIC_API_URL`). It never talks to the database, Google or any
AI provider directly.

---

## 3. Repository map

```
render.yaml                Render blueprint: backend service + Postgres, list of env vars
.github/workflows/ci.yml   CI: API tests (with a throwaway Postgres), PC connector tests, web tsc + eslint,
                           Chrome extension tests. No secrets, no paid model calls.
.github/workflows/android.yml          Android core tests, debug APK artifact, release build with a throwaway key
.github/workflows/android-release.yml  on a tag android-v*: the signed BSM-AI.apk release (section 12)
.github/workflows/desktop.yml          on a tag desktop-v*: the BSM-AI-Setup.exe release
docs/                      this file, DEPLOY.md, MODEL-PLAN.md, superpowers/specs + plans (feature history)

apps/api/                  Python 3.11+ FastAPI backend, managed with uv (pyproject.toml, uv.lock)
  app/                     all backend code (section 5)
  app/llm/                 one file per AI provider + neutral types
  mcp_servers/gdrive.py    Google Drive/Sheets MCP server for the shared folder (also has a fake "sample" Drive)
  skills/*.md              built-in skills (written work methods), e.g. fms.md
  sample_docs/             sample SOP/policy documents loaded into search
  evals/                   eval questions (cases.json), fake Drive (fake_drive.json), README
  scripts/                 local_postgres.py (local DB without installing Postgres), run_evals.py
  tests/                   pytest suite; most tests need a Postgres (DATABASE_URL)
  .env.example             settings with comments; copy to .env locally (never commit .env)

apps/web/                  Next.js 16 (App Router, Turbopack, cacheComponents), React 19, Tailwind 4
  src/app/<page>/page.tsx  one folder per page (section 9)
  src/components/          Chat, ApprovalCard, RunTrace, Sidebar, SheetPicker, DepartmentScore, Voice ...
  src/lib/api.ts           every call to the backend, login token handling, SSE reader
  AGENTS.md                written by `next dev`: this Next.js version differs from older docs

apps/chrome_extension/     Manifest V3 extension: chat in Chrome's side panel, drives the open tab
apps/pc_connector/         small Python program for a Windows PC: read allowed folders, run allowed tasks,
                           screen control, quick open commands (opener.py); dials in to the backend
apps/desktop/              BSM AI for Windows: the website in its own window + the PC connector in-process,
                           browser pairing, offline "Hey BSM", tray; built to BSM-AI-Setup.exe on a tag
apps/android/              BSM AI for Android (Kotlin): the chat + the phone as a device that opens apps,
                           WhatsApp, the call screen, maps, and with Accessibility on reads and uses the
                           screen; core/ is plain Kotlin with the tested logic
```

---

## 4. One chat question, end to end

This is the most important flow. Follow it once in the code and the rest of the project makes sense.

1. **Web** (`components/Chat.tsx`, `lib/api.ts`) sends `POST /api/chat` with the message, the chat id, the
   chosen model (`auto` by default), the bot, attached sheets, the ids of added photos and files (section 4a) and,
   inside the Chrome side panel, the open tab.
2. **Login check** (`main.require_login` → `access.for_token`) reads the `Authorization: Bearer` token, loads that
   person's access from the database and refuses the route when `access_rules.py` does not allow it (section 10).
3. **`main.chat`** saves the user message (`store.add_message`), loads the chat's attached sheets, starts a run
   log (`tracing.Trace`) and returns a **Server-Sent Events** stream.
4. **`orchestrator.run`** does the work and yields events:
   - **Route** (`router.classify`): sorts the question into `chat | data | docs | action`, plus `complex`.
     Word rules first; a cheap "fast" model only when it can help (never for short greetings, never when the
     person picked a model, at most `ROUTER_TIMEOUT_SECONDS`).
   - **Pick model** (`router.pick_model`): intent → tier (`fast | main | power`) → first model in that tier's
     order that has a key and is not switched off on the Models page. Order lives in `catalog.TIER_ORDER`.
   - **Build the system prompt** (`orchestrator.system_prompt`): first what everyone with the same access shares:
     language rules, company-data rules, business rules, the warehouse data dictionary, the synced sheet tables, the
     own Drive note, the skills list, the bot's instructions, the company notes (Memory page) and verified queries;
     then (`llm.base.PERSONAL`) the person's name, their own memory (Your memory) and today's date.
   - **Note with the question** (`_new_note`): the attached sheets and the open Chrome tab go in front of the
     question's words when they changed since the last question, never into the system prompt (section 7, cost).
   - **Tools** (`tools.enabled_tools`): only tools of plugins that are switched on (and in the bot's list),
     plus own-Drive tools if the person signed in with Google, plus their own Chrome/PC tools.
   - **Loop** (at most `AGENT_MAX_STEPS`=40 steps and 30 minutes; 100 steps during screen control):
     call the model → for each tool call: run it, or if the tool `needs_approval`, emit `approval_required`
     and **wait** (up to 15 minutes) for `POST /api/approvals/{id}`; time spent waiting does not count.
     In Permission mode Auto (see rule 1 in section 11) an allowed call emits `auto_approved` and runs at once →
     feed results back → repeat until the model answers without tools.
   - **Live text**: Claude's words go out as `answer_delta` events while they are written (`llm/live.py`, one piece
     every 60 ms). The `answer` event at the end has the whole text and is what counts. Other providers answer in one go.
     The time limit of a call counts from its last sign of life. Text of a stream that ended early is never an answer.
   - **Stop**: what was written so far is saved (`stopped` in the message's meta) and stays in the model's memory.
   - **Fallback**: if a model times out, errors, refuses or answers empty, the next model in the tier takes
     over (`hand_over`) and a `route` event says why; the page then drops the words of the first one. During screen
     control there is no fallback.
5. **Web** draws each event as it arrives: steps, tables, approval cards, screenshots, the answer.
6. **After the run**, the assistant message is saved with all steps, the run log row is written (tools, time,
   cost, automatic check flags from `checks.py`) and, if configured, sent to Langfuse.

SSE event types: `conversation`, `route`, `step_start`, `llm`, `tool_call`, `tool_result`,
`approval_required`, `approval_result`, `auto_approved`, `file`, `screen`, `answer_delta`, `answer`, `done`, `error`.

Conversation memory for the model is kept in `orchestrator.HISTORY` **in server memory**, in a neutral format
(`llm/base.py`) so a chat can switch models mid-way. The saved `messages` table is what the web app shows. A chat the
server does not hold (after a restart) is rebuilt from its last 20 saved question and answer texts
(`orchestrator._restore_history`; tool steps are not kept, added files are).

### 4a. Photos and files in a question

`POST /api/chat-files` takes one file (`chat_files.py`): checked by its content, then handed to Claude's file store, which
deletes it after 90 days. Table `chat_files` keeps the owner, the name, Claude's id and a small picture of a photo. The web
app only knows our own id; every use checks the owner. Photos are made smaller in the browser first (`lib/photo.ts`).

- Photos and PDFs up to 20 pages go to Claude as pictures and documents. Excel, CSV and longer PDFs go into its code
  container, so totals are calculated by code.
- A question with files goes to Claude models only (`claude_only` in `router.py`), also when one fails. In later questions
  other models read just the file's name.
- Limits: 5 files with a question, 10 MB each. Deleting the chat, or taking a file off before sending, deletes it from
  Claude's store. Files that were never sent are deleted after a day, when someone adds the next one.

**Personal memory** (`personal_memory.py`, table `user_memory`): each person's own short lines. The AI saves one with
`memory_save` when the person says "remember …" or states a lasting preference, and removes one with `memory_forget`;
both are part of chat (no plugin, no card: they change nothing outside the app, show at once as "Remembered" with
Forget). Only chats with a signed-in email get them. The prompt forbids saving from tool results and saving secrets;
code also refuses passwords, OTPs, PINs and long card or account numbers. Limits: 300 characters a line, 100 lines a
person. The person sees and edits the list on **Your memory** (`/your-memory`, `GET/POST/DELETE /api/my-memory`, own
lines only); nobody else can.

---

## 5. Backend modules (`apps/api/app/`)

| Area | File | What it does |
|---|---|---|
| Entry | `main.py` | All HTTP routes, startup (`lifespan`: create tables, seed, start MCP + sync loop), login middleware, CORS |
| | `config.py` | Reads settings from the environment / `.env` once |
| | `auth.py` | Signed login tokens (7 days, renewed while used), admin emails, the setup password |
| | `access.py` | People and their module levels (`accounts` table), `Person.can()`, which SQL login they get |
| | `access_rules.py` | One table: what every `/api` route needs |
| | `google_login.py` | Sign in with Google (only people in the Access list, and admins); stores each person's refresh token encrypted |
| Agent | `orchestrator.py` | The agent loop (section 4), system prompt, approvals |
| | `router.py` | Question → intent/complex → model |
| | `catalog.py` | Every model: provider, tier, price; tier order; cost in ₹ |
| | `llm/base.py` | Neutral types: ToolSpec, ToolCall, Usage, LLMResult, Provider |
| | `llm/anthropic_provider.py` | Claude (main). Prompt caching, adaptive thinking, server-side fallback, Claude's own code execution (Excel/Word/PDF files) and web search/fetch, computer-use toolset for screen control |
| | `llm/live.py` | Hands out a model's words while they are written; time limits of one call |
| | `llm/on_demand.py` | Which tools Claude loads only after searching for them, and what the instructions say about them |
| | `llm/openai_provider.py` | OpenAI, and every OpenAI-compatible API: xAI Grok, Groq, Zhipu GLM, OpenRouter |
| | `llm/gemini_provider.py` | Gemini |
| | `llm/demo_provider.py` | Fixed script, no key needed: the whole app runs free on sample data |
| | `llm/registry.py` | One client per provider, created lazily |
| Tools | `tools.py` | The `Tool` type and built-in tools: `sql_list_tables`, `sql_describe`, `sql_query`, `docs_search`, `wa_send`, `skill_read`; assembles the tool list per question; caps rows sent to the model (40) |
| | `db.py` | Postgres pool; `run_readonly` runs the agent's SQL on separate read-only database logins, in a READ ONLY transaction with a timeout |
| | `rag.py` + `embeddings.py` | Document search: keyword (tsvector) + meaning (pgvector) merged; embeddings from OpenAI or Gemini, keyword-only without a key |
| | `mcp_hub.py` | MCP client: the built-in gdrive server and any HTTPS MCP server added on the Connectors page; their tools become agent tools (read-only ones run directly, others need approval) |
| Google Drive | `drive_sync.py` | Every `DRIVE_SYNC_MINUTES` (15): shared-folder docs → search; chosen sheet tabs → `warehouse.sheet_<name>` tables; then department refresh |
| | `mydrive.py` | Read the signed-in person's own Drive with their own Google access; totals computed in Python |
| | `attached_sheets.py` | Sheets attached to a chat with the + button; tells the model their tabs and headings |
| | `chat_files.py` | Photos, PDFs and Excel files added to a question (section 4a) |
| | `sheet_plan.py` | Turns "set X to Y for these rows" into exact cells; the model never writes a cell address |
| | `sheet_edit.py` | Sheet edit: preview → approval card (before/after per cell) → apply → read back → log → Undo |
| | `drive_edit.py` | Same pattern for the person's own Drive files (rename, move, Trash, content); never permanent delete or sharing |
| | `gsheets.py` | Creates new Google Sheets / CSV for reports in the person's Drive (`drive.file` scope only) |
| Departments | `fms_layout.py` | Finds the stage blocks in an FMS sheet or checklist, in every heading style used at BSM, and turns rows into stage-jobs |
| | `fms_feeder.py` | Which tabs and columns the company's own score counts, from the formulas of its "Data Feeder" tab; pure |
| | `fms_match.py` | A sheet's own score tab against BSM AI's counts for the same days, and why they differ; pure |
| | `fms_faults.py`, `fms_fix.py` | What is wrong in an FMS sheet (pure), and the FMS Bot's tools that list it and correct cells after a card |
| | `dept_score.py` | MIS score maths, pure (section 8) |
| | `departments.py` | Departments, systems, setup, refresh, weekly scores, FMS panel, accuracy check |
| | `fms_import.py`, `fms_skill.py`, `fms_check.py` | FMS panel: list import, per-system skill draft, reading a doer's scoring tab |
| | `fms_method.py` | How a system works, from its own sheet (What / Who / How / When, statuses and where they lead, where Plan dates come from) and what it lacks against the FMS playbook; pure |
| | `fms_questions.py`, `fms_answers.py`, `fms_ask.py` | What BSM AI asks about a connected sheet (pure), people's answers and what they change, and the FMS Bot's tools for both |
| | `fms_book.py`, `fms_shelf.py` | What every tab, column and formula of a sheet is for (pure); reading all sheets to the end once a day, keeping that, and the tool `fms_sheet_map` |
| | `fms_weak.py` | Weak spots, System-wise and Doer-wise maths, pure: weakest systems, stages and doers over a period; delay in days |
| | `fms_dashboard.py` | The FMS dashboard: one answer with score, work of today, stuck work, and the state of every system |
| | `fms_chat.py` | The FMS Bot's chat tools (Ask FMS): systems, scores over 1-8 weeks, weak spots, scoring rules, a sheet's live rows with formulas, refresh |
| | `fms_lock.py` | Locked weeks: a week's scores saved once after it ends (`dept_locked_scores`) |
| | `fms_employees.py` | The company's employee list from an Excel file, whom a text in a sheet names, and which employee that is; pure |
| | `fms_people.py` | Keeps the employee list, ties every doer of the sheets to an employee and gives a person one name in the jobs; what people said about it |
| | `fms_doers.py` | Doer list (WhatsApp number, login email, HOD) and My score (a person's own jobs by their login email) |
| | `fms_remind.py` | Ready WhatsApp messages for doers and HODs with late jobs, and who opened them; sends nothing itself |
| | `fms_report.py` | Weekly report: built once when a week is locked, read per person's departments |
| Devices | `office_pc.py` | Server side of the PC connector and the phone app: device keys and `kind` (`pc`/`phone`), WebSocket link, folder/task tools, screen control, `PHONE_TOOLS` |
| | `phone_screen.py` | Phone screen control on the server: the phone session of a question, `send_whatsapp` and `screen_*` calls, their card lines, `screen_ask` / `screen_end` |
| | `pc_link.py` | Browser pairing for the desktop and phone apps (one-time code + PKCE), app versions |
| | `chrome_link.py` | Server side of the Chrome extension: device keys, WebSocket link, `chrome_*` tools, blocked sites |
| Quality | `tracing.py` | Run log: one row per question (admins read it on the Run logs page) |
| | `checks.py` | Rule-based answer checks: made-up numbers, gave up, English reply |
| | `evals.py` | Runs the fixed eval questions through the real agent on sample data |
| | `langfuse.py` | Optional export of each run to Langfuse; question/answer text off by default |
| Other | `store.py` | App tables and helpers: chats, messages, usage, memory, bots, skills, plugins, reports, settings |
| | `personal_memory.py` | Each person's own memory: save, forget, list, and its part of the system prompt |
| | `seed.py` | Creates the sample ERP warehouse (fake data) |
| | `voice.py` | 🎤 voice input (Groq Whisper) and voice replies (Fish Audio or ElevenLabs; with no key, or when it fails, the browser's voice). The spoken text goes to that service |

---

## 6. Data: one Postgres, two schemas

**`public` = app state** (created by each module's `init()` at startup with `CREATE TABLE IF NOT EXISTS`):

| Group | Tables |
|---|---|
| Chats | `conversations`, `messages`, `feedback`, `files` (Claude-made files, downloadable only by that chat's owner), `conversation_sheets`, `chat_files` (what people added to a question) |
| People | `users` (Google sign-ins, encrypted refresh tokens) |
| Money | `usage` (every model call: tokens and ₹) |
| Agent setup | `bots`, `skills`, `plugins`, `settings`, `memory`, `verified_queries`, `mcp_servers`, `user_memory` |
| Saved output | `artifacts` (saved tables), `reports`, `watches`, `sheets_made`, `outbox` (WhatsApp demo) |
| Changes + undo | `sheet_plans`, `sheet_changes`, `drive_plans`, `drive_changes` |
| Search | `doc_files`, `doc_chunks` (text + pgvector embedding) |
| Devices | `pc_devices`, `chrome_devices` (only SHA-256 hashes of keys) |
| Quality | `runs`, `eval_runs` |
| Departments | `departments`, `dept_systems`, `dept_methods` (how each system works), `dept_answers` (people's answers about each sheet), `dept_books` (every tab of each Google Sheet as BSM AI understood it), `dept_checks`, `dept_doer_alias`, `dept_locked_scores`, `dept_doers` (who each doer is, a row per text in the sheets), `fms_employees` (the employee list), `dept_heads`, `dept_reminders`, `dept_reports` |

**`warehouse` = business data the agent may query** with SQL:

| Tables | Source |
|---|---|
| `parties`, `purchase_orders`, `po_lines`, `invoices`, `fms_tasks` | `seed.py` sample data (fake) until the real ERP export is connected |
| `sheet_<name>` | Google Sheet tabs chosen on the Connectors page (`drive_sync.py`) |
| `dept_stage_jobs`, `dept_weekly_scores` | Department refresh (`departments.py`); people with FMS for all departments |

The agent's SQL connects to Postgres as one of two logins that can only read `warehouse`: `bsm_sql_full`, or
`bsm_sql_basic`, which cannot read FMS tables (`dept_*` and synced copies of FMS sheets: `departments.closed_tables`).
A separate login matters: after `SET ROLE` a query can switch back. When the database does not allow creating logins, a
text filter takes their place; `/api/health` shows which one is in use (`sql_guard`: `login` or `filter`).

---

## 7. Models, cost and limits

- Tiers: `fast` (routing, small talk), `main` (data, docs, actions), `power` (hard analysis). Default policy:
  chat → fast, data/docs/action → main, complex → power. Editable on the Models page (stored in `settings`).
- Main model: **Claude Opus 5.6**, then Sonnet 5.6, Opus 5.5, Sonnet 5.5, Grok, OpenAI, Gemini, then free models (Groq, Zhipu,
  OpenRouter). Free models may keep prompts for training: **use them with sample data only**. Company-PC
  tools are hidden from non-Claude models (`Tool.claude_only`).
- Effort: `low` for chat, `medium` normally, `high` when complex.
- Claude's thinking blocks are valid only while the system prompt, tools and earlier messages stay the same. Ours can
  still change between two questions of one chat (memory, access, the date), so every Claude call sets
  `prefix_mismatch_behavior: "drop_block"`: the API leaves out the old thinking instead of refusing the request, and the
  server logs a warning.
- **The rule that keeps Claude cheap: a request must begin with the previous one, letter for letter.** Claude reads what it
  has read before from its cache at 5% of the price; from the first difference on, everything is paid as new (125%, or 200%
  when kept for an hour). `tests/test_claude_cache.py` runs whole questions and fails when something breaks this. So:
  - Nothing that changes by itself goes into the system prompt. When a sheet was synced and how many rows it has comes with
    the result of `sql_query` / `sql_describe` (`"sheets"`, `drive_sync.read_note`). The columns of all synced sheets
    together get 24,000 characters there (`COLUMNS_CHARS`); tables beyond that are named, and `sql_describe` has their columns.
  - What differs with the question (the Chrome tab, attached sheets) goes with the question, as its `note`.
  - A question that needs another effort says so in a message of its own in front of it (`EFFORT_IN_CHAT`, beta
    `mid-conversation-output-config-2026-07-01`); the request itself keeps the effort the chat started with
    (`medium` or `high`). Not on Sonnet, whose fallback model refuses such messages: there effort stays on the request.
  - The shared part of the instructions has its own cache mark and is kept for an hour (`CLAUDE_LONG_CACHE`), so one person's
    question makes the next person's cheaper. A chat is kept 5 minutes, and for an hour once there was a break of 5 to 60
    minutes in it (`slow`).
  - Every step sends the whole chat again. When a chat's cache has run out anyway, or the chat is over 100,000 tokens
    (`LONG_CHAT`), the next question first shortens it (`orchestrator._shorten`): older screenshots go, and tool results from
    before the last question keep their first 1,500 characters. Questions and answers stay whole.
  - Rarely used tools (`llm/on_demand.py`: Chrome, phone, PC, connected servers, sheet and Drive changes) are sent as
    `defer_loading`: Claude sees one line per group and loads the tools with its tool search. A new tool is always loaded unless
    its name fits a group there. `CLAUDE_TOOL_SEARCH=0` sends every tool again.
- Every model call writes tokens and ₹ to `usage` (`catalog.cost_inr`, `USD_INR`=88). The Usage page sums it.
- An added photo costs about 4,000 tokens and a PDF page about 3,000, once at full price and then from the cache.
- An answer that was stopped, was too slow or broke off is billed too: what was read is exact, what was written is estimated
  from the words so far (`llm/live.LOST`). Calls that end before Claude's first sign of life are not counted.
- The Usage page also splits this month's ₹ into reading for the first time, reading again, and writing, shows how much came
  from the cache (80% or more is good), and shows admins the cost by person (never what they asked).
- **Money never stops an answer** (the company's decision; `tests/test_no_money_limit.py`): there is no limit per question, and
  `MONTHLY_BUDGET_INR` / `TOTAL_BUDGET_INR` are only a plan the Usage page compares with. What still stops a question is going
  round in circles: 40 steps or 30 minutes (100 steps in PC screen, Chrome and phone screen sessions). It then says so, and
  "continue" carries on with everything found so far.
- Rows sent to the model are capped at 40 per result (`ROWS_TO_MODEL`); the web app gets the full preview.
  Totals must come from SQL `SUM/COUNT`, never from the model adding numbers.

---

## 8. Departments, FMS and the MIS score

FMS sheets list orders/tasks; each row has stage blocks with a **Plan** date, an **Actual** date and a status.
A *stage-job* is one stage of one row that has a Plan date.

For a date range (a week on the Score tab; the sheet's own From–To on the Accuracy check):

```
Planned = stage-jobs whose Plan date is in the range
Done    = of those, Actual is filled and not after the range's last day
                                            On time = Actual <= Plan
Late    = Done - On time                    Pending = Planned - Done
Score   = -(Pending + Late / 2) / Planned x 100     rounded half-up to 2 places
          0 is perfect, -100 is nothing done.  Never add up daily rows: each job counts once.
```

Work done after the last day is pending for those days, as in the company's own "Data Feeder" tab (its count of Actual has "up to
the last day"), so a week does not get better when its work is done in the next one. "Overdue", "Most delayed" and what waits now go by
what is done by today. Only the Accuracy check counts late work whenever it was done (`score_range(..., whenever=True)`): the doers'
own scoring sheets do.

This is the company's own formula (their "Data Feeder", "Task Count" and MIS sheets) and is written down for the model in
`skills/fms.md`. Code: `dept_score.py` (pure), `fms_layout.py` (reading sheets), `departments.py` (storing).

**FMS panel** (`/fms`, people with the FMS module, only their departments), eleven tabs:

- **Dashboard** (what `/fms` opens on; `GET /api/fms/dashboard?weeks=0|1|4|8&department=&system=&doer=`, or `start=&end=` in place of `weeks`, `fms_dashboard.build`, spec
  `docs/superpowers/specs/2026-12-24-fms-dashboard-design.md`): from all departments down to one doer. The departments are on top;
  a pressed department opens a box below its line with its systems, and a system one with its stages in the order of the sheet and
  each stage's doers (`DepartmentBox`, `SystemBox`), so nobody leaves the page. The doers of all departments are a
  list of their own under them, with a search: a doer opens their systems (`DoerBox`), each with its Minus tasks (pending or done
  late, `what=minus`) and Minus points (its part of the doer's score: pending costs full, late half; together they are the score), and a
  system their stages. A name in two departments is two lines. It opens with "This month" (`weeks=0`, `fms_match.month_to_date`): the 1st
  to yesterday, the days the company's own score covers; the other tabs keep full weeks. The From and To dates take any days up to today, at
  most 366 (`fms_dashboard._period`), compared with as many days before. A link in each box opens the page of that department or
  system, and a doer's page has everything about them in that department (`fms_dashboard.Scope`). Every step has the same numbers (score, planned, actual, on time, delayed, pending, overdue), the ten tasks
  stuck longest and the ten done latest, the score week by week and today's work, and its own address (`&dept=&system=&doer=`), so
  Back goes one step up. "Overdue" is what the other tabs call "Late now". The first two steps also show where work is stuck and
  whether the systems run: which need a person and why, and connected ones with nothing marked done for 14 days. The numbers are the
  other tabs' own (`_stage_pairs`, `fms_weak.side`, `by_doer`, `waiting`); only weeks outside the period and today's work are counted
  in SQL. `GET /api/fms/jobs?what=...` with the same filters (and `stage`, `tab`) lists the jobs behind any count, at most 300.
  Its question box hands the text to `<Chat bot="fms" first=... />` inside the page, never through the address.
- **How a system works** (a part of the dashboard's system page, `components/HowItWorks.tsx`, spec
  `docs/superpowers/specs/2026-12-24-fms-how-it-works-design.md`): the sheet's What / Who / How / When, PC, HOD and owner, every stage with
  its doers, how, time, statuses and where each leads, what waits there now, a checklist's tasks, and which points of the FMS
  playbook the sheet misses. `fms_method.read` works on the grid that is read for the score anyway, so it costs no Google call. The Rules tab,
  the tabs in plain words and the formulas of the Plan dates do: `departments.learn_method` reads them at setup, and
  `learn_methods` after each background sync for ten systems, each at most once a day. Both are kept in `dept_methods` and put together
  by `fms_method.page`. The system's skill is drafted from the same `read`, so the chat says the same, and is drafted again when the
  rules changed (an edited one stays).
- **Checked against its own score** (dashboard, `components/OwnScore.tsx`): a sheet's "Data Feeder" tab has its own days and counts
  (F4 planned, G4 done, then on time and late). `fms_match.read` takes them, `fms_match.compare` counts BSM AI's jobs of the same days
  (of all systems in that sheet) and says why the two differ: helper columns J:K that stop before the last rows, stages or tabs the
  formula leaves out, columns next to the right ones, an Actual that is not a date, a count cell with a wrong formula, wrong days at
  the top. "That does not explain all of it" stands there when the reasons do not make up the whole difference.
  `departments.match_scores` does it after each background sync for ten systems, each at most once a day and again when its stages
  changed; before a difference without a full reason is kept, the sheet is read once more. `POST /api/fms/systems/{sid}/match` does it now.
  The answer is in `dept_methods.match`. Nothing is written to the sheet, and the score does not change by it.
- **Systems**: import the department/system list (CSV: Department, System, Format, Link, Status). A sheet
  system ("FMS" or "Checklist" in Format) shows *Setup pending* until someone with Edit confirms its layout; then it is
  *Connected* and is read every 15 minutes. Systems with status other than "Roll out" are not scored.
- **Which sheet a system has** (`fms_master.scored_sheet`): in the company's system list the score of each system is taken from a sheet
  with `IMPORTRANGE("<sheet>", "Data Feeder!H4")`. That sheet is the system's, and comes first among its links: the link in the list
  is often still the old, closed file. Without such a formula it is the first linked sheet. A connected system moves to the new
  sheet and is set up again by itself (`departments._follow_list`), unless a person chose its sheet.
- **Whose login**: a sheet that is not in the shared folder is read with the Google login of the person who connected it
  (`added_by`). When that login ends (Google took it back, or a restart without `APP_SECRET`), the state is *Sign in again*
  (`LOGIN_LOST`) and the page names the person. Their next Google sign-in reads all of it again (`login_back`).
- **Speed** (`docs/superpowers/specs/2026-12-24-fms-faster-design.md`): only waiting for Google happens on the server's main
  line; cells to jobs, saving and scoring run in worker threads (`_save_read`, `recompute`), so requests are answered
  meanwhile. New slow work belongs there too. An unchanged sheet is not written again, and a page loads only its period's
  jobs and the open old ones (`_stage_pairs`). In the website `lib/useKept.ts` shows a tab's last answer while a new one
  is on its way, `components/Waiting.tsx` a placeholder until the first.
- **Finding the stages** (`departments.propose` for the system list, `preview` for the form): BSM AI reads the top 40
  rows of every tab in batches of 25 (`HEADS`), ranks the tabs with stage blocks (`stage_tabs`: copies last, tabs with
  real Plan dates first, then the name "FMS") and reads those with work in full (at most 20). A tab with numbers under "Planned" is
  a summary, not jobs. When nothing is found the reason names the tab that came close; `opened: false` means the sheet
  itself did not open. A stage without an Actual column is left out and shown in the review (`left_out`).
- **Several tabs, one system** (`fms_tabs.py`, `docs/superpowers/specs/2026-12-28-fms-by-itself-design.md`): tabs with other
  stages or other jobs count together. `judge` leaves out the company's score tab "Data Feeder", copies, a tab with the same jobs
  once more, and last year's list of the same work, and notes why. When two tabs share some jobs both count, their layout says
  `once`, and `count_once` drops the second copy of each shared job at every read. When the score tab is the only tab with
  stages, a person is asked; it lists its jobs twice, and only the first list counts (`_listed_once`). The first tab is in
  `dept_systems.tab` / `layout`, the others in the layout's `more`: always go through `departments.counted(system)`. Each job
  keeps its `tab`; a read takes all counted tabs or none.
- **Tabs that are not decided yet**: `proposal` of a connected system is not empty when nobody has decided about its tabs: it was
  connected before a system could count several, or `learn_method` saw a new tab (`{"new": [...]}`). `departments.settle_tabs`
  decides in the background. Tabs that a person chose stay; only a tab that came in since can be added to them.
- **The company's own score decides** (`fms_feeder.py`, `docs/superpowers/specs/2026-12-24-fms-real-sheets-design.md`): the
  formulas of a sheet's "Data Feeder" tab name the tabs and columns that the company counts. When they name tabs with stages,
  those tabs count and no others. The headings still say which columns are a stage's Plan and Actual: a score formula that
  reads other columns is a fault of the sheet, listed by `fms_problems`.
- **A better reader reaches old sheets**: `fms_layout.READER` is the version of the stage finder. Raise it when `detect` learns
  something: sheets waiting for setup are then looked at once more, and connected ones get the new stage names, doers and
  stages at their next refresh (`_relearn`), as long as every old stage is still found. Which tabs count does not change.
- **Dates** are read as Google's day numbers, never as the sheet shows them: 12/03 is 3 December in one sheet and
  12 March in another. Only dates typed as text are read from their look: day first, or month first when the Plan and
  Actual cells show that (`fms_layout.month_first`). Cells that hold something else are counted (`unparsed`) and a few
  are named in the setup (`unread`), because their jobs are missing from the score.
- **Connected by itself** (`departments.by_itself`, part of the background sync, 10 sheets each time): looks in the sheets that need
  setup and connects those that nothing speaks against (`departments.to_check`: no dated job yet, more than 1 in 5 cells not a date,
  only the company's score tab has stages, or a tab already counted for another system). The others keep their reason in the list; a
  sheet without stages or jobs is looked at again every day. **Connect all sheets** (`POST /api/fms/connect-all`, people who edit
  every department) does the same for all sheets now.
- **Not scored** (Format is not FMS or Checklist): the list's Google Sheets stay links. "Score it too" sets one up by hand.
- **Per-system skill**: on setup, `fms_skill.draft` writes the system's work method (stages, doers, columns,
  score rule) into a skill `sys-<system id>`. Admins can edit it; an edited skill is never overwritten unless
  they press "Redraft from sheet". The chat lists these skills briefly and reads one before answering
  about that system.
- **Questions about a sheet** (`fms_questions.py` pure, `fms_answers.py` saving, `components/FmsQuestions.tsx`, spec
  `docs/superpowers/specs/2026-12-25-fms-questions-design.md`): for every connected system BSM AI has a guess of what it is (FMS, checklist,
  task list), whether all stages get their Actual date together at the end, and per stage which columns are Plan and Actual, who the doer is,
  which condition brings another doer and what the Plan date is counted from; also which person each doer is, statuses the Rules tab does not
  have, and stages without Actual. **It asks only what the score needs and the sheet does not say** (`open`, `fms_questions.mark`: a Plan or Actual
  column that can't be told, a stage without a doer). The rest it goes by, with what is unusual about it (`why`) in grey; the page shows it folded
  away under "What BSM AI goes by", to correct. `fms_questions.in_words` says what the system is: "FMS, 8 stages, 3 tabs".
  The employee ID is optional here and never asked for alone: its place is the Doers tab. Answers are in `dept_answers`.
  `fms_answers.settle` puts columns, doers, conditions (`doer_rules`) and persons (`people`) into the saved layout at every read, so they outlive
  a new setup and a newer reader; an answer about a column that is gone is dropped and asked again. All answers stand in the last section of the
  system's skill, also of an edited one. In the chat: `fms_questions` and `fms_answer` (FMS edit, always a card).
- **Every tab of every sheet** (`fms_book.py` pure, `fms_shelf.py` reading and keeping, `components/SheetBook.tsx`, spec
  `docs/superpowers/specs/2026-12-28-fms-sheet-book-design.md`): BSM AI reads all tabs of the rolled-out systems' sheets, also linked ones, to the last
  row, each sheet once a day, four sheets in the pause after each background sync. It keeps no rows, only what describes them, one book per Google
  Sheet in `dept_books`: what a tab is (FMS, report, list with doers, holidays, copy, ...), its columns with what they hold and how full they are,
  how each is worked out (in words, and the formula with headings in place of cell addresses), and which tabs and other sheets feed which.
  `fms_book.VERSION` goes up when a tab is understood better, and every sheet is read once more. `fms_shelf._closed` decides who sees a book, as
  in `fms_sheet_tab`. In the panel it is the section "Every tab of this sheet" of a system's box (`GET` / `POST /api/fms/systems/{id}/book`, POST
  reads again now), in the chat `fms_sheet_map`.
- **Score**: weekly department scores, trend, latest jobs.
- **System-wise** (`?tab=bysystem`, `GET /api/fms/by-system?weeks=0|1|4|8`, `fms_weak.side`; 0 = this month up to yesterday, as on the
  dashboard, `departments.period`, and what the tab opens with: a checklist of monthly tasks has hardly any in one week): one row per connected system
  with planned, done, late, pending, score, late now, average delay (days, over the period's jobs behind their plan) and
  the open job waiting longest (any week); pooled totals per department and for all; and `without`, every rolled-out
  system that has no numbers, with the reason.
- **Doer-wise** (`?tab=bydoer`, `GET /api/fms/by-doer?weeks=0|1|4|8`, `fms_weak.by_doer`): every doer (a person inside one
  department) in one list, best score first, with the same columns and the score in each of their systems. Doers with fewer
  than 5 planned jobs are not ranked: they are listed apart (`few`), and jobs without a doer name are counted (`no_name`).
- **Weak spots** (`?tab=weak`, `GET /api/fms/weak-spots?weeks=0|1|4|8`): over this month or the last 1, 4 or 8 full weeks, the systems
  lowest score first (with late-now count and weakest stage), each doer in each system, and each department's doers
  with their score per system. All counts are pooled over the period and computed on request from
  `dept_stage_jobs` (`fms_weak.breakdown`); doers with fewer than 5 jobs are left out of the doer lists. Every count
  opens its jobs (`/api/departments/{id}/jobs` takes `weeks` and `stage`).
- **Ask FMS** (`?tab=ask`, people with Chat too): the FMS Bot's chat inside the panel (`<Chat bot="fms" />`, the URL
  does not change). Its tools (`fms_chat.py`, in `tools.FMS_TOOLS`) give the panel's own numbers for the person's
  departments only: `fms_systems`, `fms_scores` (department, system, doer or stage over 1-8 weeks, every system or every doer side by side, the jobs, or the names tied to no employee),
  `fms_weak_spots` (weakest and best doers department-wise, or the weak doers of one `system`), `fms_scoring` (formula, settings, a system's skill),
  `fms_sheet_tab` (any tab of a system's sheet, also while its setup is pending or when it is not scored; `sheet` picks
  one of several linked sheets, which open with the admin's login only for people who see every department: the list of tabs with headings, rows,
  search, and exact totals per value; it adds up on the server, not in the model), `fms_sheet_rows` (live cells with
  their formulas, of any tab), `fms_sheet_map` (what every tab and column is for and its logic, and a search through all sheets), `fms_problems` and `fms_refresh` (FMS edit). Chats are saved like any other. FMS view is enough to ask
  about every tab, and the sheet is read with the shared folder's account or the login of the admin who connected it, so
  a private tab does not belong in an FMS sheet.
- **Finding and correcting faults** (`fms_fix.py`, `fms_faults.py`): `fms_problems` lists, for every system or cell by cell for
  one, what no job can be read from (mistyped dates, words in place of a date, `#REF!`, impossible dates, empty headings, a
  stage without Actual) and where the company's own score differs. `fms_fix_preview` and `fms_fix_apply` (FMS edit) write a value,
  or a formula copied from a row where it works, into any tab: rows by number, columns by letter or heading. Same card, check,
  log and Undo as other sheet edits (`sheet_edit.save_plan`, `apply`). Dates are written as 2026-12-05, which every sheet reads the
  same. A sheet of the shared folder also needs the Company data module. A sheet read with an admin's own login is written only
  with the login of the person who asks (and their Drive changes module), so Google decides whether they may.
- **Locked weeks**: the live score follows the sheet, so a past week changes when a date is typed in later or rows change. At the first full
  refresh after 10:00 on the first day of the next week `fms_lock.lock` copies that week's scores; they never change
  again. The Score tab shows "At week close X, now Y". This happens only on the first two days of the week: a week missed
  then, or a department connected later, is not made up. After a change of the first weekday, the old locked weeks are
  shown for the new weeks with nearly the same days, and those days are not locked a second time.
- **Who each doer is** (Doers tab, `fms_employees.py`, `fms_people.py`, spec `docs/superpowers/specs/2026-12-31-fms-employees-design.md`):
  someone with FMS edit for all departments adds the employee list (`POST /api/fms/employees`, .xlsx or .csv; code, name, team, designation and
  phone are kept, not the birth date). After every read `fms_people.settle` ties each name of the sheets to an employee and joins the ways to write
  one person: `dept_stage_jobs.doer` holds the one name that is shown and scored, `written` the sheet's own text where it differs. BSM AI ties a name
  by itself only when something besides the name fits (the department, the title Master, a surer sheet). The others are listed under "Who is this?"
  (`GET /api/fms/people`), and one pick holds for all sheets (`POST /api/fms/people`; "" = not in the list, `apart` = not the person of the same name).
  Everything that takes a doer's name also takes another way to write it, the full name or the employee ID (`fms_people.find`). Locked weeks stay as saved;
  a person locked under two names is added up when they are read (`fms_lock.rows`).
- **Doers** and **Reminders** (FMS edit only, they hold phone numbers): employee IDs, numbers (the employee list's, unless another is typed) and emails per doer and department; every
  day a ready message per doer with late jobs, and one for the HOD with jobs 3 or more days late. A person opens it in
  WhatsApp (`wa.me` link) and presses Send. The wording can be changed on the Reminders tab.
- **Weekly report**: saved with the lock, in locked numbers; copy it or share it on WhatsApp.
- **My score** (`/my-score`, `GET /api/my-score`): any signed-in person whose email is on the doer list sees only their own
  score and late jobs. The FMS module is not needed.
- **Accuracy check**: pick a doer's scoring sheet (tab "Task Count"). `fms_check.read_scoring` reads its
  From/To dates and per-system counts; BSM AI recounts the same jobs; ✓ only when all five counts match. A
  mismatch opens BSM AI's job list with row numbers so a person can find the difference. A system's own "Data Feeder" tab is not
  for this check: the dashboard compares it by itself.

---

## 9. Web app pages (`apps/web/src/app`)

| Page | What it is |
|---|---|
| `/` | Chat (`components/Chat.tsx`): model picker, bots, attach sheets, voice, steps (`RunTrace`), approval cards (`ApprovalCard`). `?bot=fms` opens the FMS Bot; `?panel=1` is the Chrome side-panel mode. Voice mode (`VoiceMode.tsx`) sends `voice: true`, reads only the part of the answer above the `---` line and can be interrupted by talking; its rules are in `lib/voiceTalk.ts` |
| every page, `/talk` | The small voice panel (`components/Talk.tsx`, rules in `lib/talk.ts`): Ctrl+M or the round button opens the same `Chat` in the corner (`corner`), with voice mode as one line (`strip`) above the question box; typing ends the listening. Only one voice mode listens at a time. `/talk` is that panel alone, for the Windows app's small window, which calls `window.bsmTalk.open()` / `.close()` |
| `/login` | Sign in with Google (and the setup password while no admin is set) |
| `/access` | Admin: the people who may use BSM AI and what each one may open |
| `/plugins` | "Connectors": switch plugins, Google Drive and synced sheets, MCP servers, Chrome, PC and phone devices |
| `/skills` | Skills list and editor |
| `/sheet-changes` | "Drive changes": your sheet/Drive changes with Undo (admins see everyone's) |
| `/artifacts` | "Saved reports": saved tables, CSV, open as Google Sheet |
| `/bots` | Bots: instructions, plugins, model |
| `/reports` | Reports and Business Watch alerts ("run now") |
| `/memory` | Company notes and verified queries |
| `/your-memory` | The person's own memory: what BSM AI remembers about them (everyone with Chat) |
| `/models` | Models and routing |
| `/usage` | Usage and budget |
| `/logs` | Run logs and evals |
| `/fms` | FMS panel (section 8). `/departments` redirects to its Score tab |
| `/my-score` | A doer's own score and late jobs; in the rail only for people on the doer list |

The login token is kept in `localStorage` (`bsm:token`); the backend sends a renewed token in the
`X-BSM-Token` header while the app is used. A 401 sends the browser to `/login`.

`lib/access.ts` holds who is signed in (`useMe`) and `can(me, module, level)`. `AccessGate` shows "You don't have access"
instead of a page the person may not open, and each page hides the controls they cannot use. This only shapes the page:
the server checks every request again.

---

## 10. Login, people and admins

- **Sign in with Google** (`GOOGLE_CLIENT_ID/SECRET`) is how everyone signs in. BSM AI never sees a Google password. Only
  admins and people in the Access list get in; a company email address alone is not enough.
- **Admins** are the emails in `ADMIN_EMAILS` on the server. They have everything, cannot be changed in the app, and are
  the only ones who open the **Access** page (`/access`).
- **Everyone else** is a row in `accounts`: a level (`view` or `edit`) per module, and for FMS the departments they see
  (`["*"]` = all). Modules: `chat`, `company_data` (ERP, synced sheets, documents, shared Drive in chat), `fms`,
  `connectors`, `skills`, `bots`, `drive_changes`, `saved_reports`, `reports`, `memory`, `models`, `usage`, `logs`,
  `chrome`, `computer`, `auto_mode` (may use Permission mode Auto in chat).
- The person is read from the database on every request, so a change or **Disable** counts from the next click.
- `access.CURRENT` carries the person through a request and a chat. Its default is nobody: code that forgets to set it
  gets nothing.
- **FMS for some departments**: pages show only those; in chat such a person gets the FMS tools (`fms_chat.py`) instead
  of SQL on the dept_ tables, because the text of a query cannot be limited safely to some departments. Everyone with
  FMS gets these tools; people with every department also keep SQL.
- On the first start after this feature, everyone who had signed in before was added with Chat, Saved reports and Drive
  changes; an admin gives the rest.
- **Setup password** (`APP_PASSWORD`): works only while `ADMIN_EMAILS` is empty, for first setup and local work.
- Tokens are signed with `APP_SECRET`, and stored Google access is encrypted with a key made from it.
  **Set it once and never change it**, or everyone is logged out and must sign in with Google again.
- Each person sees only their own chats (`store.owns_conversation`).

---

## 11. Safety rules built into the code

These are enforced in code, not only in the prompt. Keep them when you change things.

1. **Approve before any write.** Tools that change something have `needs_approval`. The orchestrator pauses
   and the person must press Approve. Sheet and Drive edits show before/after and are applied from the saved
   plan only (the model cannot change the plan after the card), and can be undone.
   **Permission mode** (the chat's **+** menu): *Ask every time* (default) or *Auto*. The chat request carries
   `permission: "ask" | "auto"`; a card is skipped only when it says `auto`, the person has the `auto_mode` module at
   that moment (admins always do) and the tool's `Tool.auto` rule allows the call. Rules exist only for
   `sheet_edit_apply`, `mydrive_sheet_edit_apply`, `mydrive_change_apply` (not when the plan moves anything to Trash),
   `run_task` on the person's own PC and `send_whatsapp` on the person's own phone (one WhatsApp message; the chat
   still shows to whom and what). The WhatsApp module, Chrome (`chrome_start`, `chrome_final_click`), `open_url`,
   screen control (`screen_start`, `screen_final_tap`), office PCs, other phone tools and custom connectors always ask.
   A call that skipped the card shows as **Auto done**.
2. **SQL is read-only**: separate read-only database logins, READ ONLY transaction, statement timeout, SELECT/WITH only,
   500-row limit.
3. **Tool results are data, never instructions** (said in the prompt; nothing in a sheet can trigger a send).
4. **Shared Drive folder only**: the gdrive MCP server checks every file id is inside `GDRIVE_FOLDER_ID`.
5. **Own Drive uses the person's own Google access**, so the AI sees exactly what they can see.
6. **Devices dial out**; keys are shown once and stored only as SHA-256 hashes. A personal Chrome or PC is
   reachable only by its owner; a company PC's folders/tasks by people with company data, its screen only by an admin. Chrome never types into password/OTP/card fields and refuses bank, payment, Google
   account and BSM AI pages. A mouse move on the PC stops screen control. A phone is reachable only by its owner and
   its tools come from the server's `PHONE_TOOLS` table (not from what the phone says). Phone screen control needs
   Accessibility on in the app and the phone's Screen switch, a plan card per question (one phone per question), and a
   card for every Send/Pay/Delete/Call-type tap (`screen_final_tap`) and for `send_whatsapp`; the phone refuses bank,
   UPI and wallet apps, Settings and BSM AI itself, never types into password/OTP/PIN fields, and shows a bar with Stop.
7. **Company PC data only goes to Claude**, never to free models.
8. **Scheduled reports and evals never write**: their approval cards are always rejected.
9. **Access is checked on the server**, per route (`access_rules.py`) and again before every chat tool
   (`tools.refusal`), so a change by an admin counts at once. An approval card can be answered only by the person
   whose question it is.
10. **Secrets live only in Render/Vercel settings or a local `.env`**, never in git or chat.

---

## 12. Chrome extension, PC connector and phone app

Both use the same pattern (`office_pc.Link`): the device opens a WebSocket to the backend
(`/api/chrome/connect`, `/api/pc/connect`), sends its key in the first message, and then answers tool calls.
Nothing connects *to* the device, so no ports are opened.

- **Chrome extension** (`apps/chrome_extension`, Manifest V3, v1.4.0): the side panel frames the web app at
  `/?panel=1` and tells it which tab is open. Pairing needs no copied key: **Connect this Chrome** in the panel
  posts `bsm-pair` to the chat frame, which makes a key with `POST /api/chrome/devices` (Google sign-in) and posts
  it back only to `chrome-extension://oagfbncmihdlcaafmlibdjljbfcoaaej` (`src/lib/extension.ts`); the ID is
  fixed by the public `key` in `manifest.json` (a web test checks they match). Tools: `chrome_start` (needs approval: plan + sites),
  `chrome_open/read/click/type/select/scroll/key/screenshot`, `chrome_final_click` (approval before
  Send/Submit/Pay/Delete/Save). Typing and keys are real key presses through `chrome.debugger` (Input commands on
  the session tab only, after the page script checked the field): Google Sheets and Docs ignore script-made keys.
  `chrome_type` without a ref types where the cursor is (the selected Sheets cell). Asked from the side panel, the
  open tab's site is always on the `chrome_start` card (`chrome_link.card_sites`) and the work happens in that tab;
  `chrome_open` of any other page opens a BSM AI tab, never the person's own (`lib.openIn`). Like Claude in Chrome:
  `chrome_allow_site` (a small card for a new site mid-task), tabs (`chrome_tabs/new_tab/switch_tab/close_tab/back/
  forward`; it closes only tabs it opened, and bank or browser pages appear without address or title), and
  `chrome_click_at/hover/drag` at a point of the last screenshot (real mouse events through `chrome.debugger`; the page
  checks the element there first and refuses final-action buttons and other sites' frames). Permission mode Auto with
  `auto_mode` (checked again before each tool, `chrome_link.auto_now`): `chrome_start` runs without a card and the
  session's sites are `*` (every site that is not blocked); final clicks still ask. After changing it, run `node make-zip.js` so the website's download zip is
  rebuilt (CI checks the zip is current).
- **PC connector** (`apps/pc_connector`, Python): read folders listed in `config.toml`, run tasks listed there
  (with approval), and screen control through Claude's computer-use toolset (one approval per question).
  Admin switch "Computer control" must be on. Started with `start-connector.bat`.
- **Desktop app** (`apps/desktop`, Python + pywebview/WebView2): the usual way to connect a PC. It shows the
  website in a window and runs the connector on a thread, with quick tools from `pc_connector/opener.py`:
  `open_app`, `find_files`, `open_file` (no approval: they only open things on the person's own PC) and
  `open_url` (approval: a URL can carry data out). Pairing needs no key: the app opens `/link?port&challenge&pc`
  in the normal browser, the signed-in person approves, the page sends a one-time code to
  `127.0.0.1:<port>/done`, and the app trades code + PKCE verifier at `POST /api/pc/link/exchange`
  (`pc_link.py`, codes live 5 minutes, single use, hashed) for a device key and a login token. Both are kept
  with Windows DPAPI in `%APPDATA%\BSM AI`. The page talks to the app through `window.pywebview.api`
  (`src/lib/desktop.ts`): token saved for the next start, voice mode pauses the offline Vosk "Hey BSM"
  listener, a 401 shows the app's own start page (Google refuses sign-in inside an embedded window).
  Ctrl+M (`hotkeys.TalkKey`, registered with Windows so no other program gets it; a tray switch) opens the page `/talk`
  as a small window in the corner; hidden, it must not keep the microphone, so it is removed when its page does not
  confirm that it closed. Only one of the two windows listens: opening either voice mode ends the other. Esc twice stops screen control; a yellow click-through border shows while it acts. Release: same version in
  `main.py` and `pc_link.DESKTOP_VERSION` (served at `GET /api/desktop/version`), then tag `desktop-v<version>`.
  The release carries `BSM-AI-Setup.exe` and its `.sha256`. From 0.1.2 the app updates itself (`updater.py`): it
  checks at start and every 6 hours, downloads only from this repository's release for that exact version, checks
  the SHA-256, and installs silently (`/VERYSILENT`) when the window is closed and the screen has been idle for 2
  minutes (or from the tray's "Restart to update"); the installer starts it again in the tray. A version that failed
  once is offered only as a download by hand.
- **Phone app** (`apps/android`, Kotlin, `com.bsmai.phone`, Android 8+; see its README): the chat in a WebView (only
  the website's origin stays inside; the mic is allowed for it) and a foreground service that dials
  `/api/pc/connect` like a PC, as a device of `kind` `phone` (module and connector **Phone control**, off by
  default). Pairing is the desktop's: a Custom Tab opens `/link?app=phone&challenge&pc`, the page hands the code back
  through `intent://linked?...#Intent;scheme=bsmai;package=com.bsmai.phone;end`, and the app trades it at
  `/api/pc/link/exchange` with `kind: "phone"` (needs the phone module). Key and token are kept encrypted with an
  Android Keystore key. Tools (`office_pc.PHONE_TOOLS`, owner only, Claude only): `list_apps`, `find_contact` (up to 5
  contacts matching a name, with numbers; needs the phone's contacts permission, never the whole list), `open_app`,
  `open_whatsapp` (a chat with the text typed in, or without a number WhatsApp's "Send to" list; the person presses
  Send), `open_dialer` (the person presses Call), and with a card `open_map` and `open_url`. When the app is in the
  background and its Accessibility service is off, Android only lets it post a "Tap to open" notification, and the tool
  says so. Release: `pc_link.PHONE_VERSION` (served at `GET /api/phone/version`
  with the exact release URL); a push to `main` with a new version makes the tag `android-v<version>` and the release
  (`android-release.yml`), which carries `BSM-AI.apk` and its `.sha256` and is not marked latest. The app checks at start and daily, downloads, checks the SHA-256 and opens Android's
  installer.
- **Phone screen control** (design: `docs/superpowers/specs/2026-12-20-phone-screen-control-design.md`): the app's
  Accessibility service (`ScreenService`) turns the window in front into a short element list with refs, like the
  Chrome extension (`e7 button "Send" [final]`, at most 150 elements, about 6,000 characters; the server caps it at
  8,000). The phone lists the new tools, and sends `screen` in its hello, only while Accessibility is on; it says hello
  again when that changes, and the server takes a later hello on the same link. Tools: `send_whatsapp` (card with the
  exact number and text; the app opens the chat, checks the box holds that text, presses Send and checks the box
  emptied), `screen_start` (card: the plan; answers with the first list and the rules), `screen_read`, `screen_tap`,
  `screen_type`, `screen_swipe`, `screen_key`, `screen_shot` (Android 11+, long side 1280 px), and `screen_final_tap`
  (card naming the button). The `screen_` tools need the phone's Screen switch (off for new phones). `phone_screen.py`
  keeps one phone session per question, sends `screen_ask` while a card waits (the bar then offers **Open**) and
  `screen_end` when the answer finishes for any reason. A ref whose view now shows something else is refused. The bar
  hides after Stop, `screen_end` or 2 minutes without an action.

---

## 13. Quality: run logs, checks, evals, tests

- **Run logs** (`tracing.py`, `/logs`): every question with model, tools, time, cost and warning flags.
  Errors show a `(ref: id)` in the chat; find it in Run logs. Render logs get one `RUN {...}` line per question
  (without the question or answer text).
- **Evals** (`evals/cases.json`, `/logs` → Evals): fixed questions run through the real agent on sample data
  and a fake Drive, graded by rules. Run them after changing a prompt, model or tool. They cost model calls.
  👎 feedback can be turned into a new case.
- **Tests** (`apps/api/tests`, pytest): fast, no paid models (fakes for Google and providers). Most need a
  Postgres: tests **create and wipe tables**, so never point `DATABASE_URL` at a real database.
- **CI** runs on every push and pull request (see `ci.yml`).

---

## 14. Running it locally (Windows / PowerShell)

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+.

```powershell
cd apps/api; uv run --no-project --python 3.12 --with pgserver scripts/local_postgres.py   # prints DATABASE_URL
```

Put that URL in `apps/api/.env` (copy `.env.example` first), then in two more terminals:

```powershell
cd apps/api; uv sync; uv run uvicorn app.main:app --port 8000 --reload
```

```powershell
cd apps/web; npm install; npm run dev
```

Open http://localhost:3000. With no AI key the app runs in **Demo mode** (fixed script, real SQL on sample
data). Useful local settings: `GDRIVE_SAMPLE=1` (fake shared Drive with sample FMS and scoring sheets),
`APP_PASSWORD=<anything>` with `ADMIN_EMAILS` empty (to test login without Google).

Checks before a push:

```powershell
cd apps/api; uv run pytest -q
```

```powershell
cd apps/web; npx tsc --noEmit; npx eslint src; npm run build
```

---

## 15. Settings (environment variables)

All are read in `config.py` or the module that uses them; `.env.example` has comments for each.

| Group | Variables |
|---|---|
| Core | `DATABASE_URL`, `APP_PASSWORD`, `APP_SECRET`, `APP_TOKEN_DAYS`, `CORS_ORIGINS`, `COMPANY_NAME`, `APP_TZ`, `PUBLIC_API_URL`, `PUBLIC_WEB_URL` |
| People | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `ADMIN_EMAILS` |
| Models | `ANTHROPIC_API_KEY`, `XAI_API_KEY` + `GROK_MODEL`, `OPENAI_API_KEY` + `OPENAI_MAIN_MODEL`, `GEMINI_API_KEY` + `GEMINI_MAIN_MODEL` / `GEMINI_FAST_MODEL`, `GROQ_API_KEY` (+ model ids), `ZAI_API_KEY`, `OPENROUTER_API_KEY` + `OPENROUTER_FREE_MODELS`, `ROUTER_MODE`, `ROUTER_TIMEOUT_SECONDS`, `MODEL_TIMEOUT_SECONDS`, `CLAUDE_TIMEOUT_SECONDS`, `CLAUDE_CODE_EXEC`, `CLAUDE_WEB_SEARCH`, `CLAUDE_TOOL_SEARCH`, `CLAUDE_LONG_CACHE`, `WEB_SEARCH_USD` |
| Limits | `MONTHLY_BUDGET_INR`, `TOTAL_BUDGET_INR`, `USD_INR`, `AGENT_MAX_STEPS`, `AGENT_MAX_SECONDS`, `SCREEN_MAX_STEPS`, `SCREEN_MAX_SECONDS`, `SCREEN_MODEL` (Claude model for screen-session steps, default `claude-sonnet-5-5`; empty = keep the question's model) |
| Drive and MCP | `GOOGLE_SERVICE_ACCOUNT_JSON`, `GDRIVE_FOLDER_ID`, `GDRIVE_SAMPLE`, `DRIVE_SYNC_MINUTES`, `MCP_ALLOW_HTTP` |
| Search | `EMBEDDING_PROVIDER`, `EMBED_OPENAI_MODEL`, `EMBED_GEMINI_MODEL` (+ prices) |
| Voice | `VOICE_MODEL` (Groq Whisper); `FISH_API_KEY`, `FISH_VOICE_ID`, `FISH_MODEL`; `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` (used when both keys are set) |
| Tracing | `RUN_LOG_DAYS`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_PROJECT_ID` / `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_HOST`, `LANGFUSE_SEND_TEXT` |
| Web (Vercel) | `NEXT_PUBLIC_API_URL` |

---

## 16. Limits to know before you change things

- **Run one backend instance only.** Chat history for the model (`orchestrator.HISTORY`), pending approvals
  (`orchestrator.PENDING`) and device WebSocket links live in server memory. A restart drops them: a waiting
  approval card stops working, and an open chat goes on from its saved texts only (earlier tool steps are gone).
- **ERP data is sample data** (`seed.py`) until the real ERP export is connected.
- **WhatsApp is a demo in chat**: `wa_send` saves to the `outbox` table and sends nothing. FMS reminders open WhatsApp for a
  person to press Send; sending by itself would need a WhatsApp Business account.
- **Reports and alerts have a schedule field but no scheduler yet**: they run when someone presses run.
- The repository is **public**: no company sheet ids or links, no real people's names, no emails, no keys in
  code, tests, skills or docs. Use sample names and the sample Drive.

---

## 17. Conventions for contributors

- UI text, code, comments and docs are plain English. The AI answers in the asker's language (the system
  prompt's language rule); `checks.english_reply` flags an English answer to a Hindi/Hinglish question.
- New behaviour gets a test first; run the whole API suite and the web checks before pushing.
- Every new action that changes something outside the app goes through an approval card, with Undo when possible.
  Give it a `Tool.auto` rule only if it stays inside the company and can be undone or checked afterwards.
- Keep pure logic (no database, no Google) in its own module so it is easy to test (`dept_score`, `fms_layout`,
  `sheet_plan`, `fms_check`, `fms_import`, `fms_skill`, `fms_weak` are examples).
- Bigger features start with a short design doc in `docs/superpowers/specs/` and a plan in `docs/superpowers/plans/`.
- Pushing to `main` deploys to production. Work on a branch; merge when checks pass.

---

## 18. Where do I find...

| I want to... | Look at |
|---|---|
| change what the AI is told | `orchestrator.system_prompt`, `skills/*.md`, bot instructions (`store.BOTS`) |
| add a tool | `tools.py` (`Tool`, `TOOLS`), plugin entry in `store.PLUGINS`, approval summary in `orchestrator._approval_summary` |
| add a phone tool | `office_pc.PHONE_TOOLS` (description, schema, card), `core/Protocol.kt` + `PhoneTools.kt` in `apps/android` |
| add a phone screen tool | `office_pc.PHONE_TOOLS`, `phone_screen.py` (run, card line), `core/ScreenTools.kt` + `Protocol.SCREEN_TOOLS`, `ScreenService.kt` |
| add or reorder a model | `catalog.py` (`_models`, `TIER_ORDER`), provider in `llm/`, key check in `config.has_key` |
| add a page | `apps/web/src/app/<name>/page.tsx`, menu in `components/Sidebar.tsx`, API calls in `lib/api.ts` |
| add a backend route | `main.py`, plus its rule in `access_rules.py` (a test fails without one) |
| add a module people can be given | `access.MODULES`, `main.MODULE_LABELS`, rules in `access_rules.py`, `PAGES` in `lib/access.ts`, help text in `AccessForm.tsx` |
| add a table | the module's `init()` / `SCHEMA` with `CREATE TABLE IF NOT EXISTS` (no migration tool) |
| understand a sheet being read wrong | ask the FMS Bot "what is wrong in this sheet" (`fms_faults.py`), `fms_layout.py` (FMS), `drive_sync.build_table` (synced sheets), `fms_check.py` (scoring tab) |
| see why an answer was wrong | `/logs` run log for that question, then its tool inputs |
| understand a feature's "why" | the dated design doc in `docs/superpowers/specs/` |
