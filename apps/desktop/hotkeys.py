"""Global keys: Esc twice stops BSM AI on the screen; Ctrl+Shift+Space opens voice mode."""

from __future__ import annotations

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
