"""BSM Connector (runs on the office PC): folder safety, file reading, tasks, and the link protocol."""

import asyncio
import csv
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import connector as c  # noqa: E402

PY = sys.executable


def make_cfg(tmp_path, tasks: str = "") -> c.Config:
    docs = tmp_path / "docs"
    (docs / "sub").mkdir(parents=True, exist_ok=True)
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (tmp_path / "secret.txt").write_text("private", encoding="utf-8")
    toml = f"""
server = "ws://127.0.0.1:1/api/pc/connect"
key = "bsmpc_test"
pc_name = "TEST-PC"

[folders]
Docs = {json.dumps(str(docs))}
{tasks.replace("OUT", json.dumps(str(out)))}
"""
    p = tmp_path / "config.toml"
    p.write_text(toml, encoding="utf-8")
    return c.load_config(p)


ECHO_TASK = f"""
[tasks.echo]
description = "Naam bolo"
command = [{json.dumps(PY)}, "-c", "import sys; print('hello', sys.argv[1])", "{{name}}"]
timeout = 20
[[tasks.echo.inputs]]
name = "name"
kind = "text"

[tasks.report]
description = "Report banao"
command = [{json.dumps(PY)}, "-c", "import sys, pathlib; pathlib.Path(sys.argv[1], 'report.csv').write_text('party,amount\\\\nA,10\\\\n')", OUT]
timeout = 20
output_folder = OUT
[[tasks.report.inputs]]
name = "month"
kind = "choice"
choices = ["Apr", "May"]

[tasks.slow]
description = "Dheema"
command = [{json.dumps(PY)}, "-c", "import time; time.sleep(10)"]
timeout = 1
"""


# ---- folder safety ------------------------------------------------------------------

def test_safe_path_refuses_dotdot_absolute_and_unknown_folder(tmp_path):
    cfg = make_cfg(tmp_path)
    assert c.safe_path(cfg, "Docs", "sub") == (tmp_path / "docs" / "sub").resolve()
    for bad in ["../secret.txt", "sub/../../secret.txt", str(tmp_path / "secret.txt"), "C:\\Windows", "\\\\server\\share"]:
        with pytest.raises(c.ConnectorError):
            c.safe_path(cfg, "Docs", bad)
    with pytest.raises(c.ConnectorError, match="[Ff]older"):
        c.safe_path(cfg, "Windows", "")


def test_safe_path_refuses_link_out(tmp_path):
    cfg = make_cfg(tmp_path)
    link = tmp_path / "docs" / "out_link"
    try:
        os.symlink(tmp_path, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        import subprocess  # Windows without admin: a junction does the same thing
        if os.name != "nt" or subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(tmp_path)],
                                             capture_output=True).returncode != 0:
            pytest.skip("links not allowed here")
    with pytest.raises(c.ConnectorError):
        c.safe_path(cfg, "Docs", "out_link/secret.txt")
    with pytest.raises(c.ConnectorError):
        c.read_file(cfg, "Docs", "out_link/secret.txt")
    assert "out_link" not in [e["name"] for e in c.list_files(cfg, "Docs")["entries"]]


# ---- listing and reading --------------------------------------------------------------

