"""The release workflow's key step (decode_keystore.sh): pastes from Windows carry \r and line breaks."""

import base64
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_signing_key  # noqa: E402

SCRIPT = Path(__file__).parent / "decode_keystore.sh"
pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("keytool")), reason="needs bash and keytool")


def run(tmp_path, b64, password):
    out = tmp_path / "decoded.p12"
    env = {**os.environ, "KEYSTORE_B64": b64, "KEYSTORE_PASSWORD": password}
    r = subprocess.run(["bash", str(SCRIPT), str(out)], env=env, capture_output=True, text=True)
    return r, out


@pytest.fixture(scope="module")
def key(tmp_path_factory):
    p12 = tmp_path_factory.mktemp("key") / "k.p12"
    return p12, make_signing_key.make(p12)


def test_a_windows_paste_still_decodes(tmp_path, key):
    p12, password = key
    b64 = base64.b64encode(p12.read_bytes()).decode()
    pasted = "\r\n".join(b64[i:i + 76] for i in range(0, len(b64), 76)) + "\r\n"
    r, out = run(tmp_path, pasted, password + " \r\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert out.read_bytes() == p12.read_bytes()


def test_a_wrong_password_says_so(tmp_path, key):
    p12, _ = key
    r, _ = run(tmp_path, base64.b64encode(p12.read_bytes()).decode(), "not-the-password")
    assert r.returncode == 1 and "does not open" in r.stdout


def test_text_that_is_not_the_key_says_so(tmp_path, key):
    r, _ = run(tmp_path, "ANDROID_KEYSTORE_B64 MIIQ...", key[1])
    assert r.returncode == 1 and "not a whole key" in r.stdout


def test_missing_secrets_say_which(tmp_path):
    r, _ = run(tmp_path, "", "")
    assert r.returncode == 1 and "ANDROID_KEYSTORE_B64 and ANDROID_KEYSTORE_PASSWORD" in r.stdout
