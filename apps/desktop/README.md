# BSM AI for Windows

BSM AI's own app: the website in its own window, your PC connected to BSM AI, talk by saying **"Hey BSM"** or pressing
**Ctrl+Shift+Space**, a small voice window from any program with **Ctrl+M**, and quick commands like "open Notepad" or "open the April sales file".

## For staff

1. On the BSM AI website open the **Connectors** page and click **Download the BSM AI app** (`BSM-AI-Setup.exe`).
2. Open the file. Windows may show "Unknown publisher" / "Windows protected your PC":
   click **More info** → **Run anyway**. No admin password is needed.
3. When the app opens, click **Connect this PC**. Your browser opens: if you are signed in with your Google account,
   click **Yes, connect**. Go back to the app and the chat opens. No key to copy.
4. Say **"Hey BSM"** (or press Ctrl+Shift+Space), then ask your question.
   "Hey BSM" is recognised on the PC itself: nothing goes over the internet until you say it.
   **Ctrl+M** in any program opens a small voice window in the corner instead; Ctrl+M or Esc closes it. While the app
   runs, other programs do not get Ctrl+M (Word, PowerPoint); switch it off in the tray menu if you need it there.
5. While BSM AI uses the screen, a **yellow border** shows around it. To stop it, press **Esc twice** or move the mouse.
6. Closing the window keeps the app running in the **tray** (next to the clock). Right-click the tray icon:
   - **Open BSM AI**, **Stop now**
   - **Listen for "Hey BSM"** (on/off), **Ctrl+M opens voice** (on/off), **Start with Windows**
   - **Remove this PC** (disconnect it from BSM AI), **Sign out**, **Quit**

Without asking, the app can open an app (Notepad, Excel...) and find and open files in Desktop, Documents and Downloads.
**Before opening a website** it shows an approval card in chat. Every screen action asks for approval first.

To remove it: Windows Settings → Apps → **BSM AI** → Uninstall. All settings and the key are removed too.

## Developers

Code: `main.py` (window, tray, connector thread), `pairing.py` (browser + loopback + PKCE pairing),
`secrets_store.py` (DPAPI), `wake.py` (offline Vosk "Hey BSM"), `watch.py` / `border.py` / `hotkeys.py`
(Esc Esc, yellow border). The PC tools come from `../pc_connector` (connector, screen, opener).

```powershell
# tests (no window, microphone or network)
cd apps/desktop; uv run --no-project --python 3.12 --with-requirements ../pc_connector/requirements.txt --with pytest pytest -q tests

# run from source against local servers (data in a test folder, not %APPDATA%\BSM AI)
$env:BSM_WEB_URL="http://localhost:3000"; $env:BSM_API_URL="http://localhost:8000"
$env:BSM_PC_SERVER="ws://localhost:8000/api/pc/connect"; $env:BSM_APP_DIR="$env:TEMP\bsm-app-test"
uv run --no-project --python 3.12 --with-requirements requirements.txt python main.py

# installer (needs Inno Setup 6): dist\BSM-AI-Setup.exe
powershell -File build.ps1 -Version 0.1.0
```

Release: set the same version in `main.py` (`VERSION`) and `apps/api/app/pc_link.py` (`DESKTOP_VERSION`), push to
`main`, then push a tag `desktop-v<version>`. GitHub Actions (`.github/workflows/desktop.yml`) builds the installer
and attaches `BSM-AI-Setup.exe` to the release; the website's download link always points at the latest release.
The installer is not code-signed, so Windows shows "Unknown publisher".
