"""Photos, PDFs and Excel files a person adds to a question.

The file itself is kept in Claude's file store, which deletes it after KEEP_FILES seconds. The database keeps only its
name, owner, Claude's id and, for a photo, a small picture for the chat. Claude's id never leaves the server: the web app
knows a file by our own id, and every use checks that it belongs to the person.

`way` is how Claude gets it: "image", "document" (a short PDF: text and page pictures) or "container" (Excel, CSV and long
PDFs: Claude opens them with code, so totals are calculated, not read off)."""

import asyncio
import io
import json
import logging
import re
import time
import uuid
import zipfile

from . import config, store
from .config import has_key
from .llm.base import LLMError
from .llm.registry import get_provider

log = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
MAX_FILES = 5  # with one question
PDF_PAGES = 20  # a longer PDF as a document would cost over ₹30 for one question
MAX_THUMB = 40_000  # characters
UNSENT_KEPT = 24 * 3600  # seconds a file that was added but never sent is kept

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PICTURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF87a", "image/gif"),
            (b"GIF89a", "image/gif"))
KINDS = "Add a photo (JPG, PNG), a PDF, or an Excel or CSV file."
_THUMB = re.compile(r"data:image/jpeg;base64,[A-Za-z0-9+/]+={0,2}")


class FileError(Exception):
    """The file can't be used; the message is shown to the person."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ---- what a file is (by its content, not its name) --------------------------------------------------------------

def clean_name(name: str) -> str:
    """One line without the characters Claude's file store refuses, so a name can't pose as an instruction either."""
    name = re.split(r"[\\/]", name or "")[-1]
    name = " ".join(re.sub(r'[<>:"|?*\x00-\x1f\x7f]', " ", name).split())
    stem, dot, ext = name.rpartition(".")
    if len(name) > 100:
        name = f"{stem[:90]}.{ext}" if dot and len(ext) < 9 else name[:100]
    return name or "file"


def check(data: bytes, name: str) -> dict:
    """{"kind": "image" | "pdf" | "sheet", "way", "mime"} of an acceptable file; raises FileError with what to do."""
    if not data:
        raise FileError(400, "This file is empty.")
    if len(data) > MAX_BYTES:
        raise FileError(413, "This file is over 10 MB. Add a smaller one.")
    for start, mime in PICTURES:
        if data.startswith(start):
            return {"kind": "image", "way": "image", "mime": mime}
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return {"kind": "image", "way": "image", "mime": "image/webp"}
    if data.startswith(b"%PDF"):
        return _pdf(data)
    ext = name.lower().rpartition(".")[2]
    if data.startswith(b"PK\x03\x04"):
        return _office(data)
    if data.startswith(b"\xd0\xcf\x11\xe0"):  # the old Office format: Word and Excel look the same from outside
        if ext != "xls":
            raise FileError(400, f"Old Word files can't be read. Save it as a PDF first. {KINDS}")
        return _for_code("sheet", "application/vnd.ms-excel")
    if ext == "csv" and _is_text(data):
        return _for_code("sheet", "text/csv")
    raise FileError(400, f"This kind of file can't be read. {KINDS}")


def _for_code(kind: str, mime: str) -> dict:
    if not config.CLAUDE_CODE_EXEC:
        raise FileError(400, "Excel, CSV and long PDF files need Claude's code tool, which is switched off "
                             "(CLAUDE_CODE_EXEC).")
    return {"kind": kind, "way": "container", "mime": mime}


def _pdf(data: bytes) -> dict:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        locked = reader.is_encrypted and not reader.decrypt("")
        pages = 0 if locked else len(reader.pages)
    except Exception:
        raise FileError(400, "This PDF can't be opened. It may be damaged.") from None
    if locked or reader.is_encrypted:
        raise FileError(400, "This PDF has a password. Save a copy without the password and add that.")
    if not pages:
        raise FileError(400, "This PDF can't be opened. It has no pages.")
    if pages > PDF_PAGES:
        return _for_code("pdf", "application/pdf")
    return {"kind": "pdf", "way": "document", "mime": "application/pdf"}


def _office(data: bytes) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            inside = set(z.namelist())
    except zipfile.BadZipFile:
        raise FileError(400, "This file can't be opened. It may be damaged.") from None
    if "xl/workbook.xml" in inside:
        return _for_code("sheet", XLSX)
    if any(n.startswith("word/") for n in inside):
        raise FileError(400, "Word files can't be read yet. Save it as a PDF and add that.")
    raise FileError(400, f"This kind of file can't be read. {KINDS}")


def _is_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    controls = sum(1 for b in data[:4000] if b < 32 and b not in (9, 10, 13))
    return controls == 0


# ---- adding and using them --------------------------------------------------------------------------------------

async def add(email: str, data: bytes, name: str, thumb: str = "") -> dict:
    """Checks the file, hands it to Claude's file store and remembers whose it is. Returns what the web app may know."""
    name = clean_name(name)
    if not has_key("anthropic"):
        raise FileError(503, "Photos and files are read by Claude: set ANTHROPIC_API_KEY on the server to use them.")
    info = await asyncio.to_thread(check, data, name)
    try:
        claude_id, expires = await get_provider("anthropic").upload(data, name, info["mime"])
    except LLMError as e:
        raise FileError(502, str(e)) from e
    fid = uuid.uuid4().hex
    small = thumb if info["kind"] == "image" and len(thumb) <= MAX_THUMB and _THUMB.fullmatch(thumb) else ""
    store.execute("INSERT INTO chat_files (id, user_email, conversation_id, name, kind, way, claude_id, expires_at, thumb, "
                  "created_at) VALUES (%s,%s,'',%s,%s,%s,%s,%s,%s,%s)",
                  (fid, email, name, info["kind"], info["way"], claude_id, expires, small, time.time()))
    await erase(drop_old_unsent())
    return {"id": fid, "name": name, "kind": info["kind"]}


