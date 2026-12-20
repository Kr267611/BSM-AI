# Desktop Auto-Update Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** The Windows app downloads, checks and installs new versions by itself.

**Architecture:** A pure `apps/desktop/updater.py` (URLs, checksum, download, install command, what happened after a
restart, when to install) tested on Linux with fakes; `main.py` runs it on a thread; the installer restarts the app
after a silent install; `build.ps1` publishes the checksum.

**Tech Stack:** Python 3.12, urllib, hashlib, subprocess; Inno Setup 6; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-20-desktop-auto-update-design.md`

## Global Constraints

- Download base is fixed in the app: `https://github.com/Kr267611/BSM-AI/releases/download/desktop-v<version>/`.
- Version strings must match `^\d+\.\d+\.\d+$`; anything else is ignored.
- No version bump and no `desktop-v*` tag in this plan.

## Review Focus

- A server answer with a URL or an odd version can make the app download from anywhere else: it must not.
- A truncated or wrong download must never be run.
- An update must not kill the app while the person uses the window or BSM AI is acting on the screen.
- A failed install must not loop (install, start old version, install again).
- Sign-in and PC link survive an update.

### Task 1: updater module

**Files:** Create `apps/desktop/updater.py`, `apps/desktop/tests/test_updater.py`; modify `apps/desktop/main.py`
(`newer` moves to updater, `main.newer` stays importable).

**Produces:** `release_url(version, name=SETUP) -> str` (ValueError on a bad version), `parse_sha256(text) -> str|None`,
`download(version, folder, open_url) -> Path` (UpdateError on missing/mismatched checksum or too big),
`install_args(path, log) -> list[str]`, `after_start(settings, version) -> (changes: dict, note: str|None)`,
`should_install(current, latest, failed) -> bool`, `ready_to_install(window_visible, screen_busy) -> bool`.

- [ ] Tests first (RED), then the module (GREEN): `cd apps/desktop && uv run ... pytest -q tests`.

### Task 2: app, installer, build

**Files:** `main.py` (update thread, tray items, notes, `visible` flag), `watch.py` (`ScreenWatch.busy(within)`),
`installer.iss` (`[Run]` with `Parameters: "--tray"; Flags: nowait; Check: WizardSilent`), `build.ps1` (writes
`dist\BSM-AI-Setup.exe.sha256`), `.github/workflows/desktop.yml` (uploads it), `tests/test_release.py`,
`tests/test_watch.py`, `docs/ARCHITECTURE.md`.

- [ ] Tests first: `ScreenWatch.busy`; release test checks the installer line, the checksum in build.ps1 and the
  workflow. Then the code. All desktop, API, web and extension suites green.
