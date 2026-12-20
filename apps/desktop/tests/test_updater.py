"""The app updates itself: where it downloads from, how it checks the file, when it installs. No network."""

import hashlib
import io

import pytest

import main
import updater

BASE = "https://github.com/Kr267611/BSM-AI/releases/download/desktop-v0.1.2/"


def test_downloads_only_from_this_repos_release():
    assert updater.release_url("0.1.2") == BASE + "BSM-AI-Setup.exe"
    assert updater.release_url("0.1.2", "BSM-AI-Setup.exe.sha256") == BASE + "BSM-AI-Setup.exe.sha256"
    for bad in ("", "0.1", "0.1.2/../../x", "0.1.2?x=1", "https://evil.example/a.exe", None, "1.2.3 "):
        with pytest.raises(ValueError):
            updater.release_url(bad)


def test_parse_sha256():
    digest = "a" * 64
    assert updater.parse_sha256(f"{digest}  BSM-AI-Setup.exe\n") == digest
    assert updater.parse_sha256(digest.upper()) == digest
    assert updater.parse_sha256("") is None
    assert updater.parse_sha256("not a hash") is None
    assert updater.parse_sha256("a" * 63) is None


def fake_net(files: dict[str, bytes]):
    opened = []

    def open_url(url):
        opened.append(url)
        if url not in files:
            raise OSError("404")
        return io.BytesIO(files[url])

    return open_url, opened


def test_download_checks_the_file(tmp_path):
    exe = b"MZ installer bytes" * 1000
    good = hashlib.sha256(exe).hexdigest()
    open_url, opened = fake_net({BASE + "BSM-AI-Setup.exe": exe,
                                 BASE + "BSM-AI-Setup.exe.sha256": f"{good}  BSM-AI-Setup.exe".encode()})
    (tmp_path / "BSM-AI-Setup-0.1.1.exe").write_bytes(b"old")
    path = updater.download("0.1.2", tmp_path, open_url)
    assert path == tmp_path / "BSM-AI-Setup-0.1.2.exe" and path.read_bytes() == exe
    assert not (tmp_path / "BSM-AI-Setup-0.1.1.exe").exists()  # older downloads are removed
    assert all(u.startswith(BASE) for u in opened)
    # Already downloaded and still good: not downloaded again.
    opened.clear()
    assert updater.download("0.1.2", tmp_path, open_url) == path
    assert opened == [BASE + "BSM-AI-Setup.exe.sha256"]


def test_a_wrong_or_missing_file_is_never_kept(tmp_path):
    exe = b"MZ tampered"
    open_url, _ = fake_net({BASE + "BSM-AI-Setup.exe": exe, BASE + "BSM-AI-Setup.exe.sha256": b"b" * 64})
    with pytest.raises(updater.UpdateError):
        updater.download("0.1.2", tmp_path, open_url)
    assert list(tmp_path.iterdir()) == []
    open_url, _ = fake_net({BASE + "BSM-AI-Setup.exe": exe})  # no checksum published yet
    with pytest.raises(updater.UpdateError):
        updater.download("0.1.2", tmp_path, open_url)
    assert list(tmp_path.iterdir()) == []
    open_url, _ = fake_net({})  # the release is not there yet
    with pytest.raises(updater.UpdateError):
        updater.download("0.1.2", tmp_path, open_url)


def test_a_too_big_download_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "MAX_BYTES", 10)
    exe = b"x" * 11
    open_url, _ = fake_net({BASE + "BSM-AI-Setup.exe": exe,
                            BASE + "BSM-AI-Setup.exe.sha256": hashlib.sha256(exe).hexdigest().encode()})
    with pytest.raises(updater.UpdateError):
        updater.download("0.1.2", tmp_path, open_url)
    assert list(tmp_path.iterdir()) == []


def test_installs_silently_with_a_log(tmp_path):
    args = updater.install_args(tmp_path / "BSM-AI-Setup-0.1.2.exe", tmp_path / "install.log")
    assert args == [str(tmp_path / "BSM-AI-Setup-0.1.2.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                    f"/LOG={tmp_path / 'install.log'}"]


def test_after_start_says_what_happened():
    assert updater.after_start({}, "0.1.2") == ({}, None)
    changes, note = updater.after_start({"updating_to": "0.1.2"}, "0.1.2")
    assert changes == {"updating_to": None} and note == "BSM AI was updated to 0.1.2."
    changes, note = updater.after_start({"updating_to": "0.1.2"}, "0.1.1")  # it started still old: failed
    assert changes == {"updating_to": None, "update_failed": "0.1.2"} and "could not update" in note
    assert updater.after_start({"updating_to": "0.1.2"}, "0.1.3") == ({"updating_to": None}, None)


def test_should_install_once_per_version():
    assert updater.should_install("0.1.1", "0.1.2", None)
    assert not updater.should_install("0.1.2", "0.1.2", None)
    assert not updater.should_install("0.1.2", "0.1.1", None)
    assert not updater.should_install("0.1.1", "0.1.2", "0.1.2")  # failed before: by hand from the tray
    assert updater.should_install("0.1.1", "0.1.3", "0.1.2")
    assert not updater.should_install("0.1.1", "../x", None)


def test_installs_only_when_the_person_is_not_using_it():
    assert updater.ready_to_install(window_visible=False, screen_busy=False)
    assert not updater.ready_to_install(window_visible=True, screen_busy=False)
    assert not updater.ready_to_install(window_visible=False, screen_busy=True)


def test_main_still_has_newer():
    assert main.newer is updater.newer
