"""'Hey BSM' wake listener, with a fake microphone and a fake recognizer."""

import json

import pytest

import wake


@pytest.mark.parametrize("text", ["hey b s m", "Hey BSM", "hi b.s.m.", "hey b s m notepad kholo", "okay bsm"])
def test_is_wake_true(text):
    assert wake.is_wake(text)


@pytest.mark.parametrize("text", ["b s m", "hey", "they b s m", "hey bsmx", "", "[unk]"])
def test_is_wake_false(text):
    assert not wake.is_wake(text)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Source:
    def __init__(self, log):
        self.log = log
        log.append("open")

    def read(self):
        return b"\0" * 8000

    def close(self):
        self.log.append("close")


class Rec:
    """Each read returns the next (final?, text) from the script."""

    def __init__(self, script):
        self.script = list(script)
        self.resets = 0
        self.now = (False, "")

    def AcceptWaveform(self, data):
        self.now = self.script.pop(0) if self.script else (False, "")
        return self.now[0]

    def Result(self):
        return json.dumps({"text": self.now[1]})

    def PartialResult(self):
        return json.dumps({"partial": self.now[1]})

    def Reset(self):
        self.resets += 1


def make(script, clock=None, open_source=None):
    log, wakes, errors = [], [], []
    rec = Rec(script)
    w = wake.WakeListener(lambda: wakes.append(1), errors.append,
                          open_source=open_source or (lambda: Source(log)),
                          make_recognizer=lambda: rec,
                          clock=clock or Clock())
    return w, wakes, errors, log, rec


def test_wake_calls_once_with_cooldown():
    clock = Clock()
    w, wakes, _e, _l, rec = make([(True, "hey b s m"), (True, "hey b s m"), (True, "hey b s m")], clock=clock)
    w.step()
    clock.t += 1
    w.step()
    assert wakes == [1] and rec.resets >= 1
    clock.t += 2
    w.step()
    assert wakes == [1, 1]


def test_partial_result_also_wakes():
    w, wakes, *_ = make([(False, "hey b s m")])
    w.step()
    assert wakes == [1]


def test_other_speech_does_not_wake():
    w, wakes, *_ = make([(True, "[unk]"), (False, "hi"), (True, "okay")])
    for _ in range(3):
        w.step()
    assert wakes == []


def test_pause_closes_source_and_resume_reopens():
    w, _w, _e, log, _r = make([])
    w.step()
    w.pause()
    assert log == ["open", "close"]
    w.step()
    assert log == ["open", "close"]  # paused: microphone stays free
    w.resume()
    w.step()
    assert log == ["open", "close", "open"]


def test_mic_error_reports_and_retries():
    clock = Clock()
    tries = []

    def broken():
        tries.append(clock.t)
        if len(tries) == 1:
            raise OSError("device busy")
        return Source([])

    w, wakes, errors, _l, _r = make([(True, "hey bsm")] * 3, clock=clock, open_source=broken)
    w.step()
    assert errors == [wake.MIC_ERROR] and tries == [0.0]
    clock.t = 10
    w.step()
    assert tries == [0.0]  # waits 30 s before trying again
    clock.t = 31
    w.step()
    assert tries == [0.0, 31] and wakes == [1]


def test_missing_model_reports_without_retry():
    clock = Clock()
    calls = []

    def no_model():
        calls.append(1)
        raise FileNotFoundError("vosk-model")

    log, errors = [], []
    w = wake.WakeListener(lambda: None, errors.append, open_source=lambda: Source(log),
                          make_recognizer=no_model, clock=clock)
    w.step()
    clock.t = 100
    w.step()
    assert errors == [wake.MODEL_ERROR] and calls == [1] and log == []


def test_broken_model_reports_without_retry():
    def broken():
        raise RuntimeError("Failed to create a model")

    errors = []
    w = wake.WakeListener(lambda: None, errors.append, open_source=lambda: Source([]), make_recognizer=broken,
                          clock=Clock())
    w.step()
    w.step()
    assert errors == [wake.MODEL_ERROR]


def test_busy_mic_reported_once_until_it_works_again():
    clock = Clock()
    state = {"fail": True}

    def mic():
        if state["fail"]:
            raise OSError("busy")
        return Source([])

    w, _w, errors, _l, _r = make([], clock=clock, open_source=mic)
    for t in (0, 31, 62):  # three failed tries, 30 s apart
        clock.t = t
        w.step()
    assert errors == [wake.MIC_ERROR]
    state["fail"] = False
    clock.t = 93
    w.step()  # works again
    w.pause()
    w.resume()
    state["fail"] = True
    w.step()
    assert errors == [wake.MIC_ERROR, wake.MIC_ERROR]
