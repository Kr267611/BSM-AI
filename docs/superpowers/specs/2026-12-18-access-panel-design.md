# Access panel: design

Approved in chat on 2026-12-18 ("Haan, plan likho"). Branch `access-panel`, from `747f62b`.

> **Changed on 2026-12-18, while building:** the owner wants Google sign-in only. Everything below about passwords (an admin's
> first password, choosing your own, locking, resetting) was dropped, and "Waiting for first login / Locked" with it.

## Intent

The owner wants one page where they create each person's login and decide, module by module, what that person can do.
Today there are two levels only: admins (`ADMIN_EMAILS`) see everything, everyone else who can sign in may change
models, skills, bots, memory and connectors, and nobody but an admin sees FMS. This started with "why doesn't
everyone see the FMS module".

## Goals

- An admin adds a person (name, email, password they chose or generated) and sends the login themselves.
- Per person and module: No access, View or Edit. Some modules are only on/off.
- FMS is limited to chosen departments.
- The server enforces it on pages, links, downloads and in chat. Hiding a menu row is never the only protection.
- Disabling a person works at once.

Non-goals: sending email or WhatsApp from the app; making admins from the panel; teams or roles; row-level limits
inside ERP data; a change history.

Anti-goals: the owner locked out of their own app; a password anyone can read back; a module that looks closed but
answers in chat.

## Approaches considered

1. **A list of people with module levels (chosen).** Matches how the owner described it; one rule table on the server.
2. Roles ("HOD", "Accounts") given to people. Less clicking with many staff, but the owner asked for per-person
   choice and would have to design roles first. Can be added later on top of 1.
3. Only add people to `ADMIN_EMAILS`. No code, but gives away everyone's logs and every setting.

## Modules

| Key | Shown as | Levels | What it covers |
|---|---|---|---|
| `chat` | Chat | on/off | Asking questions, voice, own chats and files |
| `company_data` | Company data in chat | on/off | ERP tables, synced sheets, documents, the shared Drive folder, WhatsApp and other connectors' tools |
| `fms` | FMS | View / Edit + departments | FMS page; FMS questions in chat |
| `connectors` | Connectors | View / Edit | Shared connectors, synced sheets, office PCs |
| `skills` | Skills | View / Edit | The Skills page (chat still uses skills) |
| `bots` | Bots | View / Edit | The Bots page (chat can still pick a bot) |
| `drive_changes` | Drive changes | View / Edit | View: own history. Edit: change own Drive files from chat, and Undo |
| `saved_reports` | Saved reports | View / Edit | Only reports whose data the person may see |
| `reports` | Reports & alerts | View / Edit | Scheduled questions and alerts |
| `memory` | Memory | View / Edit | Notes and verified queries |
| `models` | Models & routing | View / Edit | |
| `usage` | Usage & budget | View | |
| `logs` | Run logs & evals | View / Edit | Everyone's questions. Edit: run evals |
| `chrome` | Chrome control | on/off | Own Chrome only |
| `computer` | Computer control | on/off | Own PC only, and the desktop app |

Admins have Edit on everything and all departments. The Access page itself is for admins only.

"ERP data" in the approved sketch is `company_data`: the shared Drive folder and documents hold the same company
figures, so a switch for the ERP tables alone would be easy to walk around.

## Rules

- **Admins** come from `ADMIN_EMAILS`, always have full access, and cannot be changed or disabled in the panel.
- **Signing in:** email + password, or Google with the same email. Only people in the list (or admins) get in; a
  company email address alone is no longer enough.
- **Passwords:** the one the admin sets works once, within 7 days; the person must then choose their own (at least 8
  characters). Stored with scrypt and a salt. Admins can reset, never read. Ten wrong tries in 15 minutes lock
  password sign-in for that email for 15 minutes; Google sign-in still works.
- **A reset, a disable or a password change ends that person's earlier logins.** A chat answer already running checks
  access again before each tool.
- **The shared company password** works only while `ADMIN_EMAILS` is empty (first setup, local development). Chats made
  with it stay in the database but belong to no person.
- **FMS for chosen departments:** the page, links and downloads show only those departments. In chat that person gets a
  filtered `fms_scores` tool and no SQL on FMS tables, because SQL text cannot be limited safely to some departments.
  Company-wide FMS work (system list, import, settings, add/delete department, accuracy check) needs all departments.
- **FMS sheets** registered in the panel are closed to people without that department, also through the shared Drive
  folder and synced tables. A person's own Google Drive keeps following Google's sharing.
- **Scheduled reports** run with company data but never FMS, since their result is shown to everyone who can open them.
- **First start:** everyone who has signed in with Google is added once, active, with Chat, Saved reports (Edit) and
  Drive changes (Edit), and nothing else. The admin then gives the rest.

## Two old gaps closed here

- `POST /api/approvals/{id}` accepted anyone signed in. Only the person whose question it is may answer the card.
- The agent's SQL runs after `SET LOCAL ROLE`, which a query can undo with `set_config`. A text filter blocks this for
  non-admins today. Tried on the local database on 2026-12-18: the trick reads an app table under `SET LOCAL ROLE`,
  and fails on a connection that *logs in* as a read-only user. So the agent's SQL gets its own database logins.

## What the admin sees

```
Access                                              [+ Add person]
Ramesh    ramesh@company.in    Active               [Edit] [Reset password] [Disable]
Owner     owner@company.in     Admin (set on Render)
---- Edit: Ramesh --------------------------------------------
Chat                   (o) On   ( ) Off
Company data in chat   ( ) On   (o) Off
FMS                    ( ) No access (o) View ( ) Edit    [x] Production [x] QC [ ] Sales
Skills                 (o) No access ( ) View ( ) Edit
                                               [Cancel] [Save]
```

After adding or resetting, the password is shown once with **Copy message** (website link, email, password).

## Left to the builder

Exact wording, layout on phones, file split inside the Access page.
