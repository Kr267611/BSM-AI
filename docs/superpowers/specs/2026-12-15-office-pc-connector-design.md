# Office PC connector ("computer control") — design

Status: draft for the owner's approval (2026-12-15).

## Why

The owner wants BSM AI to do work on the office computer, not only in
Google Drive and the ERP sample database: read the files kept there and
run the routine jobs staff now do by hand (export a report, run a fixed
script). BSM AI runs on Render, in the cloud, so it cannot touch the
office PC by itself; a small program on the PC has to act for it.

## Goals

- A **BSM Connector** program on one office Windows PC that stays
  connected to BSM AI and shows "Office PC: online / offline" on the
  Connectors page.
- The AI can, in chat:
  - list files in folders the PC owner has allowed;
  - read those files (text, CSV, Excel, PDF text) within size limits;
  - run a **fixed task** from a list the PC owner wrote (for example
    "export today's ERP sales report"), with an approval card first.
- Works when the office network allows only outgoing internet
  (no port opened, no tunnel, no public address for the PC).

## Non-goals (this version)

- Screen control (the AI seeing the screen and moving the mouse).
  Later, and only for a task with no other way to do it.
- Writing, moving or deleting files on the PC.
- Typing into the ERP or any app. ERP work happens only through tasks
  the owner has written and tested.
- More than a handful of PCs, or Mac/Linux PCs.

## Anti-goals (would be a failure even if it works)

- The AI reaching any folder, program or command the PC owner did not
  list on the PC itself. The server must not be able to widen this.
- A task running without a person pressing Approve on its card.
- The PC being reachable from the internet.
- A device key that, if leaked, cannot be switched off from BSM AI.

## Approaches considered

1. **PC program + tunnel (Cloudflare / ngrok), added as an HTTPS MCP
   server.** Reuses the existing "add MCP server" path almost unchanged.
   Rejected: the PC gets a public address, a third company sits in the
   middle, and tunnel accounts/URLs are one more thing for staff to keep
   alive.
2. **PC program connects out to BSM AI over a WebSocket (chosen).** No
   inbound access, nothing to install but the program. Costs new server
   code: a connection endpoint, a device list, and call routing.
3. **Screen control first (Claude computer use).** Rejected for v1:
   slow, costly per step, and a wrong click can do damage. Kept as a
   later add-on for single tasks.

## How it works

### Pairing

- An admin (ADMIN_EMAILS) clicks **Add office PC** on the Connectors
  page and names it ("Accounts PC").
- The server makes a random device key, shows it **once**, and stores
  only its SHA-256 hash in a new table
  `pc_devices(id, name, key_hash, created_at, last_seen, revoked)`.
- The admin pastes the key into the connector's config file on the PC.
- **Remove** on the Connectors page revokes the key and drops the live
  connection.

### Connection

- The connector opens `wss://<api>/api/pc/connect` with
  `Authorization: Bearer <device key>`. Unknown or revoked key: closed.
- First message from the PC, `hello`: connector version, PC name, and its
  tool list (name, description, input schema, `read_only` flag). The
  tool list comes from the PC's own config, so the server only learns
  what the PC allows.
- Calls: server sends `{id, tool, args}`, PC answers `{id, result}` or
  `{id, error}`. One connection per device; a newer connection with the
  same key replaces the older one.
- The PC sends a ping every 30 s and reconnects with backoff (1 s → 60 s)
  after any drop. On Render's free plan the pings also stop the
  service from sleeping during office hours.
- The live connection list is kept in memory (Render runs one instance).

### Tools the AI sees

Per connected device, tools named `pc_<device-slug>__<tool>`, built like
the MCP tools are today (`mcp_hub.agent_tools`):

| Tool | Effect | Approval |
|---|---|---|
| `list_files(folder, subpath="", pattern="*")` | names, sizes, modified dates; max 500 entries | none (read-only) |
| `read_file(folder, path, sheet?, max_rows?)` | text / CSV / Excel rows / PDF text; max 5 MB file, 200 rows, 20,000 chars returned | none (read-only) |
| `run_task(task, inputs)` | runs one listed task, returns its output (max 20,000 chars) and any files it wrote to its output folder (max 3 files, 10 MB each) as chat downloads | **approval card** |

`folder` is a **name** from the PC config ("Accounts", "Dispatch"), never
a raw path. The connector resolves `folder + path`, and refuses anything
that ends up outside that folder (`..`, absolute paths, links pointing
out).

If the device is offline, the tool returns "Office PC offline hai" and
the AI says so; no retry loop.

### The PC side

- `apps/pc_connector/`: `connector.py`, `config.example.toml`,
  `README.md` (Hinglish setup steps), and tests.
- Python 3.11+, run as `python connector.py`, auto-start with a
  provided Windows Task Scheduler `.bat`. A one-file `.exe` can follow.
- `config.toml` holds: the server URL, the device key, the allowed
  folders (name → path), and the tasks. Each task has: name,
  description, the program and its fixed arguments, the inputs it
  accepts (name, type, allowed values or pattern), timeout (max
  300 s), and an output folder. Inputs are passed as separate
  arguments, never through a shell.
- Every call is written to a local log file on the PC.

### Who can use it

- Turning it on and pairing: admins only.
- Using it in chat: any logged-in company user, like the Drive
  connector. The PC owner limits exposure by choosing folders.
  *(Builder's call; change if the owner wants admins-only.)*

### Builder's calls (made during review; change if wrong)

- Each device appears as a plugin row (`pc_<slug>`) on the Connectors
  page and can be switched off there, like MCP servers today.
- The `run_task` approval card shows the task and its inputs and **cannot
  be edited** (`fixed_input`): a changed input means asking again.
- Files a task writes reuse the existing chat-files table and
  `/api/files/{id}` download.
- Tool results are data, never instructions (same system-prompt rule
  as Drive and MCP).

## Testing

- Server: a fake PC over the FastAPI test WebSocket. Covers pairing,
  wrong and revoked keys, `hello` turning into agent tools, call
  routing and timeout, offline device, and `run_task` needing approval.
- Connector: path safety (`..`, absolute paths, links out, unknown
  folder), file reading limits, task input checks, timeout kill, and
  output-file pickup.
- End to end on this machine: the connector against the local API.

## Left to the builder

- Exact message field names, file-reading library details, and the
  Connectors-page layout, following existing patterns.

## Open questions for the owner

- Which AI models may see office PC files? Free models (Groq, Gemini
  free tier) may train on what they are sent. Proposed: office PC tools
  are offered **only when the chat runs on Claude**; on other models the
  AI says "ye kaam Claude model pe hi hota hai".

- Which tasks first? v1 ships the tools above with **no tasks**. Tasks
  get added once staff name the jobs (for example the ERP report
  export), since each task needs the exact program and steps on that PC.
