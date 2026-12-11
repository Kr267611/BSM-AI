# BSM AI — Business Agent

Bhaskar Silk Mills ka AI business agent. Log Hinglish mein sawaal puchhte hain; agent khud ERP / FMS data (SQL), company documents aur WhatsApp tools se jawab nikaalta hai. Har jawab ke saath steps dikhte hain (kaunsi query chali, kitni rows padhi, kaunsa model, kitna kharcha), aur kuch bhi bhejne se pehle approval leta hai.

Ek se zyada AI models (Claude Opus 5.5 main, saath mein Sonnet, Haiku, xAI Grok, OpenAI, Gemini) ek router ke peeche chalte hain. Details: [docs/MODEL-PLAN.md](docs/MODEL-PLAN.md).

## Folder

```
apps/
  api/   FastAPI + agent orchestrator (Python)
    app/llm/        providers: anthropic, openai + xai (Grok), gemini, demo (bina key)
    app/router.py   sawaal ka type -> tier -> model
    app/orchestrator.py  agent loop: LLM -> tools -> approval -> jawab (SSE events)
    app/tools.py    sql_list_tables, sql_describe, sql_query, docs_search, wa_send, sheet_append_row
    app/seed.py     sample warehouse (fake BSM data) jab tak asli ERP sync nahi juda
    sample_docs/    sample SOP/policy documents
  web/   Next.js frontend
    /            chat + steps + approval cards
    /models      models & routing
    /usage       budget aur kharcha
    /plugins     connectors
    /reports     scheduled reports + Business Watch alerts
    /memory      preferences + verified queries
    /artifacts   saved tables (CSV)
docs/MODEL-PLAN.md
```

## Chalana (Windows / PowerShell)

Zaroorat: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+.

Backend (port 8000):

```powershell
cd apps/api; uv sync; uv run uvicorn app.main:app --port 8000 --reload
```

Frontend (port 3000), doosre terminal mein:

```powershell
cd apps/web; npm install; npm run dev
```

Browser mein http://localhost:3000 kholo.

Bina API key ke app **Demo mode** mein chalta hai: sample data pe asli SQL chalti hai, par "model" ek fixed script hai. Asli model ke liye `apps/api/.env.example` ko `apps/api/.env` mein copy karo aur kam se kam ek key bharo:

- Claude (Opus 5.5 main model): `ANTHROPIC_API_KEY` (Claude Console se)
- Grok: `XAI_API_KEY` (xAI console se), model `GROK_MODEL=grok-4.7`
- OpenAI: `OPENAI_API_KEY` + `OPENAI_MAIN_MODEL`
- Gemini: `GEMINI_API_KEY` + `GEMINI_MAIN_MODEL` / `GEMINI_FAST_MODEL`

Backend restart karo; Models page pe "Key mili" dikhega.

## Deploy

Company ke Render (backend) + Vercel (frontend) account pe: [docs/DEPLOY.md](docs/DEPLOY.md). Server pe `APP_PASSWORD` zaroor set karo, warna login band rehta hai.

## Abhi kya asli hai, kya demo

| Hissa | Halat |
|---|---|
| Multi-model providers + router + agent loop + approvals | Asli (key daalte hi) |
| SQL tools (read-only) | Asli, par sample SQLite warehouse pe |
| Documents search | Keyword search, sample docs pe (aage pgvector hybrid search) |
| WhatsApp / Sheets write | Demo: outbox table mein save hota hai, bhejta nahi |
| Reports / Business Watch | "Abhi chalao" se chalte hain; cron scheduler baaki |
| Login | Ek shared password (`APP_PASSWORD`) |
| Alag-alag user, roles, row-level security | Baaki |

## Aage (plan ke 12 hafte ke hisaab se)

1. Decent ERP export → Postgres (Supabase) sync; SQLite hatao.
2. 50 eval sawaal + expected answers; har change pe eval script.
3. Google Sheets (FMS) plugin + master mapping table (doer/party IDs).
4. Orchestrator ko LangGraph pe le jaana (checkpoints, resume after approval).
5. WhatsApp Cloud API (utility templates) + follow-up engine.
6. Langfuse tracing, login + roles, deploy (Render + Vercel + Supabase Mumbai).
