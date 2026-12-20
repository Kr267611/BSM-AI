# Desktop app updates itself

## Why

Today the app only says "BSM AI x.y.z is available. Download it from the tray menu." and everyone downloads and runs
`BSM-AI-Setup.exe` by hand on every PC. People should never have to reinstall.

## What the person sees

- Nothing, mostly. When a new version is out, the app downloads it in the background.
- It installs when the window is closed (the app is only in the tray) and BSM AI has not used the screen for two
  minutes. When Windows starts, the app starts in the tray, so a waiting update installs then.
- While the window is open, the tray shows **Restart to update (x.y.z)** and a note says the update is ready.
- After the install the app starts again in the tray and says "BSM AI was updated to x.y.z." Sign-in, the PC link
  and settings stay (they live in `%APPDATA%\BSM AI`, which an upgrade does not touch).
- If an update fails, the app says so once and falls back to today's tray item **Download the new version**.

## Rules

- The app downloads only from this repository's GitHub release for that exact version:
  `https://github.com/Kr267611/BSM-AI/releases/download/desktop-v<version>/BSM-AI-Setup.exe`. The server says which
  version is newest (`GET /api/desktop/version`), never where to download from; a version must look like `1.2.3`.
- The release also carries `BSM-AI-Setup.exe.sha256` (made by `build.ps1`). The download is checked against it before
  anything runs; a mismatch deletes the file. This is the same source a person downloads from by hand today.
- Install: `BSM-AI-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=...` (per-user, no admin prompt). The app
  remembers `updating_to`, starts the installer on its own and quits; the installer starts `BSM AI.exe --tray` again
  when it runs silently.
- A version that failed once (the app started again still older) is not installed automatically again.
- Checks: at start and every 6 hours. A failed download is tried again at the next check.
- Downloads live in `%LOCALAPPDATA%\BSM AI\updates` (not the roaming profile); older downloads are deleted.

## Approaches

1. **Silent Inno Setup install from the GitHub release, checked by SHA-256** (chosen): uses the installer that already
   exists, no admin, no new service.
2. A separate updater exe or Windows service: more moving parts, needs admin for a service.
3. Code-signed installers checked by signature: strongest, but needs a paid certificate; can be added later.

## Not in this change

- Version bump and release (`desktop-v0.1.2`): a separate step the owner approves. Copies on 0.1.1 have no updater,
  so they install 0.1.2 by hand one last time.
