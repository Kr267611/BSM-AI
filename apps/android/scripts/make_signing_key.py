"""Make the key that signs the released BSM AI phone app.

Run once, on a computer you trust:

    uv run --no-project --with cryptography apps/android/scripts/make_signing_key.py

It writes bsm-ai-android.p12 next to where you run it and prints the two GitHub secrets to add
(ANDROID_KEYSTORE_B64 and ANDROID_KEYSTORE_PASSWORD). Keep the .p12 file and the password somewhere
safe and never commit them: every update of the app must be signed with this same key, or phones
will refuse to install it.
"""

import base64
import datetime
import secrets
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

ALIAS = b"bsm-ai"
YEARS = 30


def make(out: Path) -> str:
    """Write a new PKCS12 keystore to `out` and return its password. Never overwrites a file."""
    if out.exists():
        sys.exit(f"{out} already exists. Keep using that key; a new key cannot update the installed app.")
    password = secrets.token_urlsafe(24)
    key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BSM AI"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "BSM AI")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365 * YEARS))
        .sign(key, hashes.SHA256())
    )
    # PBESv2 (AES-256) so Java's keytool and Android's apksigner can open it.
    encryption = (
        serialization.PrivateFormat.PKCS12.encryption_builder()
        .kdf_rounds(100000)
        .key_cert_algorithm(pkcs12.PBES.PBESv2SHA256AndAES256CBC)
        .hmac_hash(hashes.SHA256())
        .build(password.encode())
    )
    out.write_bytes(pkcs12.serialize_key_and_certificates(ALIAS, key, cert, None, encryption))
    return password


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "bsm-ai-android.p12")
    password = make(out)
    print(f"Wrote {out}. Keep it and the password safe; never commit them.\n")
    print("Add these two secrets in GitHub: Settings > Secrets and variables > Actions > New repository secret\n")
    print("ANDROID_KEYSTORE_PASSWORD")
    print(password)
    print()
    print("ANDROID_KEYSTORE_B64")
    print(base64.b64encode(out.read_bytes()).decode())


if __name__ == "__main__":
    main()
