# Computer control for every staff member (each person's own PC)

Approved by the user on 2026-12-16: "har banda apna PC chalayega, computer control karke aayega, usme PC
name aa jayega" (option A: each person controls only their own PC).

## Intent

The user saw Freefall (an open-source Mac app that watches the screen and works the mouse and keyboard
on request) and wants the same in BSM AI, for every staff member, not only the owner. Each person pairs
their own Windows PC under "Computer control" on the Connectors page, sees their PC's name there, and
asks BSM AI in chat (typed or by voice) to do work on that PC.

## What exists today

- `apps/pc_connector` runs on a PC, dials in, reads allowed folders, runs approved tasks, and with
  `[screen] enabled = true` in its config plus the admin's per-PC "Screen control" switch lets Claude
  see the screen and use the mouse and keyboard (one approval per question; moving the mouse stops it).
- Office PCs belong to the company: only the admin pairs them, and every logged-in person's chat gets
  every connected PC's tools, including its screen once switched on. There is no owner.
- The Chrome extension already has the per-person pattern this needs: devices tied to the person's
  Google account, a person sees and removes only their own, an admin sees all, and an admin switch
  ("Chrome control") turns the whole feature on.

## Goals

- Any staff member signed in with Google can pair their own PC ("Mera PC jodo") and see it, by name,
  online/offline, under "Computer control" on the Connectors page.
- In that person's chat, BSM AI can use only that person's own PCs (files they allowed, tasks, screen).
- Setup a staff member can do: download the connector zip from the page, run it, paste the key once.
- The admin sees every PC with its owner, can remove any, and has one "Computer control" switch for the
  whole feature (off by default).

## Non-goals

- No Mac or Linux support; no installer/.exe (Python stays a requirement for now).
- No new voice app or desktop hotkey: voice is the existing voice mode in the website/side panel.
- No change to how company office PCs share their folders and tasks.

## Anti-goals (a failure even if it works)

- Anyone controlling a PC that is not theirs.
- A non-admin using screen control of a company office PC.
- Screen work without the per-question approval card, or BSM AI typing a password, OTP or PIN.

## Approaches considered

1. **Give the existing PC connector an owner (chosen).** Same program, same safety (approval card,
   hands-off stop, Claude only); add an owner to each PC and per-person pairing like Chrome. Smallest
   change, reuses tested code.
2. **A new desktop app like Freefall (hotkey, own voice, own overlay).** Closest to Freefall's feel,
   but a second program to build, sign and keep up; rejected for now.
3. **Use Freefall itself.** Mac-first (Windows build is a preview), its own brain and keys, no BSM AI
   data or approvals; rejected.

## Design

### Server (apps/api)

- `pc_devices.user_email` (NULL = company office PC, as today).
- `POST /api/pc/mine {name}`: Google login only; makes a personal PC owned by the caller, key shown
  once; its per-PC screen switch starts on (the owner is choosing it on their own PC).
- `GET /api/pc/devices`: admin gets all PCs with owner; a staff member gets only their own (was
  admin-only). `DELETE` and the per-PC screen switch: the owner for their own PC, or an admin.
  Adding a company PC stays admin-only.
- Feature switch: a "Computer control" plugin row (id `computer`), off by default, admin-only toggle,
  like "Chrome control". Off = no personal-PC tools for anyone.
- `office_pc.agent_tools(user_email)`: company PCs give files/tasks to everyone as today, and their
  screen tool only to admins; personal PCs give their tools only to their owner. Tool descriptions say
  "[Aapka PC: name]" for personal PCs.
- Approval card for screen control names the PC: "BSM AI aapke PC '<name>' ki screen chalayega ...".

### Connector (apps/pc_connector)

- First run with no `config.toml`: the window asks for the key, then writes `config.toml` with that key,
  `pc_name` = the Windows computer name, screen control on, no folders. Later runs start directly.
- A zip of the connector, `apps/web/public/bsm-pc-connector.zip`, built by a script with a test that the
  zip matches the files (like the Chrome zip).

### Website (Connectors page)

- A "Computer control" card for every Google-login user: their PCs (name, Online/Offline, last seen,
  Screen on/off, Remove), a "Mera PC jodo" button (name field, default "<first name> ka PC"), then the
  key once plus 3 steps: download zip, run `start-connector.bat`, paste key.
- Admin also sees everyone's PCs with owner email and the "Computer control" switch.

## Left to the builder

- Exact copy and layout of the card, matching the page's existing cards.
- Migration detail for the new column (ALTER ... ADD COLUMN IF NOT EXISTS, like `screen_enabled`).

## Checks

- Server tests: staff pairs and sees only own PC; another staff member's chat gets none of its tools;
  company PC screen tool only for admin; feature switch off hides personal tools; owner/admin-only
  delete and screen switch; password login cannot pair.
- Connector tests: first-run config writing (fake input), existing config untouched.
- Zip drift test; website lint, types, build; a look at the card in the browser pane.
- Real use (by the user): pair a staff PC, ask "Notepad kholo aur 'test' likho" in that person's chat.
