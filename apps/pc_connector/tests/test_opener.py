"""Quick PC commands for the desktop app: open an app, find/open a document, open a website."""

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import opener as o  # noqa: E402


@pytest.fixture
def setup(tmp_path):
    menu = tmp_path / "menu"
    (menu / "Office").mkdir(parents=True)
    for name in ["Office/Microsoft Excel.lnk", "Excel Viewer.lnk", "Uninstall Tally.lnk", "Tally.lnk", "Readme.lnk"]:
        (menu / name).write_text("x", encoding="utf-8")
    docs = tmp_path / "Documents"
    down = tmp_path / "Downloads"
    docs.mkdir()
    down.mkdir()
    launched, browsed = [], []
    op = o.Opener([menu], [docs, down], launch=launched.append, browse=browsed.append)
    return op, docs, down, launched, browsed, tmp_path


def touch(p: Path, age: float = 0) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x", encoding="utf-8")
    t = time.time() - age
    os.utime(p, (t, t))
    return p


def test_apps_include_builtins_and_shortcuts(setup):
    op = setup[0]
    apps = op.apps()
    assert apps["notepad"] == "notepad.exe" and apps["file explorer"] == "explorer.exe"
    assert apps["microsoft excel"].endswith("Microsoft Excel.lnk") and "tally" in apps


def test_uninstall_shortcuts_skipped(setup):
    apps = setup[0].apps()
    assert "uninstall tally" not in apps and "readme" not in apps


def test_open_app_exact_match(setup):
    op, *_, launched, _b, _t = setup
    assert op.open_app("Notepad") == {"opened": "notepad"}
    assert launched == ["notepad.exe"]


def test_open_app_single_partial_match(setup):
    op, *_, launched, _b, _t = setup
    assert op.open_app("tally") == {"opened": "tally"}  # exact wins over "uninstall tally" (skipped anyway)
    assert op.open_app("viewer") == {"opened": "excel viewer"}
    assert launched[-1].endswith("Excel Viewer.lnk")


def test_open_app_ambiguous_asks(setup):
    op, *_, launched, _b, _t = setup
    with pytest.raises(o.OpenError, match="Kaunsa"):
        op.open_app("excel")
    assert launched == []


def test_open_app_missing(setup):
    with pytest.raises(o.OpenError, match="naam ka app nahi mila"):
        setup[0].open_app("photoshop")
    with pytest.raises(o.OpenError):
        setup[0].open_app("")


def test_find_files_docs_only_newest_first(setup):
    op, docs, down, *_ = setup
    touch(docs / "April sales.xlsx", age=100)
    touch(down / "april SALES copy.csv", age=10)
    touch(down / "april sales.exe")
    touch(docs / "march.xlsx")
    found = op.find_files("april sales")
    assert [f["name"] for f in found["files"]] == ["april SALES copy.csv", "April sales.xlsx"]
    assert found["more"] is False and Path(found["files"][0]["path"]).is_absolute()


def test_find_files_depth_and_hidden(setup):
    op, docs, *_ = setup
    touch(docs / "a" / "b" / "c" / "deep ok.pdf")
    touch(docs / "a" / "b" / "c" / "d" / "e" / "too deep.pdf")
    touch(docs / ".hidden" / "secret.pdf")
    names = [f["name"] for f in op.find_files(".pdf")["files"]]
    assert names == ["deep ok.pdf"]


def test_find_files_caps_at_twenty(setup):
    op, docs, *_ = setup
    for i in range(25):
        touch(docs / f"bill {i}.pdf", age=i)
    found = op.find_files("bill")
    assert len(found["files"]) == 20 and found["more"] is True
    assert found["files"][0]["name"] == "bill 0.pdf"


def test_find_files_stops_after_scan_limit(setup, monkeypatch):
    op, docs, *_ = setup
    for i in range(10):
        touch(docs / f"x{i}.txt")
    monkeypatch.setattr(o, "MAX_SCAN", 5)
    found = op.find_files("x")
    assert found["more"] is True and len(found["files"]) <= 5


def test_find_files_needs_a_query(setup):
    with pytest.raises(o.OpenError):
        setup[0].find_files("")
    with pytest.raises(o.OpenError):
        setup[0].find_files("x" * 101)


def test_open_file_refuses_outside_roots_and_dotdot(setup):
    op, docs, down, launched, _b, tmp = setup
    outside = touch(tmp / "outside.pdf")
    with pytest.raises(o.OpenError, match="Ye file nahi khol sakte"):
        op.open_file(str(outside))
    with pytest.raises(o.OpenError):
        op.open_file(str(docs / ".." / "outside.pdf"))
    with pytest.raises(o.OpenError):
        op.open_file(str(docs / "missing.pdf"))
    ok = touch(docs / "a" / "bill.pdf")
    assert op.open_file(str(ok)) == {"opened": "bill.pdf"}
    assert launched == [str(ok.resolve())]


def test_open_file_refuses_programs(setup):
    op, docs, _d, launched, _b, _t = setup
    for ext in (".exe", ".bat", ".lnk", ".html", ".ps1", ".cmd", ".vbs"):
        p = touch(docs / f"run{ext}")
        with pytest.raises(o.OpenError):
            op.open_file(str(p))
    assert launched == []


def test_open_url_refuses_other_schemes(setup):
    op, *_, browsed, _t = setup
    for url in ("file:///C:/x.txt", "javascript:alert(1)", "ftp://x.com", "https://", "https://a.com/x y",
                "https://a.com/\nx", "x" * 10, "https://a.com/" + "x" * 2000):
        with pytest.raises(o.OpenError, match="http/https"):
            op.open_url(url)
    assert browsed == []


def test_open_url_opens_https(setup):
    op, *_, browsed, _t = setup
    assert op.open_url("https://www.example.com/a?b=1") == {"opened": "https://www.example.com/a?b=1"}
    assert browsed == ["https://www.example.com/a?b=1"]
