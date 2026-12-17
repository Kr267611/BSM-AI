"""Packs the connector into apps/web/public/bsm-pc-connector.zip (stored, fixed dates: same files -> same bytes).
Run after changing the connector:  python make-zip.py"""

import io
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ["connector.py", "opener.py", "screen.py", "requirements.txt", "start-connector.bat", "config.example.toml", "README.md"]
FOLDER = "bsm-pc-connector/"
OUT = HERE.parent / "web" / "public" / "bsm-pc-connector.zip"


def _data(name: str) -> bytes:
    text = (HERE / name).read_bytes().replace(b"\r\n", b"\n")  # same bytes from a Windows checkout and CI
    return text.replace(b"\n", b"\r\n") if name.endswith(".bat") else text  # cmd.exe wants CRLF


def build() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name in FILES:
            info = zipfile.ZipInfo(FOLDER + name, date_time=(2026, 12, 16, 0, 0, 0))
            info.create_system = 3  # fixed: Python picks 0 on Windows and 3 elsewhere
            info.external_attr = 0o644 << 16
            z.writestr(info, _data(name))
    return buf.getvalue()


if __name__ == "__main__":
    OUT.write_bytes(build())
    print("wrote", OUT)
