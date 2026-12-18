"""Screen control: runs one member of Claude's computer toolset on this PC's main screen.

Off unless config.toml has [screen] enabled = true. Claude sees screenshots scaled
to fit MAX_W x MAX_H and gives coordinates in that space; they are mapped back to
real pixels here. If the mouse is not where this program left it, a person is using
the PC: that question's screen session is paused and every later action refused.
"""

import base64
import io
import sys
import time

from PIL import Image

MAX_W, MAX_H = 1280, 800
THUMB_W = 360
MAX_WAIT = 10
MAX_REPEAT = 20
MAX_TYPE = 2000
MOVED_PX = 8  # the mouse this far from where we left it = a person took over
TAKEN_OVER = ("Someone moved the mouse on the PC, so a person is working there. BSM AI stopped screen control "
              "for this question; only screenshots are allowed now.")

LOOK = {"screenshot", "zoom", "cursor_position", "wait"}
ACT = {"left_click", "right_click", "middle_click", "double_click", "triple_click", "mouse_move",
       "left_click_drag", "scroll", "type", "key"}
MEMBERS = LOOK | ACT
OFF = ["left_mouse_down", "left_mouse_up", "hold_key"]  # told to the server: not offered to Claude

KEYS = {
    "return": "enter", "enter": "enter", "kp_enter": "enter", "escape": "esc", "esc": "esc",
    "tab": "tab", "space": "space", "backspace": "backspace", "delete": "delete", "del": "delete",
    "insert": "insert", "home": "home", "end": "end", "page_up": "pageup", "pageup": "pageup",
    "prior": "pageup", "page_down": "pagedown", "pagedown": "pagedown", "next": "pagedown",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "ctrl": "ctrl", "control": "ctrl", "control_l": "ctrl", "control_r": "ctrl",
    "alt": "alt", "alt_l": "alt", "alt_r": "alt", "shift": "shift", "shift_l": "shift", "shift_r": "shift",
    "super": "win", "super_l": "win", "win": "win", "windows": "win", "meta": "win", "cmd": "win",
    "menu": "apps", "print": "printscreen", "caps_lock": "capslock", "num_lock": "numlock",
    "minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".", "slash": "/",
}
KEYS.update({f"f{i}": f"f{i}" for i in range(1, 13)})


class ScreenError(Exception):
    """Shown to Claude (and the user) as the action's error."""


def keys_for(combo: str) -> list[str]:
    """Claude's key names ("Return", "ctrl+s", "Page_Down") as pyautogui names."""
    out = []
    for part in str(combo or "").split("+"):
        k = part.strip()
        name = KEYS.get(k.lower()) or (k.lower() if len(k) == 1 and k.isprintable() else None)
        if not name:
            raise ScreenError(f"Unknown key: '{k}'")
        out.append(name)
    if not out:
        raise ScreenError("No key given")
    return out


def _b64_jpeg(img: Image.Image, quality: int) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def _fit(img: Image.Image, w: int, h: int, enlarge: bool = False) -> Image.Image:
    scale = min(w / img.width, h / img.height)
    if not enlarge:
        scale = min(1.0, scale)
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    return img if size == img.size else img.resize(size, Image.LANCZOS)


