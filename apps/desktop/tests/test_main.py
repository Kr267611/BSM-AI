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