def test_list_files_limit_and_pattern(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    for i in range(7):
        (tmp_path / "docs" / f"f{i}.csv").write_text("a\n1\n", encoding="utf-8")
    (tmp_path / "docs" / "note.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(c, "MAX_LIST", 5)
    out = c.list_files(cfg, "Docs")
    assert len(out["entries"]) == 5 and out["truncated"] is True
    assert {"name", "type", "size", "modified"} <= set(out["entries"][0])
    only = c.list_files(cfg, "Docs", pattern="*.txt")
    assert [e["name"] for e in only["entries"]] == ["note.txt"]
    assert out["entries"][0] == {**out["entries"][0], "name": "sub", "type": "folder", "size": None}


def test_read_csv_excel_text_limits(tmp_path):
    cfg = make_cfg(tmp_path)
    with open(tmp_path / "docs" / "sales.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["party", "amount"])
        for i in range(300):
            w.writerow([f"P{i}", i])
    r = c.read_file(cfg, "Docs", "sales.csv")
    assert r["kind"] == "csv" and r["columns"] == ["party", "amount"]
    assert len(r["rows"]) == 200 and r["truncated"] is True
    assert len(c.read_file(cfg, "Docs", "sales.csv", max_rows=5)["rows"]) == 5

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Stock"
    ws.append(["item", "qty"])
    ws.append(["Silk", 12])
    wb.create_sheet("Other").append(["x"])
    wb.save(tmp_path / "docs" / "stock.xlsx")
    x = c.read_file(cfg, "Docs", "stock.xlsx")
    assert x["kind"] == "excel" and x["sheet"] == "Stock" and x["sheets"] == ["Stock", "Other"]
    assert x["columns"] == ["item", "qty"] and x["rows"] == [["Silk", 12]]
    assert c.read_file(cfg, "Docs", "stock.xlsx", sheet="Other")["columns"] == ["x"]
    with pytest.raises(c.ConnectorError, match="[Ss]heet"):
        c.read_file(cfg, "Docs", "stock.xlsx", sheet="Nahi")

    (tmp_path / "docs" / "long.txt").write_text("a" * 30000, encoding="utf-8")
    t = c.read_file(cfg, "Docs", "long.txt")
    assert t["kind"] == "text" and len(t["text"]) == 20000 and t["truncated"] is True

    (tmp_path / "docs" / "app.exe").write_bytes(b"MZ")
    with pytest.raises(c.ConnectorError, match="type"):
        c.read_file(cfg, "Docs", "app.exe")


def test_read_file_too_big(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    (tmp_path / "docs" / "big.txt").write_text("a" * 100, encoding="utf-8")
    monkeypatch.setattr(c, "MAX_FILE_BYTES", 50)
    with pytest.raises(c.ConnectorError, match="too big"):
        c.read_file(cfg, "Docs", "big.txt")
    with pytest.raises(c.ConnectorError, match="not found"):
        c.read_file(cfg, "Docs", "missing.txt")


# ---- tasks -------------------------------------------------------------------------

def test_task_runs_with_inputs_no_shell(tmp_path):
    cfg = make_cfg(tmp_path, ECHO_TASK)
    r = c.run_task(cfg, "echo", {"name": "Raju"})
    assert r["exit_code"] == 0 and "hello Raju" in r["output"]


def test_task_input_rejected(tmp_path):
    cfg = make_cfg(tmp_path, ECHO_TASK)
    for bad in [{"name": "a & del *"}, {"name": "x|y"}, {"name": '"q"'}, {"name": "%PATH%"}, {"name": "a\nb"}]:
        with pytest.raises(c.ConnectorError):
            c.run_task(cfg, "echo", bad)
    with pytest.raises(c.ConnectorError, match="name"):
        c.run_task(cfg, "echo", {})
    with pytest.raises(c.ConnectorError):
        c.run_task(cfg, "echo", {"name": "ok", "extra": "1"})
    with pytest.raises(c.ConnectorError, match="Jun"):
        c.run_task(cfg, "report", {"month": "Jun"})
    with pytest.raises(c.ConnectorError, match="task"):
        c.run_task(cfg, "format_c", {})


def test_task_timeout_kills(tmp_path):
    cfg = make_cfg(tmp_path, ECHO_TASK)
    with pytest.raises(c.ConnectorError, match="1 second"):
        c.run_task(cfg, "slow", {})


def test_task_output_file_preview(tmp_path):
    cfg = make_cfg(tmp_path, ECHO_TASK)
    r = c.run_task(cfg, "report", {"month": "Apr"})
    assert r["exit_code"] == 0
    f = r["output_files"][0]
    assert f["name"] == "report.csv" and f["preview"]["columns"] == ["party", "amount"]


def test_config_refuses_long_timeout_and_bad_key(tmp_path):
    with pytest.raises(c.ConnectorError, match="300"):
        make_cfg(tmp_path, f"""
[tasks.x]
description = "x"
command = [{json.dumps(PY)}]
timeout = 900
""")
    p = tmp_path / "bad.toml"
    p.write_text('server = "ws://127.0.0.1:1/x"\nkey = "abc"\n[folders]\n', encoding="utf-8")
    with pytest.raises(c.ConnectorError, match="key"):
        c.load_config(p)


def test_tool_list_hides_run_task_without_tasks(tmp_path):
    names = [t["name"] for t in c.tool_list(make_cfg(tmp_path))]
    assert names == ["list_files", "read_file"]
    tl = c.tool_list(make_cfg(tmp_path, ECHO_TASK))
    run = next(t for t in tl if t["name"] == "run_task")
    assert run["read_only"] is False and set(run["input_schema"]["properties"]["task"]["enum"]) == {"echo", "report", "slow"}
    assert next(t for t in tl if t["name"] == "list_files")["input_schema"]["properties"]["folder"]["enum"] == ["Docs"]


def test_handle_call_and_error(tmp_path):
    cfg = make_cfg(tmp_path)
    (tmp_path / "docs" / "a.txt").write_text("hi", encoding="utf-8")
    ok = asyncio.run(c.handle(cfg, {"type": "call", "id": "1", "tool": "read_file", "args": {"folder": "Docs", "path": "a.txt"}}))
    assert ok == {"type": "result", "id": "1", "result": {"kind": "text", "text": "hi", "truncated": False, "name": "a.txt"}}
    bad = asyncio.run(c.handle(cfg, {"type": "call", "id": "2", "tool": "read_file", "args": {"folder": "Docs", "path": "../secret.txt"}}))
    assert bad["type"] == "error" and bad["id"] == "2" and "private" not in bad["error"]
    unknown = asyncio.run(c.handle(cfg, {"type": "call", "id": "3", "tool": "shell", "args": {}}))
    assert unknown["type"] == "error"
    assert asyncio.run(c.handle(cfg, {"type": "pong"})) is None


def test_tool_list_with_opener(tmp_path):
    import opener
    cfg = make_cfg(tmp_path)
    cfg.opener = opener.Opener([], [tmp_path / "docs"], launch=lambda p: None, browse=lambda u: None)
    tools = {t["name"]: t for t in c.tool_list(cfg)}
    assert set(c.OPEN_TOOLS) <= set(tools)
    assert tools["open_url"]["read_only"] is False
    assert all(tools[n]["read_only"] is True for n in ("open_app", "find_files", "open_file"))
    assert "notepad" in tools["open_app"]["description"]


def test_handle_routes_open_app(tmp_path):
    import opener
    launched = []
    cfg = make_cfg(tmp_path)
    cfg.opener = opener.Opener([], [], launch=launched.append, browse=lambda u: None)
    ok = asyncio.run(c.handle(cfg, {"type": "call", "id": "1", "tool": "open_app", "args": {"name": "notepad"}}))
    assert ok == {"type": "result", "id": "1", "result": {"opened": "notepad"}} and launched == ["notepad.exe"]
    bad = asyncio.run(c.handle(cfg, {"type": "call", "id": "2", "tool": "open_url", "args": {"url": "file:///x"}}))
    assert bad["type"] == "error" and "http/https" in bad["error"]


def test_open_tools_refused_without_opener(tmp_path):
    cfg = make_cfg(tmp_path)
    assert not {"open_app", "open_url"} & {t["name"] for t in c.tool_list(cfg)}
    r = asyncio.run(c.handle(cfg, {"type": "call", "id": "1", "tool": "open_app", "args": {"name": "notepad"}}))
    assert r["type"] == "error" and "not allowed" in r["error"]


# ---- the link -------------------------------------------------------------------------

def test_run_forever_talks_protocol(tmp_path):
    from websockets.asyncio.server import serve

    cfg = make_cfg(tmp_path)
    (tmp_path / "docs" / "a.txt").write_text("hi", encoding="utf-8")
    seen = {}

    async def main():
        done = asyncio.get_running_loop().create_future()

        async def server(ws):
            seen["auth"] = ws.request.headers.get("Authorization")
            seen["hello"] = json.loads(await ws.recv())
            await ws.send(json.dumps({"type": "call", "id": "c1", "tool": "list_files", "args": {"folder": "Docs"}}))
            seen["result"] = json.loads(await ws.recv())
            await ws.close(code=4401)
            done.set_result(True)

        async with serve(server, "127.0.0.1", 0) as s:
            port = s.sockets[0].getsockname()[1]
            cfg.server = f"ws://127.0.0.1:{port}/api/pc/connect"
            await asyncio.wait_for(c.run_forever(cfg), 10)  # returns: 4401 means the key was removed
            await done

    asyncio.run(main())
    assert seen["auth"] == "Bearer bsmpc_test"
    assert seen["hello"]["type"] == "hello" and seen["hello"]["pc"] == "TEST-PC"
    assert [t["name"] for t in seen["hello"]["tools"]] == ["list_files", "read_file"]
    assert seen["result"]["id"] == "c1" and "a.txt" in [e["name"] for e in seen["result"]["result"]["entries"]]


def test_stops_when_key_refused(tmp_path):
    from websockets.asyncio.server import serve
    from websockets.http11 import Response
    from websockets.datastructures import Headers

    cfg = make_cfg(tmp_path)

    async def main():
        def refuse(conn, request):
            return Response(403, "Forbidden", Headers())

        async with serve(lambda ws: None, "127.0.0.1", 0, process_request=refuse) as s:
            cfg.server = f"ws://127.0.0.1:{s.sockets[0].getsockname()[1]}/api/pc/connect"
            return await asyncio.wait_for(c.run_forever(cfg), 10)

    assert asyncio.run(main()) == "refused"


def test_silent_server_makes_connector_reconnect(tmp_path, monkeypatch):
    """A link that goes quiet (router restart, half-open TCP) is dropped and dialled again, not kept forever."""
    from websockets.asyncio.server import serve

    cfg = make_cfg(tmp_path)
    monkeypatch.setattr(c, "PING_SECONDS", 0.3)
    connects = []

    async def main():
        async def server(ws):
            connects.append(1)
            await ws.recv()  # hello
            if len(connects) == 1:
                ws.transport.pause_reading()  # stop reading: protocol pings are never answered
                await asyncio.sleep(5)
            else:
                await ws.close(code=4401)

        async with serve(server, "127.0.0.1", 0, ping_interval=None) as s:
            cfg.server = f"ws://127.0.0.1:{s.sockets[0].getsockname()[1]}/api/pc/connect"
            return await asyncio.wait_for(c.run_forever(cfg), 4)

    assert asyncio.run(main()) == "refused" and len(connects) == 2


# ---- first run: a staff member only pastes the key ---------------------------------------

def test_first_run_asks_key_and_writes_config(tmp_path):
    answers = iter(["", "abc", '  "bsmpc_Ab-9_x"  '])
    path = tmp_path / "config.toml"
    c.first_run_config(path, ask=lambda prompt: next(answers), pc_name='RAMESH "PC"')
    raw = __import__("tomllib").loads(path.read_text(encoding="utf-8"))
    assert raw["key"] == "bsmpc_Ab-9_x" and raw["pc_name"] == 'RAMESH "PC"'
    assert raw["server"] == "wss://bsm-ai.onrender.com/api/pc/connect"
    assert raw["screen"]["enabled"] is True and raw["folders"] == {}
    assert next(answers, None) is None  # asked three times


def test_first_run_refuses_key_with_odd_characters(tmp_path):
    answers = iter(['bsmpc_x"\nserver = "ws://evil', "bsmpc_ok"])
    path = tmp_path / "config.toml"
    c.first_run_config(path, ask=lambda prompt: next(answers), pc_name="PC")
    assert "evil" not in path.read_text(encoding="utf-8")


def test_first_run_leaves_existing_config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("key = 'bsmpc_old'\n", encoding="utf-8")
    c.first_run_config(path, ask=lambda prompt: pytest.fail("must not ask"), pc_name="PC")
    assert path.read_text(encoding="utf-8") == "key = 'bsmpc_old'\n"


def test_zip_on_website_matches_files():
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_zip", Path(__file__).resolve().parents[1] / "make-zip.py")
    mz = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mz)
    assert mz.OUT.exists(), "apps/web/public/bsm-pc-connector.zip missing: run python make-zip.py"
    assert mz.build() == mz.OUT.read_bytes(), "zip is out of date: run python make-zip.py"
    import io
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(mz.build())).namelist()
    assert "bsm-pc-connector/connector.py" in names and not any("config.toml" == n.split("/")[-1] for n in names)


def test_first_run_without_a_window_stops_with_a_clear_error(tmp_path):
    def no_console(prompt):
        raise EOFError
    with pytest.raises(c.ConnectorError):
        c.first_run_config(tmp_path / "config.toml", ask=no_console, pc_name="PC")
    assert not (tmp_path / "config.toml").exists()


def test_zip_bytes_do_not_depend_on_the_os(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_zip", Path(__file__).resolve().parents[1] / "make-zip.py")
    mz = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mz)
    monkeypatch.setattr(sys, "platform", "win32")
    on_windows = mz.build()
    monkeypatch.setattr(sys, "platform", "linux")
    assert mz.build() == on_windows  # CI builds on Linux, people on Windows
