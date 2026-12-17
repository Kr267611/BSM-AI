"""Quick PC commands (BSM AI desktop app): open an app, find and open a document, open a website.

No screenshots and no mouse: one call each, so "Notepad kholo" is fast and costs almost nothing.
Limits:
  - apps: only by name (built-ins and Start-menu shortcuts), never with arguments
  - files: only documents inside the person's Desktop, Documents and Downloads
  - websites: only http/https; the server asks the person first (a URL can carry data out)
"""

from __future__ import annotations

import os
import string
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

BUILTIN = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe", "file explorer": "explorer.exe"}
DOC_EXT = {".xlsx", ".xls", ".xlsm", ".csv", ".docx", ".doc", ".pdf", ".txt", ".pptx", ".jpg", ".jpeg", ".png"}
SKIP_WORDS = ("uninstall", "readme", "help")
MAX_FOUND = 20
MAX_DEPTH = 4
MAX_SCAN = 20_000
MAX_URL = 2000
FILE_REFUSED = "Ye file nahi khol sakte: sirf Desktop, Documents, Downloads ki documents."
URL_REFUSED = "Sirf http/https website khul sakti hai."


class OpenError(Exception):
    """A refusal the chat should see, in plain words."""


class Opener:
    def __init__(self, start_menu: list[Path], roots: list[Path], launch: Callable[[str], None] | None = None,
                 browse: Callable[[str], object] | None = None):
        self.start_menu = [Path(p) for p in start_menu]
        self.roots = [Path(p).resolve() for p in roots]
        self._launch = launch
        self._browse = browse

    def launch(self, target: str) -> None:
        (self._launch or os.startfile)(target)  # os.startfile exists only on Windows: looked up when used

    def browse(self, url: str) -> None:
        if self._browse:
            self._browse(url)
        else:
            import webbrowser
            webbrowser.open(url)

    # -- apps -----------------------------------------------------------------------
    def apps(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for folder in self.start_menu:
            if not folder.is_dir():
                continue
            for p in sorted(folder.rglob("*.lnk")):
                name = " ".join(p.stem.lower().split())
                if name and not any(w in name for w in SKIP_WORDS):
                    found.setdefault(name, str(p))
        found.update(BUILTIN)
        return found

    def open_app(self, name: str) -> dict:
        want = " ".join(str(name or "").lower().split())
        if not want:
            raise OpenError("App ka naam batao.")
        apps = self.apps()
        if want in apps:
            hit = want
        else:
            hits = [n for n in apps if want in n]
            if not hits:
                close = [n for n in apps if any(w in n for w in want.split())][:8]
                raise OpenError(f"'{name}' naam ka app nahi mila." + (f" Milte-julte: {', '.join(close)}" if close else ""))
            if len(hits) > 1:
                raise OpenError(f"Kaunsa? {', '.join(sorted(hits)[:8])}")
            hit = hits[0]
        self.launch(apps[hit])
        return {"opened": hit}

    # -- files ----------------------------------------------------------------------
    def find_files(self, query: str) -> dict:
        q = str(query or "").strip().lower()
        if not q or len(q) > 100:
            raise OpenError("File ke naam ka hissa batao (100 akshar tak).")
        found: list[tuple[float, Path]] = []
        scanned = 0
        more = False
        for root in self.roots:
            stack = [(root, 0)]
            while stack and not more:
                folder, depth = stack.pop()
                try:
                    entries = list(os.scandir(folder))
                except OSError:
                    continue
                for e in entries:
                    scanned += 1
                    if scanned > MAX_SCAN:
                        more = True
                        break
                    if e.name.startswith("."):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if depth < MAX_DEPTH:
                                stack.append((Path(e.path), depth + 1))
                        elif Path(e.name).suffix.lower() in DOC_EXT and q in e.name.lower():
                            found.append((e.stat().st_mtime, Path(e.path)))
                    except OSError:
                        continue
        found.sort(key=lambda t: t[0], reverse=True)
        files = [{"path": str(p), "name": p.name, "modified": datetime.fromtimestamp(m).isoformat(timespec="minutes")}
                 for m, p in found[:MAX_FOUND]]
        return {"files": files, "more": more or len(found) > MAX_FOUND}

    def open_file(self, path: str) -> dict:
        try:
            p = Path(str(path or "")).resolve()
        except (OSError, ValueError):
            raise OpenError(FILE_REFUSED)
        inside = any(p.is_relative_to(r) for r in self.roots)
        if not inside or p.suffix.lower() not in DOC_EXT or not p.is_file():
            raise OpenError(FILE_REFUSED)
        self.launch(str(p))
        return {"opened": p.name}

    # -- websites -------------------------------------------------------------------
    def open_url(self, url: str) -> dict:
        url = str(url or "")
        if len(url) > MAX_URL or any(ch in string.whitespace for ch in url):
            raise OpenError(URL_REFUSED)
        try:
            parts = urlsplit(url)
        except ValueError:
            raise OpenError(URL_REFUSED)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            raise OpenError(URL_REFUSED)
        self.browse(url)
        return {"opened": url}


def default_opener() -> Opener:
    """This Windows user's Start menu and document folders."""
    menus = [Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
             Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs"]
    home = Path.home()
    roots = [home / "Desktop", home / "Documents", home / "Downloads", home / "OneDrive" / "Desktop",
             home / "OneDrive" / "Documents"]
    return Opener(menus, [r for r in roots if r.is_dir()])