class Screen:
    def __init__(self, backend=None, max_w: int = MAX_W, max_h: int = MAX_H):
        self.b = backend or real_backend()
        self.max_w, self.max_h = max_w, max_h
        self.left_at: tuple[int, int] | None = None  # where this program last put the mouse
        self.paused: set[str] = set()

    # -- coordinates ------------------------------------------------------------------
    def _scale(self) -> float:
        w, h = self.b.size()
        return min(1.0, self.max_w / w, self.max_h / h)

    def shot_size(self) -> tuple[int, int]:
        w, h = self.b.size()
        s = self._scale()
        return round(w * s), round(h * s)

    def _real(self, xy) -> tuple[int, int]:
        if not (isinstance(xy, (list, tuple)) and len(xy) == 2 and all(isinstance(v, (int, float)) for v in xy)):
            raise ScreenError("coordinate [x, y] is needed")
        w, h = self.b.size()
        s = self._scale()
        return (min(w - 1, max(0, round(xy[0] / s))), min(h - 1, max(0, round(xy[1] / s))))

    # -- the person-took-over check ----------------------------------------------------
    def _check_hands_off(self, session: str) -> None:
        if session in self.paused:
            raise ScreenError(TAKEN_OVER)
        if self.left_at is not None:
            x, y = self.b.position()
            if abs(x - self.left_at[0]) > MOVED_PX or abs(y - self.left_at[1]) > MOVED_PX:
                self.paused.add(session)
                self.left_at = None
                raise ScreenError(TAKEN_OVER)

    # -- one call ---------------------------------------------------------------------
    def call(self, member: str, args: dict, session: str) -> dict:
        if member not in MEMBERS:
            raise ScreenError(f"'{member}' is turned off on this PC")
        args = args if isinstance(args, dict) else {}
        if member in ACT:
            self._check_hands_off(session)
        out = getattr(self, "_" + member)(args)
        if member in ACT:
            self.left_at = tuple(self.b.position())
        return out

    def _image(self, img: Image.Image, enlarge: bool = False) -> dict:
        shot = _fit(img, self.max_w, self.max_h, enlarge)
        return {"image": _b64_jpeg(shot, 75), "thumb": _b64_jpeg(_fit(img, THUMB_W, THUMB_W * 4), 50),
                "width": shot.width, "height": shot.height}

    def _screenshot(self, args):
        img = self.b.grab()
        if self.left_at is None:
            self.left_at = tuple(self.b.position())
        return self._image(img)

    def _zoom(self, args):
        region = args.get("region")
        if not (isinstance(region, (list, tuple)) and len(region) == 4):
            raise ScreenError("region [x0, y0, x1, y1] is needed")
        x0, y0 = self._real(region[:2])
        x1, y1 = self._real(region[2:])
        if x1 <= x0 or y1 <= y0:
            raise ScreenError("region is reversed: give the top-left corner first, then the bottom-right")
        return self._image(self.b.grab().crop((x0, y0, x1, y1)), enlarge=True)  # zoom = see small text bigger

    def _cursor_position(self, args):
        x, y = self.b.position()
        s = self._scale()
        return {"text": f"{round(x * s)}, {round(y * s)}"}

    def _wait(self, args):
        try:
            seconds = float(args.get("duration", 1))
        except (TypeError, ValueError):
            seconds = 1
        self.b.sleep(max(0, min(MAX_WAIT, seconds)))
        return {"text": "OK"}

    def _mods(self, args) -> list[str]:
        return keys_for(args["text"]) if args.get("text") else []

    def _click(self, args, button="left", clicks=1):
        if args.get("coordinate") is not None:
            x, y = self._real(args["coordinate"])
        else:
            x, y = self.b.position()
        self.b.click(x, y, button, clicks, self._mods(args))
        return {"text": "OK"}

    def _left_click(self, args):
        return self._click(args)

    def _right_click(self, args):
        return self._click(args, "right")

    def _middle_click(self, args):
        return self._click(args, "middle")

    def _double_click(self, args):
        return self._click(args, clicks=2)

    def _triple_click(self, args):
        return self._click(args, clicks=3)

    def _mouse_move(self, args):
        self.b.move(*self._real(args.get("coordinate")))
        return {"text": "OK"}

    def _left_click_drag(self, args):
        x0, y0 = self._real(args.get("start_coordinate"))
        x1, y1 = self._real(args.get("coordinate"))
        self.b.drag(x0, y0, x1, y1, self._mods(args))
        return {"text": "OK"}

    def _scroll(self, args):
        direction = args.get("scroll_direction")
        if direction not in ("up", "down", "left", "right"):
            raise ScreenError("scroll_direction must be up, down, left or right")
        amount = max(1, min(MAX_REPEAT, int(args.get("scroll_amount") or 3)))
        x, y = self._real(args["coordinate"]) if args.get("coordinate") is not None else self.b.position()
        self.b.scroll(x, y, direction, amount, self._mods(args))
        return {"text": "OK"}

    def _type(self, args):
        text = str(args.get("text", ""))
        if not text or len(text) > MAX_TYPE:
            raise ScreenError(f"type needs 1 to {MAX_TYPE} characters")
        self.b.write(text)
        return {"text": "OK"}

    def _key(self, args):
        repeat = max(1, min(MAX_REPEAT, int(args.get("repeat") or 1)))
        self.b.press(keys_for(args.get("text")), repeat)
        return {"text": "OK"}


class RealBackend:
    """The PC's primary screen, mouse and keyboard."""

    def __init__(self):
        if sys.platform == "win32":  # same pixels for screenshots and clicks on scaled (125%, 150%) displays
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass
        import mss
        import pyautogui

        pyautogui.FAILSAFE = False  # the takeover check is the stop; a corner fail-safe would crash mid-call
        pyautogui.PAUSE = 0.05
        self.gui = pyautogui
        self.mss = mss

    def size(self):
        with self.mss.mss() as m:
            mon = m.monitors[1]
            return mon["width"], mon["height"]

    def grab(self):
        with self.mss.mss() as m:
            raw = m.grab(m.monitors[1])
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    def position(self):
        p = self.gui.position()
        return int(p[0]), int(p[1])

    def move(self, x, y):
        self.gui.moveTo(x, y, duration=0.1)

    def _hold(self, modifiers, action):
        for k in modifiers:
            self.gui.keyDown(k)
        try:
            action()
        finally:
            for k in reversed(modifiers):
                self.gui.keyUp(k)

    def click(self, x, y, button, clicks, modifiers):
        self._hold(modifiers, lambda: self.gui.click(x, y, clicks=clicks, interval=0.08, button=button))

    def drag(self, x0, y0, x1, y1, modifiers):
        def go():
            self.gui.moveTo(x0, y0)
            self.gui.dragTo(x1, y1, duration=0.4, button="left")
        self._hold(modifiers, go)

    def scroll(self, x, y, direction, amount, modifiers):
        notch = 120 if sys.platform == "win32" else 1  # Windows wheel units are 1/120 of a notch
        def go():
            self.gui.moveTo(x, y)
            if direction in ("up", "down"):
                self.gui.scroll(amount * notch * (1 if direction == "up" else -1))
            else:
                self.gui.hscroll(amount * notch * (1 if direction == "right" else -1))
        self._hold(modifiers, go)

    def write(self, text):
        if text.isascii():
            self.gui.write(text, interval=0.02)
        else:  # Hindi and other non-ASCII text: paste it
            import pyperclip
            pyperclip.copy(text)
            self.gui.hotkey("ctrl", "v")

    def press(self, keys, repeat):
        for _ in range(repeat):
            self.gui.hotkey(*keys)

    def sleep(self, seconds):
        time.sleep(seconds)


def real_backend():
    return RealBackend()
