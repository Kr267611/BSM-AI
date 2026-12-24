"""The app's small pieces that need no window: login link, update check, Windows startup, page bridge."""

from urllib.parse import parse_qs, urlsplit

import pytest

import main
import pairing


def test_start_url_puts_login_in_fragment(monkeypatch):
    monkeypatch.setattr(pairing, "WEB_URL", "https://web.example")
    url = main.start_url("a+b/c=", "Ramesh K & Co", "ramesh@bhaskarsilkmills.in")
    parts = urlsplit(url)
    assert url.startswith("https://web.example/login#") and parts.query == ""
    assert parse_qs(parts.fragment) == {"token": ["a+b/c="], "name": ["Ramesh K & Co"],
                                        "email": ["ramesh@bhaskarsilkmills.in"], "next": ["/"]}
    assert "next=%2F" in url


@pytest.mark.parametrize("cur,latest,want", [
    ("0.1.0", "0.1.1", True), ("0.1.0", "0.1.0", False), ("0.2.0", "0.10.0", True), ("1.0.0", "0.9", False),
    ("0.1.0", "abc", False), ("0.1.0", "", False), ("0.1.0", None, False)])
def test_newer_versions(cur, latest, want):
    assert main.newer(cur, latest) is want


class FakeReg:
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}
        self.closed = 0

    def OpenKey(self, root, path, reserved, access):
        assert root == "HKCU" and path == main.RUN_KEY and access == 2
        return "key"

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]

    def CloseKey(self, key):
        self.closed += 1


def test_autostart_sets_and_removes():
    reg = FakeReg()
    main.set_autostart(True, r"C:\Users\x\AppData\Local\Programs\BSM AI\BSM AI.exe", reg=reg)
    assert reg.values == {"BSM AI": r'"C:\Users\x\AppData\Local\Programs\BSM AI\BSM AI.exe" --tray'}
    main.set_autostart(False, "x", reg=reg)
    assert reg.values == {}
    main.set_autostart(False, "x", reg=reg)  # already off: fine
    assert reg.closed == 3


class FakeStore:
    def __init__(self):
        self.secrets = {}
        self.data = {}

    def save(self, name, value):
        self.secrets[name] = value

    def load(self, name):
        return self.secrets.get(name)

    def delete(self, name):
        self.secrets.pop(name, None)

    def settings(self):
        return dict(self.data)

    def save_settings(self, d):
        self.data = dict(d)


class FakeListener:
    def __init__(self):
        self.calls = []

    def pause(self):
        self.calls.append("pause")

    def resume(self):
        self.calls.append("resume")


def bridge(**kw):
    store, listener, shown = FakeStore(), FakeListener(), []
    b = main.Bridge(store, listener, lambda: shown.append(1), **kw)
    return b, store, listener, shown


def test_bridge_saves_and_clears_token():
    b, store, *_ = bridge()
    b.save_token("tok1")
    assert store.load("token") == "tok1"
    b.save_token("")
    assert store.load("token") is None


def test_bridge_voice_state_pauses_listener():
    b, _s, listener, _sh = bridge()
    b.voice_state(True)
    b.voice_state(False)
    assert listener.calls == ["pause", "resume"]


def test_bridge_voice_state_keeps_listener_off_when_wake_is_off():
    b, _s, listener, _sh = bridge(wake_on=lambda: False)
    b.voice_state(True)
    b.voice_state(False)
    assert listener.calls == ["pause"]


def test_bridge_signed_out_clears_token_and_shows_start_page():
    b, store, _l, shown = bridge()
    store.save("token", "t")
    store.save("device_key", "k")
    b.signed_out()
    assert store.load("token") is None and store.load("device_key") == "k" and shown == [1]


def test_bridge_ignores_pages_from_other_sites():
    b, store, listener, shown = bridge(allowed=lambda: False)
    store.save("token", "mine")
    b.save_token("someone-elses")
    b.signed_out()
    b.voice_state(True)
    assert store.load("token") == "mine" and shown == [] and listener.calls == []
    assert "error" in b.pair()


