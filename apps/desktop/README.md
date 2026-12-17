# BSM AI for Windows

BSM AI ka apna app: website ek alag window mein, aapka PC BSM AI se juda hua, **"Hey BSM"** bolke ya
**Ctrl+Shift+Space** dabake baat karo, aur "Notepad kholo", "April sales wali file kholo" jaise kaam seedhe.

## Staff ke liye

1. BSM AI website pe **Connectors** page kholo, **BSM AI app download karo** dabao (`BSM-AI-Setup.exe`).
2. File kholo. Windows "Unknown publisher" / "Windows protected your PC" dikha sakta hai:
   **More info** → **Run anyway**. Admin password nahi lagta.
3. App khulte hi **Is PC ko jodo** dabao. Browser khulega: apne Google account se login ho to
   **Haan, jodo** dabao. Wapas app mein aao, chat khul jaayega. Key copy karne ki zaroorat nahi.
4. Bolo **"Hey BSM"** (ya Ctrl+Shift+Space dabao), phir apna sawaal bolo.
   "Hey BSM" sunna pura PC pe hota hai, internet pe kuch nahi jaata jab tak aap "Hey BSM" na bolo.
5. BSM AI screen chala raha ho to screen ke kinaare **peeli border** dikhti hai. Rokna ho to **Esc do baar** dabao,
   ya mouse hilao.
6. Window band karne pe app **tray** (ghadi ke paas) mein chalta rehta hai. Tray icon pe right-click:
   - **BSM AI kholo**, **Abhi roko**
   - **Hey BSM sunna** (chalu/band), **Windows ke saath chalu ho**
   - **Is PC ko hatao** (PC ko BSM AI se alag karo), **Logout**, **Band karo**

App kya kar sakta hai bina poochhe: koi app kholna (Notepad, Excel...), Desktop/Documents/Downloads mein file
dhoondhna aur kholna. **Website kholne se pehle** chat mein approval card aata hai. Screen chalane ka har kaam
pehle approval maangta hai.

Hatana: Windows Settings → Apps → **BSM AI** → Uninstall. Saari settings aur key bhi hat jaati hain.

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
