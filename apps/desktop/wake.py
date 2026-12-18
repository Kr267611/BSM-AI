"""Offline "Hey BSM" listener. Nothing leaves the PC: Vosk listens only for a few phrases on this computer.

After the wake phrase the app opens voice mode; from there the website records and sends the question.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import threading
import time
from pathlib import Path
from typing import Callable

GRAMMAR = ["hey b s m", "hi b s m", "ok b s m", "okay b s m", "[unk]"]
MIC_ERROR = "No microphone found, or another app is using it. Press Ctrl+Shift+Space to talk."
MODEL_ERROR = "The \"Hey BSM\" model is missing. Press Ctrl+Shift+Space to talk."
log = logging.getLogger("bsm.wake")
WAKE = re.compile(r"\b(hey|hi|ok|okay) bsm\b")

if getattr(sys, "frozen", False):
    MODEL_DIR = Path(getattr(sys, "_MEIPASS", ".")) / "vosk-model"
else:
    MODEL_DIR = Path(__file__).resolve().parent / "build" / "vosk-model"


def is_wake(text: str) -> bool:
    t = re.sub(r"[^a-z ]+", " ", str(text or "").lower())
    t = " ".join(t.split())
    t = re.sub(r"\bb s m\b", "bsm", t)
    return bool(WAKE.search(t))


class _Mic:
    def __init__(self):
        import sounddevice

        self.stream = sounddevice.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=4000)
        self.stream.start()

    def read(self) -> bytes:
        data, _overflow = self.stream.read(4000)
        return bytes(data)

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


def _vosk():
    if not MODEL_DIR.is_dir():
        raise FileNotFoundError(str(MODEL_DIR))
    import vosk

    vosk.SetLogLevel(-1)
    return vosk.KaldiRecognizer(vosk.Model(str(MODEL_DIR)), 16000, json.dumps(GRAMMAR))


class WakeListener:
    def __init__(self, on_wake: Callable[[], None], on_error: Callable[[str], None], open_source=None,
                 make_recognizer=None, cooldown: float = 2.0, retry: float = 30.0, clock=time.monotonic):
        self.on_wake, self.on_error = on_wake, on_error
        self.open_source = open_source or _Mic
        self.make_recognizer = make_recognizer or _vosk
        self.cooldown, self.retry, self.clock = cooldown, retry, clock
        self._rec = None
        self._src = None
        self._dead = False  # no model: never retry
        self._paused = False
        self._next_try = 0.0
        self._quiet_until = 0.0
        self._lock = threading.Lock()
        self._running = False
        self._mic_told = False  # tell about a busy/missing mic once, not every 30 s

    # -- one round: open what is missing, read 0.25 s, look for the wake phrase ----------------
    def step(self) -> bool:
        with self._lock:
            if self._dead or self._paused:
                return False
            if self._rec is None:
                try:
                    self._rec = self.make_recognizer()
                except Exception as e:  # no model folder, or Vosk could not load it
                    log.warning("wake model: %s", e)
                    self._dead = True
                    self.on_error(MODEL_ERROR)
                    return False
            if self._src is None:
                if self.clock() < self._next_try:
                    return False
                try:
                    self._src = self.open_source()
                    self._mic_told = False
                except Exception:
                    self._next_try = self.clock() + self.retry
                    self._mic_problem()
                    return False
            src, rec = self._src, self._rec
        try:
            data = src.read()
        except Exception:
            with self._lock:
                if self._paused or src is not self._src:  # pause() closed it under us: not a mic problem
                    return False
                self._close()
                self._next_try = self.clock() + self.retry
                self._mic_problem()
            return False
        if rec.AcceptWaveform(data):
            text = json.loads(rec.Result()).get("text", "")
        else:
            text = json.loads(rec.PartialResult()).get("partial", "")
        if is_wake(text):
            rec.Reset()
            if self.clock() >= self._quiet_until:
                self._quiet_until = self.clock() + self.cooldown
                self.on_wake()
        return True

    def _mic_problem(self) -> None:
        if not self._mic_told:
            self._mic_told = True
            self.on_error(MIC_ERROR)

    def _close(self) -> None:
        if self._src is not None:
            try:
                self._src.close()
            except Exception:
                pass
            self._src = None

    # -- control ------------------------------------------------------------------------
    def pause(self) -> None:
        """Voice mode has the microphone: let go of it."""
        with self._lock:
            self._paused = True
            self._close()

    def resume(self) -> None:
        with self._lock:
            self._paused = False
            self._next_try = 0.0

    def start(self) -> None:
        self._running = True
        threading.Thread(target=self._loop, name="bsm-wake", daemon=True).start()

    def stop(self) -> None:
        self._running = False
        with self._lock:
            self._close()

    def _loop(self) -> None:
        while self._running:
            try:
                busy = self.step()
            except Exception:
                log.exception("wake listener")
                busy = False
            if not busy:
                time.sleep(0.5)
