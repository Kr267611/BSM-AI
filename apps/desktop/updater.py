"""The app updates itself: downloads the new installer from this repository's GitHub release, checks it against the
release's SHA-256 file, and installs it silently when the person is not using the app.

The server only says which version is newest; where to download from is fixed here, so a bad answer cannot point the
app at another file. No window or Windows calls in this module: main.py runs it.
"""

from __future__ import annotations

import hashlib
import os
import re
import urllib.request
from pathlib import Path
from typing import Callable

RELEASES = "https://github.com/Kr267611/BSM-AI/releases/download"
SETUP = "BSM-AI-Setup.exe"
CHECK_EVERY = 6 * 3600  # seconds between checks while the app runs
MAX_BYTES = 400 * 1024 * 1024
VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
SHA256 = re.compile(r"[0-9a-f]{64}")
FOLDER = Path(os.environ.get("BSM_APP_DIR") or Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "BSM AI") / "updates"


class UpdateError(Exception):
    pass


def newer(current: str, latest) -> bool:
    try:
        return tuple(int(p) for p in str(latest).split(".")) > tuple(int(p) for p in current.split("."))
    except (TypeError, ValueError):
        return False


def release_url(version, name: str = SETUP) -> str:
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError(f"not a version: {version!r}")
    return f"{RELEASES}/desktop-v{version}/{name}"


def parse_sha256(text: str) -> str | None:
    """The hash from a `sha256sum`-style line ("<hex>  BSM-AI-Setup.exe"), or None."""
    first = (text or "").strip().split()[:1]
    digest = first[0].lower() if first else ""
    return digest if SHA256.fullmatch(digest) else None


def _open(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "BSM-AI-desktop"}), timeout=60)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(version: str, folder: Path = FOLDER, open_url: Callable = _open) -> Path:
    """The checked installer for `version` in `folder`. Raises UpdateError; a bad file is never kept."""
    try:
        with open_url(release_url(version, SETUP + ".sha256")) as r:
            want = parse_sha256(r.read(4096).decode("utf-8", "replace"))
    except ValueError:
        raise
    except Exception as e:
        raise UpdateError(f"no checksum for {version} ({type(e).__name__})") from e
    if not want:
        raise UpdateError(f"no checksum for {version}")
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"BSM-AI-Setup-{version}.exe"
    if not (final.exists() and _file_sha256(final) == want):
        part = folder / f"BSM-AI-Setup-{version}.part"
        h, size = hashlib.sha256(), 0
        try:
            with open_url(release_url(version)) as r, open(part, "wb") as f:
                for chunk in iter(lambda: r.read(1 << 20), b""):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise UpdateError("the download is too big")
                    h.update(chunk)
                    f.write(chunk)
        except UpdateError:
            part.unlink(missing_ok=True)
            raise
        except Exception as e:
            part.unlink(missing_ok=True)
            raise UpdateError(f"download failed ({type(e).__name__})") from e
        if h.hexdigest() != want:
            part.unlink(missing_ok=True)
            raise UpdateError("the download does not match its checksum")
        part.replace(final)
    for old in folder.glob("BSM-AI-Setup-*"):
        if old != final:
            old.unlink(missing_ok=True)
    return final


def install_args(path: Path, log: Path) -> list[str]:
    """Inno Setup, per user, no questions; the installer starts the app again in the tray (installer.iss)."""
    return [str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"]


def after_start(settings: dict, version: str) -> tuple[dict, str | None]:
    """What became of the update started before this start: settings to change, and a note for the person."""
    target = settings.get("updating_to")
    if not target:
        return {}, None
    if target == version:
        return {"updating_to": None}, f"BSM AI was updated to {version}."
    if newer(version, target):
        return ({"updating_to": None, "update_failed": target},
                f"BSM AI could not update itself to {target}. Download it from the tray menu.")
    return {"updating_to": None}, None


def should_install(current: str, latest, failed) -> bool:
    """A newer, well-formed version that has not failed to install here before."""
    return isinstance(latest, str) and bool(VERSION.fullmatch(latest)) and newer(current, latest) and latest != failed


def ready_to_install(window_visible: bool, screen_busy: bool) -> bool:
    """Only when the window is closed (the app is in the tray) and BSM AI is not acting on the screen."""
    return not window_visible and not screen_busy


class AutoUpdate:
    """One update at a time: check() finds and downloads a newer version, tick() installs it once the person is not
    using the app, install_now() is the tray's "Restart to update". Everything outside is passed in, for tests."""

    def __init__(self, current: str, latest: Callable[[], str], fetch: Callable[[str], Path],
                 ready: Callable[[], bool], install: Callable[[Path, str], None], note: Callable[[str], None],
                 settings: Callable[[], dict], save: Callable[..., None], offer: Callable[[str], None],
                 manual: Callable[[str], None]):
        self.current = current
        self._latest, self._fetch, self._ready, self._install = latest, fetch, ready, install
        self._note, self._settings, self._save, self._offer, self._manual = note, settings, save, offer, manual
        self.waiting: tuple[Path, str] | None = None  # (installer, version) downloaded and checked
        self._told: str | None = None

    def check(self) -> None:
        try:
            latest = self._latest()
        except Exception:
            return  # offline or the server is waking up: next check
        failed = self._settings().get("update_failed")
        if isinstance(latest, str) and VERSION.fullmatch(latest) and newer(self.current, latest) and latest == failed:
            self._manual(latest)  # it failed here before: the tray's "Download the new version"
            return
        if not should_install(self.current, latest, failed) or (self.waiting and self.waiting[1] == latest):
            return
        try:
            path = self._fetch(latest)
        except Exception:
            return  # the release may still be building: next check
        self.waiting = (path, latest)
        self._offer(latest)
        if not self._ready() and self._told != latest:
            self._told = latest
            self._note(f"BSM AI {latest} is ready. It installs when you close this window, "
                       "or choose Restart to update in the tray.")

    def tick(self) -> bool:
        """Installs the waiting update if the person is not using the app. True once the installer has started."""
        return bool(self.waiting) and self._ready() and self.install_now()

    def install_now(self) -> bool:
        if not self.waiting:
            return False
        path, version = self.waiting
        self._save(updating_to=version)
        self._install(path, version)
        return True
