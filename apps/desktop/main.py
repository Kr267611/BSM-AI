"""BSM AI for Windows: the website in its own window, this PC connected, "Hey BSM" and quick PC commands.

Run:  python main.py          (window)
      python main.py --tray   (starts hidden in the tray: used when Windows starts)
For local servers set BSM_WEB_URL, BSM_API_URL, BSM_PC_SERVER (and BSM_APP_DIR for a test data folder).
"""

from __future__ import annotations

import asyncio
import ctypes
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(HERE.parent / "pc_connector"))

import connector  # noqa: E402
import pairing  # noqa: E402
import secrets_store  # noqa: E402
import updater  # noqa: E402
from updater import newer  # noqa: E402,F401  (main.newer, as before)
from wake import WakeListener  # noqa: E402

VERSION = "0.1.3"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PC_SERVER = os.environ.get("BSM_PC_SERVER") or connector.DEFAULT_SERVER
START_PAGE = HERE / "start.html"
ICON = HERE / "bsm.ico"
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
CANCELLED = "Connecting was cancelled."
NOT_HERE = "This can only be done from BSM AI's own page."
log = logging.getLogger("bsm.app")


def start_url(token: str, name: str, email: str, page: str = "/") -> str:
    """The login page takes the token from the #fragment, which never reaches a server log."""
    return f"{pairing.WEB_URL}/login#" + urlencode({"token": token, "name": name, "email": email, "next": page})


def talk_place(screen) -> dict:
    """The small voice window: the lower right corner of the screen, above the taskbar."""
    width, height = 400, min(620, screen.height - 80)
    return {"width": width, "height": height, "x": screen.x + screen.width - width - 16,
            "y": screen.y + screen.height - height - 64}


def set_autostart(on: bool, exe: str, reg=None) -> None:
    if reg is None:
        import winreg as reg
    key = reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE)
    try:
        if on:
            reg.SetValueEx(key, "BSM AI", 0, reg.REG_SZ, f'"{exe}" --tray')
        else:
            try:
                reg.DeleteValue(key, "BSM AI")
            except FileNotFoundError:
                pass
    finally:
        reg.CloseKey(key)


class Bridge:
    """What the page in the window may call (window.pywebview.api). Only BSM AI's own pages are obeyed."""

    def __init__(self, store, listener, show_start_page: Callable[[], None],
                 on_paired: Callable[[dict, str | None], None] | None = None,
                 allowed: Callable[[], bool] = lambda: True, wake_on: Callable[[], bool] = lambda: True,
                 on_talk_closed: Callable[[], None] = lambda: None):
        self._store = store
        self._listener = listener
        self._show_start_page = show_start_page
        self._on_paired = on_paired
        self._allowed = allowed
        self._wake_on = wake_on
        self._on_talk_closed = on_talk_closed
        self._pairing = threading.Lock()

    def save_token(self, token: str) -> None:
        if not self._allowed():
            return
        if token:
            self._store.save("token", str(token))
        else:
            self._store.delete("token")

    def voice_state(self, on: bool) -> None:
        if not self._allowed():
            return
        if on:
            self._listener.pause()  # voice mode needs the microphone
        elif self._wake_on():
            self._listener.resume()

    def talk_closed(self) -> None:
        """The person closed the small voice window with its own button or Esc."""
        if self._allowed():
            self._on_talk_closed()

    def signed_out(self) -> None:
        if not self._allowed():
            return
        self._store.delete("token")
        self._show_start_page()

    def state(self) -> dict:
        return {"paired": self._store.load("device_key") is not None}

    def pair(self) -> dict:
        if not self._allowed():
            return {"error": NOT_HERE}
        if not self._pairing.acquire(blocking=False):
            return {"error": "Already connecting. Click 'Yes, connect' in your browser."}
        try:
            try:
                result = pairing.pair(socket.gethostname())
            except pairing.PairingError as e:
                return {"error": str(e)}
            if not result:
                return {"error": CANCELLED}
            settings = self._store.settings()
            old = settings.get("device_id")
            self._store.save("device_key", result["device_key"])
            self._store.save("token", result["token"])
            settings.update(device_id=result.get("device_id"), email=result.get("email", ""),
                            name=result.get("user_name", ""))  # "name" is the PC's name
            self._store.save_settings(settings)
            if self._on_paired:
                self._on_paired(result, old)
            return {"ok": True}
        finally:
            self._pairing.release()


