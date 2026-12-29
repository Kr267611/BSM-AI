# BSM Connector (for office PCs)

This small program runs on an office computer. With it you can ask BSM AI in chat, for example:
"Read April's sales file in the Accounts folder" or "Which files arrived in Dispatch today".

- The PC connects to BSM AI by itself. No router port needs to be opened.
- BSM AI can see only the folders listed in `config.toml`, and can only read them.
- A task runs only if it is listed in `config.toml` and someone clicks "Approve" on the approval card in chat.
- It works only with Claude models. On free models the office PC is off.
- Every request is written to `connector.log`.

## Connect your own PC (every staff member, 5 minutes)

**Easiest: the BSM AI app.** On the Connectors page click **Download the BSM AI app**, install it and click
**Connect this PC**. No Python and no key needed. Details: `apps/desktop/README.md`. The steps below are without the app.

BSM AI can then see and use the screen of **only your** PC, from your own chats (after an approval card on each request).
An admin must first turn on **Computer control** on the Connectors page.

1. Install **Python 3.11 or newer**: https://www.python.org/downloads/ . Tick "Add python.exe to PATH" during install.
2. Sign in to BSM AI with Google, open the **Connectors** page and click **Connect my PC** on the **Computer control** card.
   A key appears (`bsmpc_...`). It is shown **only once**: copy it.
3. Download the **connector zip** from the same page and unzip it, for example to `C:\BSM\bsm-pc-connector`.
4. Double-click `start-connector.bat`. The first time it installs what it needs, then asks for the key:
   paste it (right-click = paste) and press Enter. When it says "Connected to BSM AI", you are done.
5. Ask in chat, for example "Open Notepad on my PC and type 'test'". Click Approve on the approval card.
   BSM AI stops as soon as you move the mouse. It never types passwords or OTPs.

To let it read folders, list them under `[folders]` in `config.toml` (see below).

## Set up a company PC (admin, once, 10 minutes)

1. Install **Python 3.11 or newer**: https://www.python.org/downloads/ . Tick "Add python.exe to PATH" during install.
2. Copy this whole `pc_connector` folder to the PC, for example `C:\BSM\pc_connector`.
3. Sign in to BSM AI as an admin, open the **Connectors** page, click **Add office PC** and give it a name (like "Accounts PC").
   A key appears (`bsmpc_...`). It is shown **only once**: copy it.
4. Copy `config.example.toml` to `config.toml`. Open it in Notepad:
   - put the key in `key = "..."`.
   - list the folders the AI may see under `[folders]`.
5. Double-click `start-connector.bat`. The first time it installs what it needs.
   When it says "Connected to BSM AI", you are done. The Connectors page shows the PC as **Online**.

## Start automatically when the PC turns on (Task Scheduler)

1. Open "Task Scheduler" from Start and click **Create Task**.
2. **General:** name "BSM Connector". Choose "Run whether user is logged on or not".
3. **Triggers:** New, "At startup".
4. **Actions:** New, "Start a program", Program: `C:\BSM\pc_connector\start-connector.bat`,
   "Start in": `C:\BSM\pc_connector`.
5. **Settings:** turn on "If the task fails, restart every 1 minute". Click OK.

## Screen control (mouse and keyboard): off at first

When on, BSM AI can see this PC's screen and use the mouse and keyboard, for example to open the ERP, pull a report or
export to Excel. Both switches must be on:

1. Add this to this PC's `config.toml`, then stop and restart BSM Connector:
   ```toml
   [screen]
   enabled = true
   ```
2. An admin turns on the **Screen control** switch on this PC's card on the Connectors page.

How it works in chat:
- Claude models only. The AI first shows its plan, and after **one approval** uses the screen for that question.
- The chat shows a fresh picture of the screen. Click **Stop** to stop it.
- If anyone at the PC moves the mouse, the AI stops for that question (it can still look, but not act).
- Up to 100 steps and 30 minutes per question; then it stops and asks, and "continue" goes on (every step sends a
  screenshot, so it costs more).

Rules (told to the AI, but they are not a lock, so keep an eye on it while it works):
- The AI will not type passwords, OTPs or PINs: sign in yourself.
- The AI stops and asks before Save, Submit, Delete or any entry. For now its job is looking, opening reports and exporting.
- Use a separate Windows user on this PC with only the programs it needs and no saved passwords.

Only the main screen is used (not a second monitor).

## Pause or remove

- For a while: turn off that PC's switch on the Connectors page.
- For good: click **Remove** on the Connectors page. The key stops working at once and the connector stops.
- Lost or leaked key: Remove the PC, then "Add office PC" again to get a new key.

## Troubleshooting

| You see | It means |
|---|---|
| "refused this key" | The key is wrong or the PC was removed. Get a new key. |
| "Could not reach BSM AI" | No internet. The connector keeps retrying by itself. |
| "Another connector connected with the same key" | One key is used on two PCs. Get a separate key for each PC. |
| "The PC is offline" in chat | The connector is not running on this PC. Run `start-connector.bat`. |

## For developers

Tests: `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests`
(from this folder). Server side: `apps/api/app/office_pc.py`.
