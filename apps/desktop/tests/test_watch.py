"""Esc Esc stops BSM AI on the screen; the yellow border shows while it is acting."""

import pytest

import screen as screen_mod
import watch


class FakeBackend:
    def size(self):
        return (1920, 1080)

    def position(self):
        return (10, 10)

    def sleep(self, s):
        pass


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_esc_twice_quickly_stops():
    clock = Clock()
    e = watch.EscEsc(clock=clock)
    assert e.press() is False
    clock.t += 0.5
    assert e.press() is True


def test_esc_slow_does_not_stop():
    clock = Clock()
    e = watch.EscEsc(clock=clock)
    e.press()
    clock.t += 0.7
    assert e.press() is False


def test_third_press_starts_over():
    clock = Clock()
    e = watch.EscEsc(clock=clock)
    e.press()
    clock.t += 0.1
    assert e.press() is True
    clock.t += 0.1
    assert e.press() is False


def test_watch_notifies_and_delegates():
    seen = []
    w = watch.ScreenWatch(screen_mod.Screen(FakeBackend()), on_action=lambda: seen.append(1))
    assert w.call("wait", {"duration": 0}, "s1") == {"text": "OK"}
    assert seen == [1]


def test_stop_pauses_current_session():
    s = screen_mod.Screen(FakeBackend())
    w = watch.ScreenWatch(s, on_action=lambda: None)
    w.call("wait", {"duration": 0}, "s1")
    assert w.stop() is True and "s1" in s.paused
    with pytest.raises(screen_mod.ScreenError) as e:
        w.call("left_click", {"coordinate": [5, 5]}, "s1")
    assert str(e.value) == screen_mod.TAKEN_OVER


def test_stop_with_no_session_returns_false():
    w = watch.ScreenWatch(screen_mod.Screen(FakeBackend()), on_action=lambda: None)
    assert w.stop() is False


def test_watch_passes_backend_through():
    s = screen_mod.Screen(FakeBackend())
    w = watch.ScreenWatch(s, on_action=lambda: None)
    assert w.b is s.b and w.paused is s.paused


def test_border_timer_hides_after_three_seconds():
    t = watch.BorderTimer()
    assert t.visible(0) is False
    t.touch(10)
    assert t.visible(10) and t.visible(12.9)
    assert t.visible(13.1) is False


def test_busy_while_bsm_ai_used_the_screen_lately():
    clock = Clock()
    w = watch.ScreenWatch(screen_mod.Screen(FakeBackend()), on_action=lambda: None, clock=clock)
    assert w.busy() is False
    w.call("wait", {"duration": 0}, "s1")
    clock.t += 119
    assert w.busy() is True
    clock.t += 2
    assert w.busy() is False
