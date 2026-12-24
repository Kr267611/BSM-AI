"""Ctrl+M: the small voice window and the key itself. No window, microphone or key press."""

import os
import sys
import threading
from types import SimpleNamespace

import pytest

import hotkeys
import main


class FakeTalkWindow:
    """What App uses of a pywebview window. `answer`: what the page says to bsmTalk.open() / close()."""

    def __init__(self, answer=True):
        self.did, self.answer = [], answer

    def show(self):
        self.did.append("show")

    def hide(self):
        self.did.append("hide")

    def destroy(self):
        self.did.append("destroy")

    def evaluate_js(self, js):
        self.did.append("open" if ".open()" in js else "close")
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture()
def app(tmp_path, monkeypatch):
    import secrets_store

    a = object.__new__(main.App)
    a.store = secrets_store.Store(tmp_path)
    a.store.save("token", "tok")
    a.settings = {"name": "Ramesh", "email": "ramesh@bhaskarsilkmills.in"}
    a.tray, a.window, a.talk, a.talk_on = None, None, None, False
    a.talk_lock, a.quitting = threading.Lock(), False
    a.mic = []
    a.listener = SimpleNamespace(pause=lambda: a.mic.append("pause"), resume=lambda: a.mic.append("resume"))
    a.shown, a.made = [], []
    a.show = lambda: a.shown.append(1)

    def make():
        a.made.append(FakeTalkWindow())
        return a.made[-1]

    a.make_talk = make
    return a


def test_ctrl_m_opens_the_small_window_then_closes_and_reopens_it(app):
    app.toggle_talk()
    assert len(app.made) == 1 and app.talk_on and app.mic == ["pause"]  # a new page starts listening by itself
    app.toggle_talk()
    assert not app.talk_on and app.talk.did == ["hide", "close"] and app.mic == ["pause", "resume"]
    app.toggle_talk()
    assert app.talk_on and len(app.made) == 1 and app.talk.did[2:] == ["show", "open"]


@pytest.mark.parametrize("answer", [None, RuntimeError("page not loaded")])
def test_a_hidden_window_never_keeps_the_microphone(app, answer):
    app.toggle_talk()
    window = app.talk
    window.answer = answer  # the page did not confirm that it stopped listening
    app.toggle_talk()
    assert window.did[-1] == "destroy" and app.talk is None and not app.talk_on


def test_a_page_that_lost_the_panel_is_made_again(app):
    app.toggle_talk()
    app.toggle_talk()
    old = app.talk
    old.answer = None  # for example an error page after the internet went away
    app.toggle_talk()
    assert old.did[-1] == "destroy" and len(app.made) == 2 and app.talk is app.made[1] and app.talk_on


def test_signed_out_opens_the_sign_in_page_instead(app):
    app.store.delete("token")
    app.toggle_talk()
    assert app.made == [] and app.shown == [1] and not app.talk_on and app.mic == []


def test_signing_out_removes_the_small_window(app):
    app.toggle_talk()
    window = app.talk
    app.show_start_page()  # sign out, remove this PC, or a refused login all end here
    assert window.did == ["destroy"] and app.talk is None and app.mic == ["pause", "resume"]


def test_hey_bsm_stays_off_when_it_is_switched_off(app):
    app.settings["wake_on"] = False
    app.toggle_talk()
    app.toggle_talk()
    assert app.mic == ["pause"]


def test_a_second_press_while_it_opens_is_ignored(app):
    with app.talk_lock:
        app.toggle_talk()
    assert app.made == []


def test_the_cross_hides_the_window_and_keeps_it(app):
    app.toggle_talk()
    started = []
    app.in_background = started.append
    assert app.on_talk_closing() is False and started == [app.close_talk]
    app.quitting = True
    assert app.on_talk_closing() is True


def test_the_page_can_close_the_window(app):
    app.toggle_talk()
    app.close_talk()
    assert not app.talk_on and app.talk.did == ["hide", "close"]
    app.close_talk()  # already closed
    assert app.talk.did == ["hide", "close"]


