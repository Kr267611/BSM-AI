"""Lets the person stop BSM AI on the screen (Esc twice) and shows when it is acting (yellow border)."""

from __future__ import annotations

import threading
import time
from typing import Callable


class EscEsc:
    """Two Esc presses within `window` seconds."""

    def __init__(self, window: float = 0.6, clock=time.monotonic):
        self.window = window
        self.clock = clock
        self._last: float | None = None

    def press(self) -> bool:
        now = self.clock()
        if self._last is not None and now - self._last <= self.window:
            self._last = None
            return True
        self._last = now
        return False


class ScreenWatch:
    """Wraps connector's Screen: notices every call (for the border) and can stop the session using it."""

    def __init__(self, screen, on_action: Callable[[], None], clock=time.monotonic):
        self._screen = screen
        self._on_action = on_action
        self._clock = clock
        self._session: str | None = None
        self._last: float | None = None
        self._lock = threading.Lock()

    def call(self, member: str, args: dict, session: str) -> dict:
        with self._lock:
            self._session = session
            self._last = self._clock()
        self._on_action()
        return self._screen.call(member, args, session)

    def busy(self, within: float = 120.0) -> bool:
        """BSM AI used the screen in the last `within` seconds (an update must not cut it off)."""
        with self._lock:
            last = self._last
        return last is not None and self._clock() - last < within

    def stop(self) -> bool:
        with self._lock:
            session = self._session
        if session is None:
            return False
        self._screen.paused.add(session)
        return True

    def __getattr__(self, name):  # b, paused, shot_size ... come from the real Screen
        return getattr(self._screen, name)


class BorderTimer:
    def __init__(self, hide_after: float = 3.0):
        self.hide_after = hide_after
        self._at: float | None = None

    def touch(self, now: float) -> None:
        self._at = now

    def visible(self, now: float) -> bool:
        return self._at is not None and now - self._at <= self.hide_after
