"""Device key and login token are kept encrypted for this Windows user (DPAPI)."""

import sys

import pytest

import secrets_store as ss

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")


def test_round_trip(tmp_path):
    st = ss.Store(tmp_path)
    st.save("device_key", "bsmpc_sample_value")
    assert st.load("device_key") == "bsmpc_sample_value"
    st.delete("device_key")
    assert st.load("device_key") is None


def test_file_does_not_contain_value(tmp_path):
    ss.Store(tmp_path).save("token", "very-secret-token-123")
    raw = (tmp_path / "token.bin").read_bytes()
    assert b"very-secret-token-123" not in raw and "very-secret-token-123".encode("utf-16-le") not in raw


def test_missing_and_corrupt_load_none(tmp_path):
    st = ss.Store(tmp_path)
    assert st.load("nothing") is None
    (tmp_path / "token.bin").write_bytes(b"not dpapi")
    assert st.load("token") is None
    st.delete("nothing")  # deleting what isn't there is fine


def test_settings_round_trip(tmp_path):
    st = ss.Store(tmp_path / "new")
    assert st.settings() == {}
    st.save_settings({"email": "ramesh@bhaskarsilkmills.in", "wake_on": False})
    assert ss.Store(tmp_path / "new").settings() == {"email": "ramesh@bhaskarsilkmills.in", "wake_on": False}
    (tmp_path / "new" / "settings.json").write_text("{bad", encoding="utf-8")
    assert st.settings() == {}


def test_bad_names_refused(tmp_path):
    with pytest.raises(ValueError):
        ss.Store(tmp_path).save("../x", "v")
