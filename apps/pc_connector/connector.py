"""BSM Connector: lets BSM AI read files and run listed tasks on this office PC,
and, only when config.toml turns it on, see and use its screen (screen.py).

The PC dials out to BSM AI (it never opens a port). Only what config.toml allows is
reachable: named folders (read-only) and named tasks (each run is approved in the chat).

Run:  python connector.py            (uses config.toml next to this file)
      python connector.py other.toml
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
import re
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import opener as opener_mod  # noqa: E402
import screen as screen_mod  # noqa: E402

VERSION = "1"
MAX_LIST = 500
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 200
MAX_CHARS = 20_000
MAX_TASK_SECONDS = 300
MAX_OUTPUT_FILES = 3
MAX_OUTPUT_FILE_BYTES = 10 * 1024 * 1024
PREVIEW_ROWS = 50
PING_SECONDS = 30
BACKOFF_MAX = 60
TEXT_EXT = {".txt", ".md", ".log", ".json", ".xml", ".ini", ".html", ".htm", ".tsv"}
EXCEL_EXT = {".xlsx", ".xlsm"}
NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
TEXT_INPUT = re.compile(r"[\w .,/:@()\-]{1,100}")
DATE_INPUT = re.compile(r"\d{4}-\d{2}-\d{2}")
FORBIDDEN = set('&|<>^%"`!\r\n')  # characters cmd.exe treats specially: never passed to a task

log = logging.getLogger("bsm.connector")


class ConnectorError(Exception):
    """A refusal or failure the chat should see, in plain words."""


@dataclass
class TaskInput:
    name: str
    kind: str = "text"  # text | date | choice
    choices: list[str] | None = None
    pattern: str | None = None


@dataclass
class Task:
    name: str
    description: str
    command: list[str]
    inputs: list[TaskInput] = field(default_factory=list)
    timeout: int = 60
    output_folder: Path | None = None


@dataclass
class Config:
    server: str
    key: str
    pc_name: str
    folders: dict[str, Path]
    tasks: dict[str, Task]
    log_file: Path | None = None
    screen: "screen_mod.Screen | None" = None  # None unless [screen] enabled = true
    opener: "opener_mod.Opener | None" = None  # quick open commands: only the desktop app turns them on


# ---- config ---------------------------------------------------------------------------

DEFAULT_SERVER = "wss://bsm-ai.onrender.com/api/pc/connect"
KEY_SHAPE = re.compile(r"bsmpc_[A-Za-z0-9_-]{1,100}")


def first_run_config(path: Path, ask=input, pc_name: str | None = None) -> None:
    """No config.toml yet (a staff member's own PC): ask for the key once and write a config with
    screen control on and no folders. An existing config is never touched."""
    path = Path(path)
    if path.exists():
        return
    print("BSM AI Computer control: pehli baar setup.")
    print("Connectors page pe 'Mera PC jodo' se mili key yahan paste karo (right-click = paste), phir Enter.")
    while True:
        try:
            key = ask("Key: ").strip().strip("'\"").strip()
        except EOFError:  # no window to type in (e.g. Task Scheduler before the first setup)
            raise ConnectorError("config.toml nahi hai: start-connector.bat pe double-click karke key daalo")
        if KEY_SHAPE.fullmatch(key):
            break
        print("Ye key sahi nahi lagti. Key bsmpc_ se shuru hoti hai. Dobara paste karo.")
    name = (pc_name if pc_name is not None else os.environ.get("COMPUTERNAME", "Mera PC")) or "Mera PC"
    path.write_text(
        "# BSM Connector ki settings (pehli baar chalne pe bani).\n"
        f"server = {json.dumps(DEFAULT_SERVER)}\n"
        "# Ye key password jaisi hai: kisi ko mat bhejo.\n"
        f"key = {json.dumps(key)}\n"
        f"pc_name = {json.dumps(name[:80], ensure_ascii=False)}\n\n"
        "# BSM AI sirf in folders ki files padh sakta hai (abhi koi nahi). Example: Reports = 'D:\\Reports'\n"
        "[folders]\n\n"
        "# Screen control: BSM AI har sawaal pe approval ke baad is PC ki screen dekh aur chala sakta hai.\n"
        "# Mouse hilate hi ruk jaata hai. Band karna ho to false karo.\n"
        "[screen]\nenabled = true\n",
        encoding="utf-8")
    print(f"Config ban gayi: {path}")


def load_config(path: Path) -> Config:
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConnectorError(f"config.toml padh nahi paaye: {e}")
    server = str(raw.get("server", ""))
    local = server.startswith(("ws://127.0.0.1", "ws://localhost"))
    if not (server.startswith("wss://") or local):
        raise ConnectorError("server wss:// se shuru hona chahiye (jaise wss://bsm-ai.onrender.com/api/pc/connect)")
    key = str(raw.get("key", ""))
    if not key.startswith("bsmpc_"):
        raise ConnectorError("key galat hai: Connectors page pe 'Mera PC jodo' ya 'Add office PC' se mili key daalo (bsmpc_ se shuru)")
    folders = {str(k): Path(v) for k, v in (raw.get("folders") or {}).items()}
    tasks: dict[str, Task] = {}
    for name, t in (raw.get("tasks") or {}).items():
        if not NAME.fullmatch(name):
            raise ConnectorError(f"task naam '{name}' chhote angrezi akshar, number aur _ mein ho")
        command = t.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
            raise ConnectorError(f"task '{name}': command ek list honi chahiye, jaise [\"C:\\\\Tools\\\\export.exe\", \"{{date}}\"]")
        timeout = int(t.get("timeout", 60))
        if not 1 <= timeout <= MAX_TASK_SECONDS:
            raise ConnectorError(f"task '{name}': timeout 1 se {MAX_TASK_SECONDS} second ke beech ho")
        inputs = []
        for i in t.get("inputs") or []:
            ti = TaskInput(str(i.get("name", "")), str(i.get("kind", "text")), i.get("choices"), i.get("pattern"))
            if not NAME.fullmatch(ti.name) or ti.kind not in ("text", "date", "choice"):
                raise ConnectorError(f"task '{name}': input '{ti.name}' theek nahi (kind: text, date ya choice)")
            if ti.kind == "choice" and not ti.choices:
                raise ConnectorError(f"task '{name}': input '{ti.name}' ke choices do")
            inputs.append(ti)
        out = t.get("output_folder")
        tasks[name] = Task(name, str(t.get("description", name))[:300], command, inputs, timeout, Path(out) if out else None)
    log_file = Path(raw["log_file"]) if raw.get("log_file") else Path(path).with_name("connector.log")
    screen = None
    if (raw.get("screen") or {}).get("enabled") is True:
        try:
            screen = screen_mod.Screen()
        except Exception as e:
            raise ConnectorError(f"screen control chalu nahi hua ({type(e).__name__}: {e}). requirements.txt dobara install karo.")
    return Config(server, key, str(raw.get("pc_name") or os.environ.get("COMPUTERNAME", "Office PC"))[:80],
                  folders, tasks, log_file, screen)


# ---- folders --------------------------------------------------------------------------

def safe_path(cfg: Config, folder: str, rel: str = "") -> Path:
    """A path inside one allowed folder, or a refusal. Links that lead outside are refused too."""
    if folder not in cfg.folders:
        raise ConnectorError(f"'{folder}' naam ka folder allowed nahi. Allowed: {', '.join(cfg.folders) or 'koi nahi'}")
    rel = str(rel or "").strip()
    win = PureWindowsPath(rel)
    if rel and (win.is_absolute() or win.drive or win.root or rel.startswith(("/", "\\"))):
        raise ConnectorError("Poora path nahi chalega: folder ke andar ka path do (jaise 'April/sales.xlsx')")
    base = cfg.folders[folder].resolve()
    target = (base / rel).resolve()
    if target != base and not target.is_relative_to(base):
        raise ConnectorError("Folder ke bahar ka path allowed nahi")
    return target


def _stat(p: Path) -> dict:
    st = p.stat()
    return {"name": p.name, "type": "folder" if p.is_dir() else "file", "size": st.st_size if p.is_file() else None,
            "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes")}


def list_files(cfg: Config, folder: str, subpath: str = "", pattern: str = "*") -> dict:
    where = safe_path(cfg, folder, subpath)
    if not where.is_dir():
        raise ConnectorError("Ye folder nahi mila")
    pattern = str(pattern or "*")
    if "/" in pattern or "\\" in pattern or ".." in pattern:
        raise ConnectorError("pattern sirf naam ka ho, jaise '*.xlsx'")
    entries, truncated = [], False
    for p in sorted(where.glob(pattern), key=lambda x: (not x.is_dir(), x.name.lower())):
        try:
            if p.resolve() != where and not p.resolve().is_relative_to(cfg.folders[folder].resolve()):
                continue  # a link that leads outside: not shown
            if len(entries) >= MAX_LIST:
                truncated = True
                break
            entries.append(_stat(p))
        except OSError:
            continue
    return {"folder": folder, "path": subpath or "", "entries": entries, "truncated": truncated}


# ---- reading --------------------------------------------------------------------------

def _cell(v):
    if isinstance(v, datetime):
        return v.isoformat(timespec="minutes") if v.hour or v.minute else v.date().isoformat()
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def _table(rows_iter, max_rows: int) -> dict:
    columns, rows, truncated = None, [], False
    for r in rows_iter:
        r = [_cell(v) for v in r]
        if columns is None:
            columns = ["" if v is None else str(v) for v in r]
            continue
        if not any(v not in (None, "") for v in r):
            continue
        if len(rows) >= max_rows:
            truncated = True
            break
        rows.append(r)
    return {"columns": columns or [], "rows": rows, "truncated": truncated}


def read_path(p: Path, sheet: str | None = None, max_rows: int = MAX_ROWS, max_chars: int = MAX_CHARS) -> dict:
    if not p.is_file():
        raise ConnectorError("Ye file nahi mili")
    if p.stat().st_size > MAX_FILE_BYTES:
        raise ConnectorError(f"File bahut badi hai ({p.stat().st_size // 1024} KB); {MAX_FILE_BYTES // (1024 * 1024)} MB tak padh sakte hain")
    max_rows = max(1, min(int(max_rows or MAX_ROWS), MAX_ROWS))
    ext = p.suffix.lower()
    if ext == ".csv":
        text = p.read_bytes().decode("utf-8-sig", errors="replace")
        return {"kind": "csv", "name": p.name, **_table(csv.reader(io.StringIO(text)), max_rows)}
    if ext in EXCEL_EXT:
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            names = wb.sheetnames
            if sheet and sheet not in names:
                raise ConnectorError(f"'{sheet}' sheet nahi mili. Sheets: {', '.join(names)}")
            ws = wb[sheet or names[0]]
            return {"kind": "excel", "name": p.name, "sheet": ws.title, "sheets": names,
                    **_table(ws.iter_rows(values_only=True), max_rows)}
        finally:
            wb.close()
    if ext == ".pdf":
        from pypdf import PdfReader
        parts, size = [], 0
        for page in PdfReader(str(p)).pages:
            t = page.extract_text() or ""
            parts.append(t)
            size += len(t)
            if size > max_chars:
                break
        text = "\n".join(parts)
        return {"kind": "pdf", "name": p.name, "text": text[:max_chars], "truncated": len(text) > max_chars}
    if ext in TEXT_EXT:
        text = p.read_bytes().decode("utf-8", errors="replace")
        return {"kind": "text", "name": p.name, "text": text[:max_chars], "truncated": len(text) > max_chars}
    if ext == ".xls":
        raise ConnectorError("Purani .xls file type nahi padh sakte: Excel me .xlsx me save karke dobara poochho")
    raise ConnectorError(f"Ye file type ({ext or 'bina extension'}) nahi padh sakte: csv, xlsx, pdf, txt chalte hain")


def read_file(cfg: Config, folder: str, path: str, sheet: str | None = None, max_rows: int = MAX_ROWS) -> dict:
    return read_path(safe_path(cfg, folder, path), sheet, max_rows)


# ---- tasks ----------------------------------------------------------------------------

def _check_input(task: Task, ti: TaskInput, value) -> str:
    v = str(value if value is not None else "").strip()
    if not v:
        raise ConnectorError(f"Task '{task.name}' ke liye '{ti.name}' chahiye")
    if any(ch in FORBIDDEN for ch in v):
        raise ConnectorError(f"'{ti.name}' mein ye nishaan allowed nahi: & | < > ^ % \" ` !")
    if ti.kind == "choice":
        if v not in ti.choices:
            raise ConnectorError(f"'{ti.name}' = '{v}' allowed nahi. Inme se chuno: {', '.join(ti.choices)}")
    elif ti.kind == "date":
        if not DATE_INPUT.fullmatch(v):
            raise ConnectorError(f"'{ti.name}' date YYYY-MM-DD mein do")
        datetime.strptime(v, "%Y-%m-%d")
    elif not re.fullmatch(ti.pattern or TEXT_INPUT.pattern, v):
        raise ConnectorError(f"'{ti.name}' = '{v}' is task ke format mein nahi")
    return v


def _snapshot(folder: Path | None) -> dict[Path, float]:
    if not folder or not folder.is_dir():
        return {}
    return {p: p.stat().st_mtime for p in folder.iterdir() if p.is_file()}


def run_task(cfg: Config, task: str, inputs: dict | None) -> dict:
    t = cfg.tasks.get(str(task))
    if not t:
        raise ConnectorError(f"'{task}' naam ka task is PC pe nahi. Tasks: {', '.join(cfg.tasks) or 'koi nahi'}")
    inputs = dict(inputs or {})
    extra = set(inputs) - {i.name for i in t.inputs}
    if extra:
        raise ConnectorError(f"Task '{t.name}' ye input nahi leta: {', '.join(sorted(extra))}")
    values = {i.name: _check_input(t, i, inputs.get(i.name)) for i in t.inputs}
    argv = []
    for part in t.command:
        for k, v in values.items():
            part = part.replace("{" + k + "}", v)
        argv.append(part)
    before = _snapshot(t.output_folder)
    started = time.monotonic()
    try:
        done = subprocess.run(argv, shell=False, capture_output=True, timeout=t.timeout, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ConnectorError(f"Task '{t.name}' {t.timeout} second mein poora nahi hua, isliye rok diya")
    except OSError as e:
        raise ConnectorError(f"Task '{t.name}' chalu nahi hua: {e.strerror or e}")
    out = (done.stdout or b"").decode("utf-8", errors="replace") + (done.stderr or b"").decode("utf-8", errors="replace")
    files = []
    after = _snapshot(t.output_folder)
    new = sorted((p for p, m in after.items() if before.get(p) != m), key=lambda p: after[p], reverse=True)
    for p in new[:MAX_OUTPUT_FILES]:
        item = {"name": p.name, "size": p.stat().st_size, "preview": None}
        if item["size"] <= MAX_OUTPUT_FILE_BYTES:
            try:
                item["preview"] = read_path(p, max_rows=PREVIEW_ROWS, max_chars=5000)
            except ConnectorError as e:
                item["note"] = str(e)
        files.append(item)
    return {"task": t.name, "exit_code": done.returncode, "seconds": round(time.monotonic() - started, 1),
            "output": out[-MAX_CHARS:], "output_truncated": len(out) > MAX_CHARS, "output_files": files}


# ---- what the server sees -------------------------------------------------------------------

def tool_list(cfg: Config) -> list[dict]:
    names = sorted(cfg.folders)
    folder = {"type": "string", "enum": names, "description": "Allowed folder ka naam"}
    tools = [
        {"name": "list_files", "read_only": True,
         "description": f"Office PC ({cfg.pc_name}) ke allowed folder ki files ki list. Folders: {', '.join(names)}",
         "input_schema": {"type": "object", "required": ["folder"], "properties": {
             "folder": folder,
             "subpath": {"type": "string", "description": "Folder ke andar ka sub-folder (khaali = folder khud)"},
             "pattern": {"type": "string", "description": "Naam ka pattern, jaise *.xlsx"}}}},
        {"name": "read_file", "read_only": True,
         "description": f"Office PC ({cfg.pc_name}) ki file padho: csv, xlsx (sheet chuno), pdf, txt. Max {MAX_ROWS} rows.",
         "input_schema": {"type": "object", "required": ["folder", "path"], "properties": {
             "folder": folder,
             "path": {"type": "string", "description": "Folder ke andar file ka path, jaise April/sales.xlsx"},
             "sheet": {"type": "string", "description": "Excel sheet ka naam (khaali = pehli sheet)"},
             "max_rows": {"type": "integer", "description": f"Kitni rows (max {MAX_ROWS})"}}}},
    ]
    if cfg.tasks:
        lines = []
        for t in cfg.tasks.values():
            ins = ", ".join(f"{i.name} ({'/'.join(i.choices) if i.kind == 'choice' else i.kind})" for i in t.inputs)
            lines.append(f"{t.name}: {t.description}" + (f" [inputs: {ins}]" if ins else ""))
        tools.append({"name": "run_task", "read_only": False,
                      "description": "Office PC pe pehle se tay kiya hua kaam chalao (user se approval lega). " + "; ".join(lines),
                      "input_schema": {"type": "object", "required": ["task"], "properties": {
                          "task": {"type": "string", "enum": sorted(cfg.tasks)},
                          "inputs": {"type": "object", "description": "Task ke inputs, naam: value"}}}})
    if cfg.opener:
        tools += open_tools(cfg.opener)
    return tools


OPEN_TOOLS = ("open_app", "find_files", "open_file", "open_url")


def open_tools(op: "opener_mod.Opener") -> list[dict]:
    apps = sorted(op.apps())
    shown = ", ".join(apps[:60]) + (" ..." if len(apps) > 60 else "")

    def text(d: str) -> dict:
        return {"type": "string", "description": d}

    return [
        {"name": "open_app", "read_only": True,
         "description": f"Is PC pe koi app kholo, naam se (jaise notepad, excel). Apps: {shown}",
         "input_schema": {"type": "object", "required": ["name"], "properties": {"name": text("App ka naam")}}},
        {"name": "find_files", "read_only": True,
         "description": "Desktop, Documents, Downloads mein naam se documents dhoondo (xlsx, csv, docx, pdf, txt, pptx, "
                        "jpg, png). Max 20, naye pehle.",
         "input_schema": {"type": "object", "required": ["query"], "properties": {"query": text("File ke naam ka hissa")}}},
        {"name": "open_file", "read_only": True,
         "description": "find_files se mili file uske apne app mein kholo (sirf Desktop, Documents, Downloads ki documents).",
         "input_schema": {"type": "object", "required": ["path"], "properties": {"path": text("find_files ka diya poora path")}}},
        {"name": "open_url", "read_only": False,
         "description": "Is PC ke browser mein ek website kholo (sirf http/https). Person se pehle poochha jaata hai.",
         "input_schema": {"type": "object", "required": ["url"], "properties": {"url": text("Poora address, https://...")}}},
    ]


def hello(cfg: Config) -> dict:
    msg = {"type": "hello", "version": VERSION, "pc": cfg.pc_name, "tools": tool_list(cfg)}
    if cfg.screen:
        w, h = cfg.screen.b.size()
        msg["screen"] = {"width": w, "height": h, "off": screen_mod.OFF}
    return msg


async def handle(cfg: Config, msg: dict) -> dict | None:
    """Answer one message from the server; None when there is nothing to answer."""
    if msg.get("type") != "call":
        return None
    call_id, tool, args = msg.get("id"), msg.get("tool"), msg.get("args") or {}
    started = time.monotonic()
    try:
        if not isinstance(args, dict):
            raise ConnectorError("args galat hain")
        if tool == "list_files":
            result = await asyncio.to_thread(list_files, cfg, args.get("folder", ""), args.get("subpath", ""), args.get("pattern", "*"))
        elif tool == "read_file":
            result = await asyncio.to_thread(read_file, cfg, args.get("folder", ""), args.get("path", ""), args.get("sheet"),
                                             args.get("max_rows") or MAX_ROWS)
        elif tool == "run_task" and cfg.tasks:
            result = await asyncio.to_thread(run_task, cfg, args.get("task", ""), args.get("inputs"))
        elif tool in OPEN_TOOLS and cfg.opener:
            arg = {"open_app": "name", "find_files": "query", "open_file": "path", "open_url": "url"}[tool]
            try:
                result = await asyncio.to_thread(getattr(cfg.opener, tool), str(args.get(arg, "")))
            except opener_mod.OpenError as e:
                raise ConnectorError(str(e))
        elif tool == "screen" and cfg.screen:
            try:
                result = await asyncio.to_thread(cfg.screen.call, str(args.get("member", "")), args.get("input") or {},
                                                 str(args.get("session", "")))
            except screen_mod.ScreenError as e:
                raise ConnectorError(str(e))
        else:
            raise ConnectorError(f"'{tool}' is PC pe allowed nahi")
        log.info("call %s %s ok (%.1fs)", tool, _brief(args), time.monotonic() - started)
        return {"type": "result", "id": call_id, "result": result}
    except ConnectorError as e:
        log.info("call %s %s refused: %s", tool, _brief(args), e)
        return {"type": "error", "id": call_id, "error": str(e)}
    except Exception as e:  # never crash the link for one bad file
        log.exception("call %s failed", tool)
        return {"type": "error", "id": call_id, "error": f"PC pe galti hui ({type(e).__name__})"}


def _brief(args) -> str:
    if not isinstance(args, dict):
        return ""
    if "member" in args:  # screen: the action only, never typed text
        return f"member={args['member']}"
    if "url" in args:  # a URL can carry private data: log only the site
        return f"site={urlsplit(str(args['url'])).hostname or '?'}"
    return " ".join(f"{k}={str(v)[:60]}" for k, v in args.items()
                    if k in ("folder", "subpath", "path", "task", "sheet", "name", "query"))


# ---- the link -------------------------------------------------------------------------

async def _session(cfg: Config, ws) -> None:
    await ws.send(json.dumps(hello(cfg)))
    log.info("BSM AI se jud gaye (%s)", cfg.server.split("/api")[0])

    async def ping():
        while True:
            await asyncio.sleep(PING_SECONDS)
            await ws.send(json.dumps({"type": "ping"}))

    async def answer(msg):
        reply = await handle(cfg, msg)
        if reply is not None:
            await ws.send(json.dumps(reply, default=str))

    pinger = asyncio.create_task(ping())
    running: set[asyncio.Task] = set()
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                t = asyncio.create_task(answer(msg))
                running.add(t)
                t.add_done_callback(running.discard)
    finally:
        pinger.cancel()
        for t in running:
            t.cancel()


async def run_forever(cfg: Config) -> str:
    """Stay connected; reconnect after drops (1 s, doubling to 60 s). Returns why it stopped for good."""
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidStatus

    delay = 1
    while True:
        try:
            async with connect(cfg.server, additional_headers={"Authorization": f"Bearer {cfg.key}"},
                               ping_interval=PING_SECONDS, ping_timeout=PING_SECONDS,
                               close_timeout=min(10, PING_SECONDS), max_size=2 ** 22) as ws:
                delay = 1
                await _session(cfg, ws)
                code = ws.close_code
        except InvalidStatus as e:
            if e.response.status_code in (401, 403):
                log.error("BSM AI ne ye key nahi maani (galat ya hata di gayi). Connectors page se nayi key lo.")
                return "refused"
            log.warning("BSM AI ne jawab diya %s; %s second baad dobara", e.response.status_code, delay)
            code = None
        except ConnectionClosed as e:
            code = e.rcvd.code if e.rcvd else None
        except (OSError, asyncio.TimeoutError) as e:
            log.warning("BSM AI tak nahi pahunche (%s); %s second baad dobara", e, delay)
            code = None
        if code == 4401:
            log.error("Ye office PC Connectors page se hata diya gaya. Connector band.")
            return "refused"
        if code == 4000:
            log.error("Isi key se doosra connector jud gaya. Ek key ek hi PC pe chalao. Ye connector band.")
            return "replaced"
        await asyncio.sleep(delay)
        delay = min(delay * 2, BACKOFF_MAX)


def setup_logging(cfg: Config) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    root = logging.getLogger("bsm")
    root.setLevel(logging.INFO)
    out = logging.StreamHandler()
    out.setFormatter(fmt)
    root.addHandler(out)
    if cfg.log_file:
        f = RotatingFileHandler(cfg.log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        f.setFormatter(fmt)
        root.addHandler(f)


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("config.toml")
    try:
        first_run_config(path)
        cfg = load_config(path)
    except ConnectorError as e:
        print(f"Config mein galti: {e}", file=sys.stderr)
        return 2
    setup_logging(cfg)
    missing = [n for n, p in cfg.folders.items() if not p.is_dir()]
    if missing:
        log.warning("Ye folders is PC pe nahi mile: %s", ", ".join(missing))
    log.info("BSM Connector %s chalu: %d folders, %d tasks", VERSION, len(cfg.folders), len(cfg.tasks))
    try:
        asyncio.run(run_forever(cfg))
    except KeyboardInterrupt:
        pass
    return 0  # a deliberate stop (key removed or used elsewhere): Task Scheduler must not restart it


if __name__ == "__main__":
    sys.exit(main())
