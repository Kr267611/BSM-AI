# Attach a sheet to a chat (design)

## Intent
Like Claude's "add from Drive": a **+** button in the question box lists every Google Sheet the Drive connector can
see, by name. The person picks one (or a few); the chat is then about those sheets. The AI no longer searches the
whole Drive or guesses the file from its name, so answers come from the right sheet with fewer tokens.

## What the person sees
- **+** in the question box (home screen and inside a chat). It opens a list of all sheets from the Drive connector
  (the shared "BSM AI" folder), newest first, with name and folder, plus a box to filter by name.
- Picking a sheet shows it as a chip above the box ("📊 Nigeria Sales 2026 ×"). Up to 3 per chat; × removes it.
- The chips belong to the chat: they stay for the follow-up questions and are still there when the chat is reopened.
- If the connector is off, the list says so instead of showing nothing.

## How the AI uses it
- Each question sends the attached sheets' ids. The server looks up each sheet's tabs and column headings
  (connector `sheet_info`, cached per process for a few minutes) and adds a short section to the AI's instructions:
  which sheets are attached, their tabs and headings, and "read them with `gdrive__sheet_read` using this id; don't
  search Drive for them". No sheet rows go into the prompt; rows are read only when needed, so data is always fresh.

## Decisions
- Source: the Drive connector (user's choice), not the person's own Google Drive: works for everyone, password login
  included. Sheets outside the shared folder don't appear (the connector can't see them).
- Approaches considered: (A, chosen) attach = pointer + tabs/headings in the prompt, rows read on demand;
  (B) paste the whole sheet into the prompt: too many tokens on big sheets, goes stale; (C) copy into a database
  table and query with SQL: best for heavy maths on huge sheets, bigger job, later.
- Stored per conversation in a new `conversation_sheets` table (conv id, sheet id, name, added time).

## Not now
Excel/CSV file upload from the computer; the person's own Google Drive; more than 3 sheets.

## Built (2026-12-14)
- Exact totals: a new `attached_sheet_total` tool reads the attached sheet through the connector and adds up columns
  (same maths as the own-Drive total tool), so the AI never adds numbers itself. On with the Drive connector plugin.
- A question asked while a sheet is attached counts as a data question, even a short one like "total batao".
- `GET /api/drive/sheet-picker` gives the list; `POST /api/chat` takes `sheets` (left out = keep the chat's sheets,
  `[]` = remove them); `GET /api/conversations/{id}` returns them.
