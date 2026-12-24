"""Global keys: Esc twice stops BSM AI on the screen; Ctrl+Shift+Space opens voice mode; Ctrl+M the small voice window."""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from typing import Callable

from watch import EscEsc


def start(on_stop: Callable[[], None], on_voice: Callable[[], None]):
    from pynput import keyboard

    esc = EscEsc()
    held: set = set()
    ctrl = {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r}
    shift = {keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r}

    def on_press(key):
        held.add(key)
        if key == keyboard.Key.esc:
            if esc.press():
                on_stop()
        elif key == keyboard.Key.space and held & ctrl and held & shift:
            on_voice()

    def on_release(key):
        held.discard(key)

    listener = keyboard.Listener(on_press=on_press, on_release=on_release)
    listener.daemon = True
    listener.start()
    return listener


MOD_CONTROL, MOD_NOREPEAT = 0x0002, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
HOTKEY_ID = 1


def post(thread_id: int, message: int) -> None:
    """Hands a message to a thread of this program."""
    ctypes.WinDLL("user32").PostThreadMessageW(wintypes.DWORD(thread_id), wintypes.UINT(message), 0, 0)


class TalkKey:
    """Ctrl+M anywhere in Windows. Registered with Windows, so the program in front does not get the key as well
    (PowerPoint would add a slide). `on_press` runs in a thread of its own."""

    def __init__(self, on_press: Callable[[], None], mods: int = MOD_CONTROL | MOD_NOREPEAT, key: int = ord("M")):
        self.on_press, self.mods, self.key = on_press, mods, key
        self.thread_id: int | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        """False: another program already has this key."""
        if self._thread:
            return True
        ready, got = threading.Event(), []
        self._thread = threading.Thread(target=self._loop, args=(ready, got), name="bsm-talk-key", daemon=True)
        self._thread.start()
        ready.wait(5)
        if not got:
            self._thread = None
        return bool(got)

    def stop(self) -> None:
        if self._thread and self.thread_id:
            post(self.thread_id, WM_QUIT)
            self._thread.join(5)
        self._thread = self.thread_id = None

    def _loop(self, ready: threading.Event, got: list) -> None:
        """Windows sends the key to the thread that registered it, and only that thread can let it go."""
        user32 = ctypes.WinDLL("user32")
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # gives this thread its message queue
        self.thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        if not user32.RegisterHotKey(None, HOTKEY_ID, self.mods, self.key):
            ready.set()
            return
        got.append(True)
        ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    threading.Thread(target=self.on_press, name="bsm-talk", daemon=True).start()
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
