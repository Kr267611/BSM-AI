# BSM AI

Business assistant for a textile company: FastAPI agent (`apps/api`), Next.js web app (`apps/web`), Chrome
extension (`apps/chrome_extension`), Windows PC connector (`apps/pc_connector`), Android app (`apps/android`).

**Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) first.** It explains the whole system, the chat flow,
every module, the database and where to change what.

## Rules

- The repository is public. Never commit company sheet ids or links, real people's names, emails, keys or
  `.env`. Tests and examples use sample data (`GDRIVE_SAMPLE=1`, `seed.py`) and sample emails.
- Every action that changes something or sends data outside the app (sheet, Drive, Chrome, PC, message) must go
  through an approval card (`Tool.needs_approval`). Opening an app or a document on the person's own PC or phone
  is neither; opening a URL or a map search can send data, so it needs the card. Keep the agent's SQL read-only.
- The one exception is Permission mode Auto, for people an admin gives `auto_mode`: a tool with a `Tool.auto` rule may
  skip the card for that call (sheet writes, Drive changes without Trash, set tasks on the person's own PC, a WhatsApp
  message from the person's own phone with `send_whatsapp`, starting Chrome and adding a site to it, any site that is
  not blocked). Other messages, websites, Chrome final clicks, Trash, opening
  URLs, other phone tools, screen control, office PCs and custom connectors never get one.
- Every new `/api` route needs a rule in `apps/api/app/access_rules.py` (a test fails without one), and every chat tool a
  module in `tools.module_for`. Check access on the server; hiding a button is not enough.
- Write a failing test first, then the code. Run the full API suite and the web checks before pushing.
- Pushing to `main` deploys to production (Render + Vercel). Work on a branch.
- UI text, code, comments and docs are plain English. The AI answers in the language the person asked in
  (English, Hindi or Hinglish).
- `apps/web` uses Next.js 16: read `apps/web/AGENTS.md` and the docs in `node_modules/next/dist/docs/` before
  writing web code.

## Commands

```powershell
cd apps/api; uv run pytest -q                      # needs DATABASE_URL to a throwaway Postgres (tests wipe tables)
cd apps/api; uv run uvicorn app.main:app --port 8000 --reload
cd apps/web; npx tsc --noEmit; npx eslint src; npm run build
cd apps/web; npm run dev
cd apps/chrome_extension; node --test tests/lib.test.js
cd apps/android; gradle :core:test                 # Java 17; the app itself builds in CI (needs the Android SDK)
```

Local database without installing Postgres: `cd apps/api; uv run --no-project --python 3.12 --with pgserver scripts/local_postgres.py`.
