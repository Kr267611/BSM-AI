# Claude skills in BSM AI: files, code, web search — design

## Why

The owner wants the agent to work like Claude itself: not only answer from company data, but make real
Excel / Word / PowerPoint / PDF files, do heavy calculations and charts in code, and look things up on the
internet. Claude's API offers all three as server-side tools, so the app only has to switch them on and
handle what comes back.

## Goals

- When a Claude model answers, it can:
  - **make files** with Anthropic's built-in skills `xlsx`, `docx`, `pptx`, `pdf`
    (e.g. "is mahine ki outstanding list Excel mein bana do", "FMS pending ki PDF report");
  - **run code** (Python in Anthropic's sandbox) for calculations, cleaning data and charts;
  - **search and read the web** ("aaj cotton yarn ka rate kya chal raha hai").
- Each file shows under the answer as a download button (name, type); clicking downloads it.
- Steps view shows these as steps: "Code chalaya", "Internet search: <query>", "File banayi: <name>".
- Cost of each run still adds up on the Usage page.

## Non-goals (this round)

- These tools with Gemini / Groq / other models (they don't have them; the prompt doesn't mention them there).
- Uploading big company tables into the sandbox as files (the model writes files from data it already read).
- Computer use, the person's own Drive, Excel editing (separate designs).
- Custom company skills uploaded to Anthropic (later, if useful).

## Anti-goals

- Company figures or party names must not leak into internet search queries.
- A file link must not open for someone who is not logged in.
- Turning the tools on must not break Claude chats that use none of them.

## Approaches

1. **Claude's server tools (chosen).** Add `code_execution_20260521` with `container.skills` =
   xlsx/docx/pptx/pdf, plus `web_search_20260318` and `web_fetch_20260318`, to Claude requests. Anthropic runs
   them; the app relays results and downloads files through the Files API. Least code, best quality, about 1–2 days.
2. **Build it ourselves for every model.** Local openpyxl/reportlab tools plus a paid search API. Works with
   Gemini too, but far more work and clearly weaker output. Rejected.
3. **Move the agent to Claude Managed Agents.** Big rewrite; would redo approvals, Drive and SQL tools. Rejected.

## How it works

- `anthropic_provider.complete()` adds the server tools and `container={"skills": [...]}` (plus `"id"` of this
  chat's container once one exists, kept per conversation next to `HISTORY`), when enabled by settings:
  `CLAUDE_CODE_EXEC` (default on: code + file skills) and `CLAUDE_WEB_SEARCH` (default on).
- `stop_reason == "pause_turn"`: the provider appends the paused content and resends, up to 5 times, inside
  the same `complete()` call; the orchestrator sees one finished step.
- The provider collects from the response: server tool calls (name + short input) as notes for the steps view,
  `file_id`s from code-execution output blocks, and server-tool usage for cost.
- New event `{"type": "file", "file_id", "name", "mime"}`; the file id, chat and message are saved in a
  `files` table. `GET /api/files/{file_id}` (login required, file must belong to a saved row) streams it from
  `client.files.download`. The web app downloads with the login token (fetch → blob), not a bare link.
- System prompt, Claude only: when to make a file vs. a table in chat; "web search mein kabhi company ke
  numbers, party names ya personal details mat daalo — sirf general shabd".
- Cost: token cost as today, plus web searches counted from `usage.server_tool_use` at the published price
  (checked at build time). Code-execution container time is noted on the Usage page, not estimated per run.

## Left to the builder

Button styling, exact step labels, file icons, how long file rows are kept (default: forever, same as chats).