# ---- Windows bits ---------------------------------------------------------------------------
_kernel32 = None
_mutex = None


def _k32():
    global _kernel32
    if _kernel32 is None:
        _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        for fn in ("CreateMutexW", "CreateEventW", "OpenEventW"):
            getattr(_kernel32, fn).restype = wintypes.HANDLE
        _kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    return _kernel32


def single_instance() -> bool:
    """True for the first copy. A second copy asks the first to show its window and returns False."""
    global _mutex
    k = _k32()
    _mutex = k.CreateMutexW(None, False, "BSM-AI-Desktop")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        h = k.OpenEventW(0x0002, False, "BSM-AI-Show")  # EVENT_MODIFY_STATE
        if h:
            k.SetEvent(h)
            k.CloseHandle(h)
        return False
    return True


def message_box(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, "BSM AI", 0x40)


def http_json(method: str, path: str, token: str | None = None) -> dict:
    req = urllib.request.Request(f"{pairing.API_URL}{path}", method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


class ConnectorThread:
    """connector.run_forever on its own thread and event loop; can be stopped and started with a new key."""

    def __init__(self, make_cfg: Callable[[str], "connector.Config"], on_end: Callable[[str], None]):
        self.make_cfg = make_cfg
        self.on_end = on_end
        self._loop = None
        self._task = None

    def start(self, key: str) -> None:
        self.stop()
        loop = asyncio.new_event_loop()
        task = loop.create_task(connector.run_forever(self.make_cfg(key)))
        self._loop, self._task = loop, task

        def run():
            why = None
            try:
                why = loop.run_until_complete(task)
            except asyncio.CancelledError:
                pass
            except Exception:
                log.exception("connector stopped")
            finally:
                loop.close()
            if why:
                self.on_end(why)

        threading.Thread(target=run, name="bsm-connector", daemon=True).start()

    def stop(self) -> None:
        if self._loop and self._task:
            try:
                self._loop.call_soon_threadsafe(self._task.cancel)
            except RuntimeError:  # loop already closed
                pass
        self._loop = self._task = None


# ---- the app ----------------------------------------------------------------------------------
class App:
    def __init__(self):
        self.store = secrets_store.Store()
        self.settings = self.store.settings()
        self.window = None
        self.tray = None
        self.update_url: str | None = None  # a version that failed to install itself: downloaded by hand
        self.update_ready: str | None = None  # downloaded and checked, installs when the window is closed
        self.visible = False
        self.quitting = False
        self.mic_done = False
        self.watch = None
        self.border = None
        self.listener = WakeListener(self.voice, self.note)
        self.bridge = Bridge(self.store, self.listener, self.show_start_page, on_paired=self.paired,
                             allowed=self.own_page, wake_on=self.may_wake)
        self.talk = None  # the small voice window (Ctrl+M): made at the first press, then only hidden
        self.talk_on = False
        self.talk_lock = threading.Lock()
        self.talk_key = None
        self.conn = ConnectorThread(self.make_cfg, self.connector_ended)
        self.auto = updater.AutoUpdate(
            current=VERSION, latest=lambda: http_json("GET", "/api/desktop/version").get("version"),
            fetch=updater.download, ready=self.ready_to_update, install=self.install_update, note=self.note,
            settings=self.store.settings, save=self.save, offer=self.offer_update, manual=self.manual_update)

    # settings
    @property
    def wake_on(self) -> bool:
        return self.settings.get("wake_on", True)

    def save(self, **kw) -> None:
        self.settings = {**self.store.settings(), **kw}
        self.store.save_settings(self.settings)

    # pages
    def own_page(self, window=None) -> bool:
        window = window or self.window
        try:
            url = (window.get_current_url() or "") if window else ""
        except Exception:
            return False
        if url.startswith("file:"):  # web pages cannot open file: URLs, so a local start.html is ours
            return url.split("?")[0].split("#")[0].endswith("/" + START_PAGE.name)
        return url == pairing.WEB_URL or url.startswith(pairing.WEB_URL + "/")

    def home_url(self) -> str:
        token = self.store.load("token")
        if token:
            return start_url(token, self.settings.get("name", ""), self.settings.get("email", ""))
        return START_PAGE.as_uri()

    def show_start_page(self) -> None:
        self.drop_talk()  # nobody is signed in any more
        if not self.window:
            return
        try:
            if (self.window.get_current_url() or "").split("?")[0].endswith("/" + START_PAGE.name):
                return  # the page reports every failed request; one load is enough
        except Exception:
            pass
        self.window.load_url(START_PAGE.as_uri())

    def show(self) -> None:
        if self.window:
            self.visible = True
            self.window.show()
            try:
                self.window.restore()
            except Exception:
                pass

    def note(self, text: str) -> None:
        log.info("note: %s", text)
        if self.tray:
            try:
                self.tray.notify(text, "BSM AI")
            except Exception:
                pass

    # voice and stop
    def may_wake(self) -> bool:
        """The big window's voice mode ended: "Hey BSM" may listen again, unless the small window is listening."""
        return self.wake_on and not self.talk_on

    def voice(self) -> None:
        self.close_talk()
        self.show()
        if self.window:
            self.window.evaluate_js("window.bsmDesktop && window.bsmDesktop.startVoice()")

    # the small voice window (Ctrl+M)
    def toggle_talk(self) -> None:
        if not self.talk_lock.acquire(blocking=False):
            return  # it is opening or closing right now
        try:
            if self.talk_on:
                self.close_talk()
            elif self.store.load("token"):
                self.open_talk()
            else:
                self.show()
        finally:
            self.talk_lock.release()

    def open_talk(self) -> None:
        self.talk_on = True
        self.listener.pause()  # "Hey BSM" lets go of the microphone, and so does voice mode in the big window
        if self.window:
            self.in_background(lambda: self.window.evaluate_js("window.dispatchEvent(new Event('bsm:voice-mode'))"))
        if self.talk:
            self.talk.show()
            if self.tell_talk("open"):
                return
            self.remove_talk()
        try:
            self.talk = self.make_talk()
        except Exception:
            self.talk_on = False
            self.wake_again()
            raise

    def close_talk(self) -> None:
        if not self.talk_on:
            return
        self.talk_on = False
        self.talk.hide()
        if not self.tell_talk("close"):
            self.remove_talk()  # a hidden window must not keep listening
        self.wake_again()

    def tell_talk(self, what: str) -> bool:
        """The page's answer; False when it did not hear it (still loading, or an error page)."""
        try:
            return bool(self.talk.evaluate_js(f"window.bsmTalk ? window.bsmTalk.{what}() : false"))
        except Exception as e:
            log.info("voice window: %s", type(e).__name__)
            return False

    def drop_talk(self) -> None:
        was_on, self.talk_on = self.talk_on, False
        self.remove_talk()
        if was_on:
            self.wake_again()

    def remove_talk(self) -> None:
        window, self.talk = self.talk, None
        try:
            if window:
                window.destroy()
        except Exception as e:
            log.info("voice window: %s", type(e).__name__)

    def wake_again(self) -> None:
        if self.wake_on:
            self.listener.resume()

    def make_talk(self):
        import webview

        made: list = []
        mic: list = []
        bridge = Bridge(self.store, self.listener, self.talk_signed_out,
                        allowed=lambda: bool(made) and self.own_page(made[0]),
                        wake_on=lambda: self.wake_on, on_talk_closed=self.close_talk)
        window = webview.create_window(
            "BSM AI voice", start_url(self.store.load("token"), self.settings.get("name", ""),
                                      self.settings.get("email", ""), "/talk"),
            js_api=bridge, on_top=True, min_size=(320, 360), **talk_place(webview.screens[0]))
        made.append(window)

        def loaded() -> None:
            if not mic:
                mic.append(True)
                self.allow_microphone(window)

        window.events.closing += self.on_talk_closing
        window.events.loaded += loaded
        return window

    def on_talk_closing(self):
        if self.quitting or not self.talk_on:
            return True
        self.in_background(self.close_talk)
        return False  # hidden, not closed: it opens at once next time

    def talk_signed_out(self) -> None:
        """The login ran out in the small window: sign in again in the big one."""
        def work() -> None:  # not in the small window's own call, which would remove itself
            self.show_start_page()
            self.show()

        self.in_background(work)

    def in_background(self, work: Callable[[], None]) -> None:
        threading.Thread(target=work, daemon=True).start()

    @property
    def talk_key_on(self) -> bool:
        return self.settings.get("talk_key", True)

    def start_talk_key(self) -> None:
        if self.talk_key_on and not self.talk_key.start():
            self.note("Another program uses Ctrl+M, so it can't open BSM AI. Ctrl+Shift+Space still works.")

    def toggle_talk_key(self) -> None:
        self.save(talk_key=not self.talk_key_on)
        if self.talk_key_on:
            self.start_talk_key()
        else:
            self.talk_key.stop()

    def stop_screen(self) -> None:
        if self.watch and self.watch.stop():
            self.note("BSM AI stopped. It will not touch the screen again until you ask.")
        else:
            self.note("BSM AI is not running anything right now.")

    # connector
    def make_cfg(self, key: str):
        return connector.Config(server=PC_SERVER, key=key, pc_name=socket.gethostname(), folders={}, tasks={},
                                screen=self.watch, opener=self.opener)

    def connector_ended(self, why: str) -> None:
        if why == "refused":
            self.store.delete("device_key")
            self.note("This PC was removed. Connect it again in the app.")
        elif why == "replaced":
            self.note("This PC's key is in use somewhere else, so it stopped here. Connect it again in the app.")

    def paired(self, result: dict, old: str | None) -> None:
        self.conn.start(result["device_key"])
        if old and old != result.get("device_id"):  # the same PC paired again: remove the old entry
            threading.Thread(target=self._remove_device, args=(old, result["token"]), daemon=True).start()
        if self.window:
            self.window.load_url(self.home_url())

    def _remove_device(self, device_id: str, token: str) -> bool:
        try:
            http_json("DELETE", f"/api/pc/devices/{device_id}", token)
            return True
        except Exception as e:
            log.warning("could not remove device: %s", type(e).__name__)
            return False

    def unlink(self) -> None:
        token = self.store.load("token")
        device_id = self.settings.get("device_id")
        if not token or not device_id:
            self.note("Sign in first, then remove the PC.")
            return
        if not self._remove_device(device_id, token):
            self.note("Could not reach BSM AI. Check the internet connection and try again.")
            return
        self.conn.stop()
        self.store.delete("device_key")
        self.store.delete("token")
        self.save(device_id=None)
        self.note("This PC was removed from BSM AI.")
        self.show_start_page()

    def logout(self) -> None:
        self.store.delete("token")
        self.show_start_page()
        self.show()

    # tray
    def toggle_wake(self) -> None:
        self.save(wake_on=not self.wake_on)
        if self.wake_on:
            self.listener.resume()
        else:
            self.listener.pause()

    def toggle_autostart(self) -> None:
        on = not self.settings.get("autostart", False)
        set_autostart(on, sys.executable)
        self.save(autostart=on)

    def quit(self) -> None:
        self.quitting = True
        self.listener.stop()
        self.conn.stop()
        if self.talk_key:
            self.talk_key.stop()
        if self.tray:
            self.tray.stop()
        if self.talk:
            self.talk.destroy()
        if self.window:
            self.window.destroy()

    def start_tray(self) -> None:
        import pystray
        from PIL import Image

        item, menu = pystray.MenuItem, pystray.Menu
        frozen = getattr(sys, "frozen", False)
        self.tray = pystray.Icon("BSM AI", Image.open(ICON), "BSM AI", menu(
            item("Open BSM AI", lambda: self.show(), default=True),
            item("Stop now (Esc Esc)", lambda: self.stop_screen()),
            item("Listen for \"Hey BSM\"", lambda: self.toggle_wake(), checked=lambda i: self.wake_on),
            item("Ctrl+M opens voice", lambda: self.toggle_talk_key(), checked=lambda i: self.talk_key_on),
            item("Start with Windows", lambda: self.toggle_autostart(), enabled=frozen,
                 checked=lambda i: self.settings.get("autostart", False)),
            item(lambda i: f"Restart to update ({self.update_ready})", lambda: self.restart_to_update(),
                 visible=lambda i: bool(self.update_ready)),
            item("Download the new version", lambda: webbrowser.open(self.update_url or ""),
                 visible=lambda i: bool(self.update_url) and not self.update_ready),
            menu.SEPARATOR,
            item("Remove this PC", lambda: self.unlink()),
            item("Sign out", lambda: self.logout()),
            item("Quit", lambda: self.quit()),
        ))
        self.tray.run_detached()

    # background helpers
    def wait_for_show_requests(self) -> None:
        k = _k32()
        h = k.CreateEventW(None, False, False, "BSM-AI-Show")
        while h and not self.quitting:
            if k.WaitForSingleObject(h, 1000) == 0:
                self.show()

    # updates (updater.py): download, check, install when the person is not using the app
    def ready_to_update(self) -> bool:
        return updater.ready_to_install(self.visible or self.talk_on, bool(self.watch and self.watch.busy()))

    def offer_update(self, version: str) -> None:
        self.update_ready = version
        if self.tray:
            self.tray.update_menu()

    def manual_update(self, version: str) -> None:
        if self.update_url:
            return
        self.update_url = updater.release_url(version)
        if self.tray:
            self.tray.update_menu()
        self.note(f"BSM AI {version} is available. Download it from the tray menu.")

    def restart_to_update(self) -> None:
        if self.watch and self.watch.busy():
            self.note("BSM AI is using the screen. Try again when it is done.")
            return
        self.auto.install_now()

    def install_update(self, path: Path, version: str) -> None:
        """Starts the installer on its own and quits; the installer starts the app again in the tray."""
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            subprocess.Popen(updater.install_args(path, updater.FOLDER / "install.log"), creationflags=flags,
                             close_fds=True)
        except OSError as e:
            log.warning("update did not start: %s", e)
            self.auto.waiting, self.update_ready = None, None
            self.save(updating_to=None, update_failed=version)
            self.manual_update(version)
            return
        log.info("updating to %s", version)
        self.note(f"Updating BSM AI to {version}. It starts again in a minute.")
        self.quit()

    def update_loop(self) -> None:
        changes, note = updater.after_start(self.store.settings(), VERSION)
        if changes:
            self.save(**changes)
        if note:
            self.note(note)
        next_check = 0.0
        while not self.quitting:
            if time.monotonic() >= next_check:
                self.auto.check()
                next_check = time.monotonic() + updater.CHECK_EVERY
            if self.auto.tick():
                return
            time.sleep(30)

    def allow_microphone(self, window) -> None:
        """WebView2 asks every time in a private window; allow the mic for BSM AI's own site only."""
        try:
            from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState
            from System import Action

            form = window.native

            def on_request(sender, args):
                if args.PermissionKind == CoreWebView2PermissionKind.Microphone and \
                        str(args.Uri).startswith(pairing.WEB_URL + "/"):
                    args.State = CoreWebView2PermissionState.Allow

            def add():  # WebView2 objects belong to the window's own thread
                form.webview.CoreWebView2.PermissionRequested += on_request

            form.Invoke(Action(add))
            log.info("microphone allowed for %s", pairing.WEB_URL)
        except Exception as e:
            log.info("microphone: WebView2's own prompt (%s: %s)", type(e).__name__, str(e)[:120])

    def on_loaded(self) -> None:
        """WebView2 is ready once the first page has loaded."""
        if not self.mic_done:
            self.mic_done = True
            self.allow_microphone(self.window)

    def session_ending(self) -> None:
        """Windows is shutting down or signing out: let the window close instead of hiding it."""
        self.quitting = True

    def hook_session_end(self) -> None:
        try:
            from Microsoft.Win32 import SystemEvents

            SystemEvents.SessionEnding += lambda sender, args: self.session_ending()
            log.info("shutdown hook ready")
        except Exception as e:
            log.warning("no shutdown hook: %s", type(e).__name__)

    def on_closing(self):
        if self.quitting:
            return True
        self.visible = False
        threading.Thread(target=self.window.hide, daemon=True).start()
        return False  # keep running in the tray

    def first_run(self) -> None:
        if getattr(sys, "frozen", False) and "autostart" not in self.settings:
            try:
                set_autostart(True, sys.executable)
                self.save(autostart=True)
            except OSError:
                pass

    def started(self) -> None:
        """Runs once the window exists (pywebview's start callback)."""
        import hotkeys
        from border import Border
        from opener import default_opener
        from screen import Screen
        from watch import ScreenWatch

        self.first_run()
        self.hook_session_end()
        self.start_tray()
        self.border = Border()
        self.watch = ScreenWatch(Screen(), self.border.touch)
        self.opener = default_opener()
        hotkeys.start(self.stop_screen, self.voice)
        self.talk_key = hotkeys.TalkKey(self.toggle_talk)
        self.start_talk_key()
        key = self.store.load("device_key")
        if key:
            self.conn.start(key)
        if not self.wake_on:
            self.listener.pause()  # before start, so a switched-off listener never touches the mic
        self.listener.start()
        threading.Thread(target=self.wait_for_show_requests, daemon=True).start()
        threading.Thread(target=self.update_loop, name="bsm-update", daemon=True).start()

    def run(self, hidden: bool) -> None:
        import webview

        # The answer must be heard after a key press in another program: no click on our page has happened then.
        os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
        self.opener = None
        self.visible = not hidden
        self.window = webview.create_window("BSM AI", self.home_url(), js_api=self.bridge, width=1200, height=820,
                                            min_size=(420, 500), hidden=hidden)
        self.window.events.closing += self.on_closing
        self.window.events.loaded += self.on_loaded
        webview.start(self.started, private_mode=True, gui="edgechromium")


def setup_logging() -> None:
    folder = secrets_store.APP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger("bsm")
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def main() -> int:
    if not single_instance():
        return 0
    setup_logging()
    log.info("BSM AI %s starting", VERSION)
    app = App()
    try:
        app.run(hidden="--tray" in sys.argv)
    except Exception as e:
        log.exception("window failed")
        if "webview2" in str(e).lower() or "edge" in str(e).lower() or "chromium" in str(e).lower():
            message_box("BSM AI needs Microsoft Edge WebView2. Click OK to open Microsoft's download page, "
                        "install it, then open BSM AI again.")
            webbrowser.open(WEBVIEW2_URL)
        else:
            message_box(f"BSM AI could not start ({type(e).__name__}). See %APPDATA%\\BSM AI\\app.log.")
        return 1
    finally:
        app.quitting = True
        app.listener.stop()
        app.conn.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