def test_bridge_pair_saves_and_reports(monkeypatch):
    got = []
    b, store, _l, _sh = bridge(on_paired=lambda result, old: got.append((result["device_id"], old)))
    store.save_settings({"device_id": "old1", "wake_on": False})
    monkeypatch.setattr(pairing, "pair", lambda pc: {"device_id": "new1", "device_key": "bsmpc_x", "token": "t",
                                                      "email": "ramesh@bhaskarsilkmills.in", "name": "Ramesh ka PC (X)",
                                                      "user_name": "Ramesh Kumar"})
    assert b.pair() == {"ok": True}
    assert store.load("device_key") == "bsmpc_x" and store.load("token") == "t"
    assert store.settings() == {"device_id": "new1", "wake_on": False, "email": "ramesh@bhaskarsilkmills.in",
                                "name": "Ramesh Kumar"}
    assert got == [("new1", "old1")]


def test_bridge_pair_cancel_and_error(monkeypatch):
    b, store, *_ = bridge()
    monkeypatch.setattr(pairing, "pair", lambda pc: None)
    assert b.pair() == {"error": main.CANCELLED}

    def boom(pc):
        raise pairing.PairingError("Link purana ya galat hai.")

    monkeypatch.setattr(pairing, "pair", boom)
    assert b.pair() == {"error": "Link purana ya galat hai."}
    assert store.load("device_key") is None


def test_bridge_state():
    b, store, *_ = bridge()
    assert b.state() == {"paired": False}
    store.save("device_key", "k")
    assert b.state() == {"paired": True}


class FakeWindow:
    def __init__(self):
        self.hidden = 0

    def hide(self):
        self.hidden += 1


def test_closing_hides_to_tray_but_lets_windows_shut_down(monkeypatch, tmp_path):
    monkeypatch.setattr(main.secrets_store, "APP_DIR", tmp_path)
    app = main.App()
    app.window = FakeWindow()
    assert app.on_closing() is False  # the window goes to the tray
    app.session_ending()  # Windows is shutting down or signing out
    assert app.on_closing() is True


class FakeTray:
    def __init__(self):
        self.updates = 0
        self.notes = []

    def update_menu(self):
        self.updates += 1

    def notify(self, text, title):
        self.notes.append(text)


def bare_app(tmp_path):
    """The App's update wiring without a window, tray icon, microphone or connector."""
    import secrets_store
    import updater

    app = object.__new__(main.App)
    app.store = secrets_store.Store(tmp_path)
    app.settings = app.store.settings()
    app.tray, app.window, app.watch = FakeTray(), None, None
    app.update_url = app.update_ready = None
    app.visible = app.talk_on = False
    app.quits = 0
    app.quit = lambda: setattr(app, "quits", app.quits + 1)
    app.auto = updater.AutoUpdate(current="0.1.1", latest=lambda: "0.1.2", fetch=lambda v: tmp_path / "setup.exe",
                                  ready=app.ready_to_update, install=app.install_update, note=app.note,
                                  settings=app.store.settings, save=app.save, offer=app.offer_update,
                                  manual=app.manual_update)
    return app


def test_update_starts_the_installer_on_its_own_and_quits(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(main.subprocess, "Popen", lambda args, **kw: started.append((args, kw)))
    app = bare_app(tmp_path)
    app.visible = True
    app.auto.check()
    assert app.update_ready == "0.1.2" and app.tray.updates == 1 and app.auto.tick() is False
    app.visible = False
    assert app.auto.tick() is True
    (args, kw), = started
    assert args[0] == str(tmp_path / "setup.exe") and "/VERYSILENT" in args and kw["close_fds"] is True
    assert app.quits == 1 and app.store.settings()["updating_to"] == "0.1.2"


def test_update_that_cannot_start_falls_back_to_download_by_hand(tmp_path, monkeypatch):
    def popen(args, **kw):
        raise OSError("blocked")

    monkeypatch.setattr(main.subprocess, "Popen", popen)
    app = bare_app(tmp_path)
    app.auto.check()
    assert app.auto.tick() is True
    assert app.quits == 0 and app.update_ready is None and app.auto.waiting is None
    assert app.update_url.endswith("/desktop-v0.1.2/BSM-AI-Setup.exe")
    s = app.store.settings()
    assert s["update_failed"] == "0.1.2" and not s.get("updating_to")


def test_restart_to_update_waits_while_bsm_ai_uses_the_screen(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(main.subprocess, "Popen", lambda args, **kw: started.append(args))
    app = bare_app(tmp_path)
    app.visible = True
    app.auto.check()
    app.watch = type("W", (), {"busy": lambda self: True})()
    app.restart_to_update()
    assert started == [] and "using the screen" in app.tray.notes[-1]
    app.watch = None
    app.restart_to_update()
    assert len(started) == 1
