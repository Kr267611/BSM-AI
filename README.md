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
    app/tools.py    sql_list_tables, sql_describe, sql_query, docs_search, wa_send + MCP tools
    app/mcp_hub.py  MCP client: Google Drive + Plugins page se jode servers
    app/drive_sync.py  Drive docs -> search, chuni hui sheets -> warehouse.sheet_* tables
    mcp_servers/gdrive.py  Google Drive / Sheets MCP server (sirf shared folder)
    skills/*.md     built-in skills (kaam ke tareeke), jaise fms.md: Rahul Jain FMS method
    app/db.py       Postgres pool + agent ke liye read-only SQL (sirf warehouse schema)
    app/rag.py      documents: full-text + pgvector hybrid search
    app/seed.py     sample warehouse (fake BSM data) jab tak asli ERP sync nahi juda
    sample_docs/    sample SOP/policy documents
  web/   Next.js frontend
    /            chat + steps + approval cards (/?bot=fms = FMS Bot)
    /bots        bots: instructions, plugins, model
    /skills      skills: likhe hue tareeke jo har model (Claude, Grok, Gemini) padhta hai
    /models      models & routing
    /usage       budget aur kharcha
    /plugins     connectors, Google Drive sheets, MCP server jodo
    /reports     scheduled reports + Business Watch alerts
    /memory      preferences + verified queries
    /artifacts   saved tables (CSV)
docs/MODEL-PLAN.md
```

## Chalana (Windows / PowerShell)

Zaroorat: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+.

Database (Postgres 16 + pgvector), pehle terminal mein. Kuch install nahi karna; ye Python 3.12 pe chalta hai aur `DATABASE_URL` print karta hai:

```powershell
cd apps/api; uv run --no-project --python 3.12 --with pgserver scripts/local_postgres.py
```

Wo URL `apps/api/.env` mein `DATABASE_URL=` ke aage daalo. Phir backend (port 8000), doosre terminal mein:

```powershell
cd apps/api; uv sync; uv run uvicorn app.main:app --port 8000 --reload
```

Pehli baar chalne pe backend khud tables aur sample warehouse bana deta hai.

Frontend (port 3000), teesre terminal mein:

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
| Database | Postgres + pgvector (Render); app data `public` mein, ERP data `warehouse` schema mein |
| SQL tools (read-only) | Asli, par sample warehouse data pe |
| Documents search | Keyword + pgvector hybrid; meaning wali search ke liye `GEMINI_API_KEY` ya `OPENAI_API_KEY` chahiye |
| Google Drive (MCP) | Asli: shared folder ke Docs/PDF search mein, chuni hui sheets SQL table; sheet mein likhna approval ke baad. Key na ho to `GDRIVE_SAMPLE=1` se sample folder |
| Bots | Asli: BSM Agent + FMS Bot; Bots page se naye bot (instructions, plugins, model) |
| Skills | Asli: FMS skill (Rahul Jain method) built-in; Skills page se nayi likho. Agent zaroorat pe `skill_read` se padhta hai, har provider ke saath |
| Doosre MCP servers | Plugins page se HTTPS URL jodo; read-only tools seedha, baaki approval se |
| WhatsApp | Demo: outbox table mein save hota hai, bhejta nahi |
| Reports / Business Watch | "Abhi chalao" se chalte hain; cron scheduler baaki |
| Login | Ek shared password (`APP_PASSWORD`) |
| Alag-alag user, roles, row-level security | Baaki |

## Aage (plan ke 12 hafte ke hisaab se)

1. Decent ERP export → `warehouse` schema mein sync job (sample data hatao).
2. 50 eval sawaal + expected answers; har change pe eval script.
3. Master mapping table (doer/party IDs) taaki FMS doers ka WhatsApp number mile.
4. Orchestrator ko LangGraph pe le jaana (checkpoints, resume after approval).
5. WhatsApp Cloud API (utility templates) + follow-up engine, ElevenLabs voice, office PC connector.
6. Langfuse tracing, alag-alag user + roles, rate limiting.
