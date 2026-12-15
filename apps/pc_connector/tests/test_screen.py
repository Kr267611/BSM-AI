"""Screen control on the PC: scaling, input mapping and the person-took-over pause, with a fake screen."""

import asyncio
import base64
import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import connector  # noqa: E402
import screen  # noqa: E402
from screen import Screen, ScreenError, keys_for  # noqa: E402


class FakeBackend:
    def __init__(self, w=1920, h=1080):
        self.w, self.h = w, h
        self.pos = (10, 10)
        self.log: list[tuple] = []

    def size(self):
        return self.w, self.h

    def grab(self):
        return Image.new("RGB", (self.w, self.h), (30, 60, 90))

    def position(self):
        return self.pos

    def move(self, x, y):
        self.pos = (x, y)
        self.log.append(("move", x, y))

    def click(self, x, y, button, clicks, modifiers):
        self.pos = (x, y)
        self.log.append(("click", x, y, button, clicks, tuple(modifiers)))

    def drag(self, x0, y0, x1, y1, modifiers):
        self.pos = (x1, y1)
        self.log.append(("drag", x0, y0, x1, y1))

    def scroll(self, x, y, direction, amount, modifiers):
        self.pos = (x, y)
        self.log.append(("scroll", x, y, direction, amount))

    def write(self, text):
        self.log.append(("write", text))

    def press(self, keys, repeat):
        self.log.append(("press", tuple(keys), repeat))

    def sleep(self, seconds):
        self.log.append(("sleep", seconds))


def size_of(b64: str) -> tuple[int, int]:
    return Image.open(io.BytesIO(base64.b64decode(b64))).size


def test_screenshot_scaled_to_fit():
    s = Screen(FakeBackend())
    out = s.call("screenshot", {}, "s1")
    assert (out["width"], out["height"]) == (1280, 720)
    assert size_of(out["image"]) == (1280, 720)
    assert size_of(out["thumb"])[0] == 360


def test_click_maps_to_real_pixels():
    b = FakeBackend()
    s = Screen(b)
    s.call("screenshot", {}, "s1")
    s.call("left_click", {"coordinate": [640, 360]}, "s1")
    assert b.log[-1] == ("click", 960, 540, "left", 1, ())
    s.call("double_click", {"coordinate": [0, 0], "text": "ctrl+shift"}, "s1")
    assert b.log[-1] == ("click", 0, 0, "left", 2, ("ctrl", "shift"))
    s.call("left_click", {"coordinate": [5000, 5000]}, "s1")  # off the screen: kept on it
    assert b.log[-1][1:3] == (1919, 1079)


def test_cursor_position_in_screenshot_space():
    b = FakeBackend()
    b.pos = (960, 540)
    assert Screen(b).call("cursor_position", {}, "s1")["text"] == "640, 360"


def test_key_names_mapped():
    assert keys_for("Return") == ["enter"]
    assert keys_for("ctrl+s") == ["ctrl", "s"]
    assert keys_for("Page_Down") == ["pagedown"]
    assert keys_for("alt+Tab") == ["alt", "tab"]
    assert keys_for("F5") == ["f5"]
    with pytest.raises(ScreenError):
        keys_for("ctrl+launch_rockets")


def test_type_and_key_reach_the_backend():
    b = FakeBackend()
    s = Screen(b)
    s.call("screenshot", {}, "s1")
    s.call("type", {"text": "Outstanding"}, "s1")
    s.call("key", {"text": "Return", "repeat": 2}, "s1")
    assert ("write", "Outstanding") in b.log and ("press", ("enter",), 2) in b.log


def test_takeover_pauses_session():
    b = FakeBackend()
    s = Screen(b)
    s.call("screenshot", {}, "s1")
    s.call("mouse_move", {"coordinate": [100, 100]}, "s1")
    b.pos = (700, 700)  # a person moved the mouse
    with pytest.raises(ScreenError, match="mouse"):
        s.call("left_click", {"coordinate": [10, 10]}, "s1")
    s.call("screenshot", {}, "s1")  # looking is still allowed
    with pytest.raises(ScreenError):
        s.call("type", {"text": "x"}, "s1")  # but every later action in that session is refused
    s.call("screenshot", {}, "s2")
    s.call("mouse_move", {"coordinate": [1, 1]}, "s2")  # a new question starts fresh


def test_wait_capped():
    b = FakeBackend()
    Screen(b).call("wait", {"duration": 120}, "s1")
    assert b.log[-1] == ("sleep", 10)


def test_zoom_returns_region_image():
    out = Screen(FakeBackend()).call("zoom", {"region": [0, 0, 320, 180]}, "s1")
    assert size_of(out["image"]) == (1280, 720)  # a small region is enlarged to the usual screenshot size


def test_unknown_member_refused():
    s = Screen(FakeBackend())
    for member in ("hold_key", "left_mouse_down", "format_disk"):
        with pytest.raises(ScreenError):
            s.call(member, {}, "s1")


def make_cfg(tmp_path, extra=""):
    p = tmp_path / "config.toml"
    p.write_text(f'server = "ws://127.0.0.1:8000/api/pc/connect"\nkey = "bsmpc_x"\n{extra}', encoding="utf-8")
    return connector.load_config(p)


def test_screen_off_by_default(tmp_path):
    cfg = make_cfg(tmp_path)
    assert cfg.screen is None
    assert "screen" not in connector.hello(cfg)
    reply = asyncio.run(connector.handle(cfg, {"type": "call", "id": "1", "tool": "screen",
                                               "args": {"member": "screenshot", "input": {}, "session": "s"}}))
    assert reply["type"] == "error"


def test_screen_on_in_config(tmp_path, monkeypatch):
    monkeypatch.setattr(screen, "real_backend", lambda: FakeBackend())
    cfg = make_cfg(tmp_path, "[screen]\nenabled = true\n")
    assert connector.hello(cfg)["screen"]["width"] == 1920
    reply = asyncio.run(connector.handle(cfg, {"type": "call", "id": "1", "tool": "screen",
                                               "args": {"member": "screenshot", "input": {}, "session": "s"}}))
    assert reply["type"] == "result" and reply["result"]["width"] == 1280
