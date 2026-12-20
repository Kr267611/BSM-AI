#!/usr/bin/env bash
# Used by .github/workflows/android-release.yml: writes the release key from the secrets ANDROID_KEYSTORE_B64 and
# ANDROID_KEYSTORE_PASSWORD (env KEYSTORE_B64, KEYSTORE_PASSWORD) to the file $1 and checks the password opens it.
# Spaces and line breaks a paste adds (Windows adds \r) are dropped; neither value ever contains one.
set -uo pipefail
out="$1"
if [ -z "${KEYSTORE_B64:-}" ] || [ -z "${KEYSTORE_PASSWORD:-}" ]; then
  echo "::error::Add the ANDROID_KEYSTORE_B64 and ANDROID_KEYSTORE_PASSWORD secrets (see apps/android/README.md)"
  exit 1
fi
if ! printf '%s' "$KEYSTORE_B64" | tr -d '[:space:]' | base64 -d > "$out" 2>/dev/null; then
  echo "::error::ANDROID_KEYSTORE_B64 is not a whole key. Copy it again with the clipboard command in apps/android/README.md."
  exit 1
fi
KEYSTORE_PW="$(printf '%s' "$KEYSTORE_PASSWORD" | tr -d '[:space:]')"
export KEYSTORE_PW
if ! keytool -list -keystore "$out" -storetype PKCS12 -storepass:env KEYSTORE_PW > /dev/null 2>&1; then
  echo "::error::ANDROID_KEYSTORE_PASSWORD does not open the key in ANDROID_KEYSTORE_B64 (or that is not a whole key). Both must come from the same run of make_signing_key.py."
  exit 1
fi