def test_window_sits_in_the_corner_and_fits_small_screens():
    big = main.talk_place(SimpleNamespace(x=0, y=0, width=1920, height=1080))
    assert (big["width"], big["height"]) == (400, 620)
    assert big["x"] + 400 == 1920 - 16 and big["y"] + 620 == 1080 - 64  # above the taskbar
    small = main.talk_place(SimpleNamespace(x=0, y=0, width=1024, height=600))
    assert small["height"] == 600 - 80 and small["y"] == 16


def test_no_update_while_the_small_window_is_open(app):
    app.visible, app.watch = False, None
    assert app.ready_to_update() is True
    app.toggle_talk()
    assert app.ready_to_update() is False  # an update would close it in the middle of an answer


def test_the_big_window_lets_go_of_the_microphone_when_the_small_one_opens(app):
    said = []
    app.window = SimpleNamespace(evaluate_js=said.append)
    app.in_background = lambda work: work()
    app.toggle_talk()
    assert len(said) == 1 and "bsm:voice-mode" in said[0]  # else both would hear and answer the same question
    app.toggle_talk()
    assert len(said) == 1


def test_big_voice_mode_closes_the_small_window_first(app):
    said = []
    app.window = SimpleNamespace(evaluate_js=said.append)
    app.in_background = lambda work: None
    app.toggle_talk()
    app.voice()  # Ctrl+Shift+Space
    assert not app.talk_on and app.talk.did == ["hide", "close"] and "startVoice" in said[-1]


def test_wake_word_stays_off_while_the_small_window_listens(app):
    app.toggle_talk()
    assert app.may_wake() is False  # the big window's voice mode has just ended: "Hey BSM" must not take the microphone
    app.toggle_talk()
    assert app.may_wake() is True


def test_removing_a_hidden_window_leaves_the_wake_word_alone(app):
    app.toggle_talk()
    app.toggle_talk()
    app.mic.clear()
    app.drop_talk()
    assert app.talk is None and app.mic == []  # the big window may be in voice mode right now


def test_a_window_that_could_not_be_made_does_not_block_the_key(app):
    make = app.make_talk
    app.make_talk = lambda: 1 / 0
    with pytest.raises(ZeroDivisionError):
        app.toggle_talk()
    assert not app.talk_on and app.mic == ["pause", "resume"]
    app.make_talk = make
    app.toggle_talk()
    assert app.talk_on and len(app.made) == 1


def test_start_url_can_open_the_small_page():
    assert main.start_url("t", "n", "e", "/talk").endswith("next=%2Ftalk")
    assert main.start_url("t", "n", "e").endswith("next=%2F")


def test_the_key_can_be_switched_off_and_says_when_it_is_taken(app, monkeypatch):
    calls, notes = [], []
    app.note = notes.append
    app.talk_key = SimpleNamespace(start=lambda: calls.append("start") or False, stop=lambda: calls.append("stop"))
    app.start_talk_key()
    assert calls == ["start"] and "Another program" in notes[0]
    app.toggle_talk_key()
    assert calls == ["start", "stop"] and app.talk_key_on is False and app.store.settings()["talk_key"] is False
    app.start_talk_key()  # at the next start: stays off
    assert calls == ["start", "stop"]
    app.toggle_talk_key()
    assert calls[-1] == "start" and app.talk_key_on is True


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_key_is_registered_with_windows_and_let_go():
    """Real registration of a key nobody has (Ctrl+Alt+Shift+F24). No key is pressed: Windows' message is posted by hand."""
    pressed = threading.Event()
    rare = {"mods": 0x1 | 0x2 | 0x4, "key": 0x87}
    first, second = hotkeys.TalkKey(pressed.set, **rare), hotkeys.TalkKey(lambda: None, **rare)
    got = first.start()
    if not got and os.environ.get("CI"):
        pytest.skip("no keyboard in this Windows session")
    assert got is True
    try:
        assert second.start() is False  # taken
        hotkeys.post(first.thread_id, hotkeys.WM_HOTKEY)
        assert pressed.wait(5)
    finally:
        first.stop()
    assert second.start() is True  # free again
    second.stop()


def test_the_key_is_ctrl_m():
    k = hotkeys.TalkKey(lambda: None)
    assert (k.mods & 0xF, k.key) == (0x2, ord("M")) and k.mods & 0x4000  # Ctrl only; no repeats while held down
