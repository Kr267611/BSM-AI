"""A thin yellow frame around the screen while BSM AI is using it. Clicks go straight through it."""

from __future__ import annotations

import ctypes
import threading
import time

from watch import BorderTimer

COLOR = "#FFC400"
THICK = 6
KEY = "#010203"  # painted, then made fully transparent
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x80000, 0x20, 0x80


class Border:
    def __init__(self):
        self.timer = BorderTimer()
        threading.Thread(target=self._run, name="bsm-border", daemon=True).start()

    def touch(self) -> None:
        self.timer.touch(time.monotonic())

    def _run(self) -> None:
        import tkinter as tk

        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        w, h = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{w}x{h}+0+0")
        root.configure(bg=COLOR)
        root.attributes("-transparentcolor", KEY)
        tk.Frame(root, bg=KEY).place(x=THICK, y=THICK, width=w - 2 * THICK, height=h - 2 * THICK)
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW)
        root.withdraw()
        shown = False

        def poll():
            nonlocal shown
            want = self.timer.visible(time.monotonic())
            if want and not shown:
                root.deiconify()
                root.attributes("-topmost", True)
            elif shown and not want:
                root.withdraw()
            shown = want
            root.after(200, poll)

        poll()
        root.mainloop()
