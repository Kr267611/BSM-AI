"""The release signing key script. Run: uv run --no-project --with cryptography --with pytest pytest -q apps/android/scripts"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12

sys.path.insert(0, str(Path(__file__).parent))
import make_signing_key  # noqa: E402


def test_keystore_opens_with_the_printed_password(tmp_path):
    out = tmp_path / "bsm-ai-android.p12"
    password = make_signing_key.make(out)
    key, cert, _ = pkcs12.load_key_and_certificates(out.read_bytes(), password.encode())
    assert isinstance(key, rsa.RSAPrivateKey) and key.key_size == 4096
    assert (cert.not_valid_after_utc - cert.not_valid_before_utc).days > 365 * 25
    assert pkcs12.load_pkcs12(out.read_bytes(), password.encode()).key.key_size == 4096


def test_alias_is_bsm_ai(tmp_path):
    out = tmp_path / "k.p12"
    password = make_signing_key.make(out)
    assert pkcs12.load_pkcs12(out.read_bytes(), password.encode()).cert.friendly_name == b"bsm-ai"


@pytest.mark.skipif(not shutil.which("keytool"), reason="needs Java's keytool")
def test_java_reads_the_keystore(tmp_path):
    out = tmp_path / "k.p12"
    password = make_signing_key.make(out)
    r = subprocess.run(["keytool", "-list", "-keystore", str(out), "-storetype", "PKCS12", "-storepass", password],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "bsm-ai" in r.stdout


def test_never_overwrites_a_key(tmp_path):
    out = tmp_path / "k.p12"
    out.write_bytes(b"old")
    with pytest.raises(SystemExit):
        make_signing_key.make(out)
    assert out.read_bytes() == b"old"


def test_printed_password_line_is_exactly_the_password(tmp_path, monkeypatch, capsys):
    # The person copies the line under ANDROID_KEYSTORE_PASSWORD into GitHub: no stray spaces on it.
    out = tmp_path / "k.p12"
    monkeypatch.setattr(sys, "argv", ["make_signing_key.py", str(out)])
    make_signing_key.main()
    lines = capsys.readouterr().out.splitlines()
    password = lines[lines.index("ANDROID_KEYSTORE_PASSWORD") + 1]
    assert password == password.strip() and len(password) >= 32
    pkcs12.load_key_and_certificates(out.read_bytes(), password.encode())
    assert lines[lines.index("ANDROID_KEYSTORE_B64") + 1] == lines[lines.index("ANDROID_KEYSTORE_B64") + 1].strip()
