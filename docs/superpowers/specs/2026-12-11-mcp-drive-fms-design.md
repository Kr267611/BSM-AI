# MCP + Google Drive + FMS Bot (step 1 of 4)

## Why

FMS work happens in Google Sheets, and company files live in Google Drive.
The owner wants the agent to reach them, and later WhatsApp, ElevenLabs voice
and the office PC, all through one way of connecting: MCP. This step builds
that way and the first connection.

## Goals

- The backend is an MCP client. Any MCP server's tools become agent tools.
- A Google Drive MCP server of our own: list and search files, read Docs,
  PDFs and text files, read Sheets, and write to Sheets after approval.
- Drive Docs and PDFs appear in the existing document search (pgvector).
- Chosen Google Sheets (FMS) are copied into warehouse tables so the agent
  answers FMS questions with SQL, the same way it answers ERP questions.
- Bots: each bot has a name, instructions, allowed plugins and a model.
  The first one is the FMS Bot.

## Non-goals (later steps)

WhatsApp Business API, ElevenLabs voice, the office PC connector, and bots
that message on their own schedule.

## Anti-goals

- The agent seeing the whole Drive. It sees one shared folder only.
- Anything written to a sheet without a person approving it.
- Text inside files acting as instructions to the agent.

## Approaches considered

1. **Own MCP server + Google service account, one shared folder (chosen).**
   The company shares a "BSM AI" folder with the service account's email.
   No Google OAuth app review, nothing else in Drive is visible, works on
   Render with one env var.
2. OAuth on a person's account: sees the whole Drive; needs Google's review for
   the Drive scope unless the company has Google Workspace.
3. A ready-made Drive MCP / Zapier: quickest, but broad permissions, data
   passes through a third party, per-task cost.

## Design

- `app/mcp_hub.py`: connects each server in its own long-lived task (MCP SDK
  2.x `Client`), lists tools, registers them as agent tools named
  `<server>__<tool>`. A tool runs without approval only if the server marks
  it read-only; anything else gets the approval card.
- Servers: the built-in `gdrive` server runs as a subprocess over stdio (no
  extra Render service). People can add HTTPS MCP servers from the Plugins
  page (URL + optional token; the token never goes back to the browser).
- `mcp_servers/gdrive.py`: Google REST calls with a service account. Every
  file id is checked against the shared folder tree (sub-folders and
  shortcuts included) before it is read or written. A sample backend
  (`GDRIVE_SAMPLE=1`) gives a fake FMS sheet and policy doc for local testing.
- Drive sync (every 15 minutes and from a button): Docs, PDFs and text files
  go into `doc_files` / `doc_chunks`; chosen sheet tabs become
  `warehouse.sheet_<name>` tables with types guessed from the values (dates
  from Google's serial numbers, so dd/mm vs mm/dd never matters). The system
  prompt lists these tables with their original column names.
- Bots: `bots` table, `conversations.bot_id`. A bot adds its instructions to
  the system prompt, limits the plugins, and can fix a model. Sidebar lists
  bots; a Bots page edits them.

## Left to the builder

Exact sample data, UI layout details, sync intervals.
