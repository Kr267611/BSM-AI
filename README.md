# BSM AI — Business Agent

The AI business agent for Bhaskar Silk Mills. Staff ask questions in English, Hindi or Hinglish; the agent answers in
the same language from ERP / FMS data (SQL), company documents and WhatsApp tools. Every answer shows its steps (which
query ran, how many rows were read, which model, what it cost), and it asks for approval before sending anything.

Several AI models (Claude Opus 5.5 as the main one, plus Sonnet, Haiku, xAI Grok, OpenAI, Gemini) run behind a router.
Details: [docs/MODEL-PLAN.md](docs/MODEL-PLAN.md). The whole system for a new developer: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Folders

```
apps/
  api/   FastAPI + agent orchestrator (Python)
    app/llm/        providers: anthropic, openai + xai (Grok), gemini, demo (no key)
    app/router.py   question type -> tier -> model
    app/orchestrator.py  agent loop: LLM -> tools -> approval -> answer (SSE events)
    app/tools.py    sql_list_tables, sql_describe, sql_query, docs_search, wa_send + MCP tools
    app/mcp_hub.py  MCP client: Google Drive + servers added on the Connectors page
    app/drive_sync.py  Drive docs -> search, chosen sheets -> warehouse.sheet_* tables
    mcp_servers/gdrive.py  Google Drive / Sheets MCP server (shared folder only)
    skills/*.md     built-in skills (ways of working), e.g. fms.md: Rahul Jain FMS method
    app/db.py       Postgres pool + read-only SQL for the agent (warehouse schema only)
    app/rag.py      documents: full-text + pgvector hybrid search
    app/seed.py     sample warehouse (fake BSM data) until the real ERP sync is connected
    sample_docs/    sample SOP/policy documents
  web/   Next.js frontend
    /            chat + steps + approval cards (/?bot=fms = FMS Bot)
    /bots        bots: instructions, plugins, model
    /skills      skills: written ways of working that every model (Claude, Grok, Gemini) reads
    /models      models & routing
    /usage       budget and spend
    /plugins     connectors, Google Drive sheets, MCP servers
    /reports     scheduled reports + Business Watch alerts
    /memory      preferences + verified queries
    /artifacts   saved tables (CSV)
docs/MODEL-PLAN.md
```

## Run locally (Windows / PowerShell)

Needs: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+.

Database (Postgres 16 + pgvector) first, in its own terminal. Nothing to install; it runs on Python 3.12 and prints a
`DATABASE_URL`:

```powershell
cd apps/api; uv run --no-project --python 3.12 --with pgserver scripts/local_postgres.py
```

Put that URL after `DATABASE_URL=` in `apps/api/.env`. Then the backend (port 8000), in a second terminal:

```powershell
cd apps/api; uv sync; uv run uvicorn app.main:app --port 8000 --reload
```

On its first run the backend creates its tables and the sample warehouse.

Frontend (port 3000), in a third terminal:

```powershell
cd apps/web; npm install; npm run dev
```

Open http://localhost:3000 in the browser.

Without an API key the app runs in **Demo mode**: real SQL runs on sample data, but the "model" is a fixed script. For a
real model, copy `apps/api/.env.example` to `apps/api/.env` and fill in at least one key:

- Claude (Opus 5.5, the main model): `ANTHROPIC_API_KEY` (from the Claude Console)
- Grok: `XAI_API_KEY` (from the xAI console), model `GROK_MODEL=grok-4.7`
- OpenAI: `OPENAI_API_KEY` + `OPENAI_MAIN_MODEL`
- Gemini: `GEMINI_API_KEY` + `GEMINI_MAIN_MODEL` / `GEMINI_FAST_MODEL`

Restart the backend; the Models page shows "Key found".

## Deploy

On the company's Render (backend) + Vercel (frontend) accounts: [docs/DEPLOY.md](docs/DEPLOY.md). Always set
`APP_PASSWORD` on the server, otherwise password sign-in stays off.

## What is real and what is demo

| Part | State |
|---|---|
| Multi-model providers + router + agent loop + approvals | Real (as soon as a key is set) |
| Database | Postgres + pgvector (Render); app data in `public`, ERP data in the `warehouse` schema |
| SQL tools (read-only) | Real, but on sample warehouse data |
| Document search | Keyword + pgvector hybrid; meaning-based search needs `GEMINI_API_KEY` or `OPENAI_API_KEY` |
| Google Drive (MCP) | Real: shared-folder Docs/PDFs in search, chosen sheets as SQL tables; writing to a sheet after approval. Without a key, `GDRIVE_SAMPLE=1` uses a sample folder |
| Bots | Real: BSM Agent + FMS Bot; new bots (instructions, plugins, model) from the Bots page |
| Skills | Real: the FMS skill (Rahul Jain method) is built in; write new ones on the Skills page. The agent reads them with `skill_read` when needed, with every provider |
| Other MCP servers | Add an HTTPS URL on the Connectors page; read-only tools run directly, the rest after approval |
| WhatsApp | Demo: saved to the outbox table, not sent |
| Reports / Business Watch | Run with "Run now"; the cron scheduler is still to do |
| Windows app + PC control | Real: `apps/desktop` (installer on GitHub releases), `apps/pc_connector` |

## Next (following the 12-week plan)

1. Decent ERP export → sync job into the `warehouse` schema (remove the sample data).
2. 50 eval questions + expected answers; an eval script on every change.
3. A master mapping table (doer/party IDs) so FMS doers' WhatsApp numbers can be found.
4. Move the orchestrator to LangGraph (checkpoints, resume after approval).
5. WhatsApp Cloud API (utility templates) + follow-up engine.
6. Langfuse tracing, rate limiting.
