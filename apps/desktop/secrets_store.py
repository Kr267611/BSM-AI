"""Where the desktop app keeps its things: %APPDATA%\\BSM AI\\.

Secrets (device key, login token) are encrypted with Windows DPAPI for the current Windows user, so another
user on the PC, or someone who copies the file, cannot read them. settings.json holds nothing secret.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
from ctypes import wintypes
from pathlib import Path

APP_DIR = Path(os.environ.get("BSM_APP_DIR") or Path(os.environ.get("APPDATA", str(Path.home()))) / "BSM AI")
NAME = re.compile(r"[a-z_]{1,40}")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _crypt(fn_name: str, data: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    fn = getattr(crypt32, fn_name)
    # CryptProtectData(in, description, entropy, reserved, prompt, flags, out); flag 1 = no UI
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError(f"{fn_name} failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(data: bytes) -> bytes:
    return _crypt("CryptProtectData", data)


def unprotect(blob: bytes) -> bytes:
    return _crypt("CryptUnprotectData", blob)


class Store:
    def __init__(self, folder: Path = APP_DIR):
        self.folder = Path(folder)

    def _path(self, name: str) -> Path:
        if not NAME.fullmatch(name):
            raise ValueError(f"bad secret name: {name!r}")
        return self.folder / f"{name}.bin"

    def save(self, name: str, value: str) -> None:
        p = self._path(name)
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(protect(value.encode("utf-8")))
        os.replace(tmp, p)

    def load(self, name: str) -> str | None:
        try:
            return unprotect(self._path(name).read_bytes()).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def delete(self, name: str) -> None:
        self._path(name).unlink(missing_ok=True)

    def settings(self) -> dict:
        try:
            data = json.loads((self.folder / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def save_settings(self, d: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "settings.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