def find(ids: list[str], email: str, conv_id: str | None = None) -> list[dict]:
    """The files to send with a question, in the order given: the person's own, new or from this same chat (asking
    again after an answer failed)."""
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_FILES:
        raise FileError(400, f"Up to {MAX_FILES} files can go with one question.")
    if not ids:
        return []
    found = {r["id"]: r for r in store.rows(
        "SELECT id, name, kind, way, claude_id, expires_at FROM chat_files WHERE id = ANY(%s) AND user_email=%s "
        "AND conversation_id = ANY(%s)", (ids, email, ["", conv_id or ""]))}
    if len(found) < len(ids):
        raise FileError(400, "A file is no longer available. Remove it and add it again.")
    return [found[i] for i in ids]


def bind(files: list[dict], conv_id: str) -> list[dict]:
    """These files now belong to this chat. Returns what is saved with the message (without Claude's ids)."""
    for f in files:
        store.execute("UPDATE chat_files SET conversation_id=%s WHERE id=%s", (conv_id, f["id"]))
    return [{k: f[k] for k in ("id", "name", "kind")} for f in files]


def of_chat(conv_id: str) -> dict[str, dict]:
    return {r["id"]: r for r in store.rows(
        "SELECT id, name, kind, way, claude_id, expires_at, thumb FROM chat_files WHERE conversation_id=%s", (conv_id,))}


def with_thumbs(messages: list[dict], conv_id: str) -> None:
    """Puts each photo's small picture into the saved messages (meta already read from JSON), for showing the chat."""
    if any(m["meta"].get("files") for m in messages):
        known = of_chat(conv_id)
        for m in messages:
            for f in m["meta"].get("files") or []:
                f["thumb"] = (known.get(f["id"]) or {}).get("thumb", "")


def again(message: dict, known: dict[str, dict]) -> list[dict]:
    """The files of a saved question, ready for the model again (after a server restart)."""
    try:
        listed = json.loads(message.get("meta") or "{}").get("files") or []
    except ValueError:
        return []
    return [{k: v for k, v in known[f["id"]].items() if k != "thumb"} for f in listed if f.get("id") in known]


# ---- removing them ----------------------------------------------------------------------------------------------

def drop_unsent(fid: str, email: str) -> list[str]:
    """Takes a file off that was not sent yet. Returns Claude's id for erase(), or nothing if it is not theirs."""
    rows = store.rows("SELECT claude_id FROM chat_files WHERE id=%s AND user_email=%s AND conversation_id=''", (fid, email))
    if rows:
        store.execute("DELETE FROM chat_files WHERE id=%s", (fid,))
    return [r["claude_id"] for r in rows]


def drop_old_unsent() -> list[str]:
    """Forgets files that were added but never sent (the page was closed). Returns Claude's ids for erase()."""
    return [r["claude_id"] for r in store.rows(
        "DELETE FROM chat_files WHERE conversation_id='' AND created_at < %s RETURNING claude_id",
        (time.time() - UNSENT_KEPT,))]


def drop_chat(conv_id: str) -> list[str]:
    ids = [f["claude_id"] for f in of_chat(conv_id).values()]
    store.execute("DELETE FROM chat_files WHERE conversation_id=%s", (conv_id,))
    return ids


async def erase(claude_ids: list[str]) -> None:
    """Deletes the files from Claude's file store. If that fails they still end by themselves (KEEP_FILES)."""
    for cid in claude_ids:
        try:
            await get_provider("anthropic").remove(cid)
        except Exception as e:  # noqa: BLE001 - nobody is waiting for this
            log.warning("Could not delete a chat file from Claude's store: %s", type(e).__name__)
