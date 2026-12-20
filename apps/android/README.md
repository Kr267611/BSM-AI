# BSM AI for Android

The BSM AI chat on a phone, and the phone as a device the AI can reach: it opens apps, a WhatsApp chat, the call
screen, a map or a website when the person asks, from the phone's chat or from BSM AI on their computer. The person
presses Send or Call themselves. Design: `docs/superpowers/specs/2026-12-20-android-phone-control-design.md`.

```
core/   plain Kotlin, no Android: the WebSocket protocol, phone numbers, app search, intents, pairing (PKCE),
        update versions and hashes. Tested on any computer with Java 17.
app/    the Android app (com.bsmai.phone): chat WebView, Setup screen, pairing, the connection service,
        opening apps, updates.
scripts/make_signing_key.py   makes the release signing key (once).
scripts/release_version.py    which version a release run builds (a tag, or PHONE_VERSION on main).
```

## Build and test

Core tests need only Java 17 and Gradle 8.14:

```powershell
cd apps/android; gradle :core:test
```

The app needs the Android SDK (Android Studio, or `ANDROID_HOME`). Without one, Gradle builds only `core`.

```powershell
cd apps/android; gradle :app:assembleDebug     # app/build/outputs/apk/debug/app-debug.apk
```

CI (`.github/workflows/android.yml`) runs on every push that touches `apps/android`: core tests, a debug APK
uploaded as the artifact **bsm-ai-phone-debug** (open the run on GitHub, Actions tab, and download it), the signing
script tests, and a release build signed with a throwaway key to prove the release setup works.

## The signing key (once)

Android installs an update only if it is signed with the same key as the installed app. Make the key once, on a
computer you trust:

```powershell
uv run --no-project --with cryptography apps/android/scripts/make_signing_key.py
```

Run it outside the repository folder or give it a path there, for example
`... make_signing_key.py "$HOME\bsm-ai-android.p12"`, so the key can never be committed. It prints the password
under **ANDROID_KEYSTORE_PASSWORD** (double-click the line to copy it). The long **ANDROID_KEYSTORE_B64** value is
easiest to copy with:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\bsm-ai-android.p12")) | Set-Clipboard
```

In GitHub: Settings, Secrets and variables, Actions, New repository secret, add **ANDROID_KEYSTORE_PASSWORD** and
**ANDROID_KEYSTORE_B64**. Spaces and line breaks from the paste do not matter; the release checks that the password
opens the key and says so if not. Keep the `.p12` file and the password somewhere safe (not in git, not in chat). If the key is lost, make a new one: everyone
then uninstalls the app and installs it once more.

## Release

1. Set `PHONE_VERSION` in `apps/api/app/pc_link.py` to the new version (now `0.2.0`) and push to `main`.
2. `.github/workflows/android-release.yml` sees the new version (`scripts/release_version.py`) and, when there is no
   release `android-v<version>` yet, builds the signed `BSM-AI.apk` and `BSM-AI.apk.sha256`, makes the tag and
   attaches them to a release that is not marked "latest" (the desktop app's download uses the latest release).
   Pushing the tag by hand (`git tag android-v0.2.0; git push origin android-v0.2.0`) still works too.

`GET /api/phone/version` names the exact release, so the website's **Get the Android app** button and the update
check in the app both point at it. The app asks at start and then once a day; when a newer version is out it shows
"BSM AI <version> is ready" with **Install**, downloads the APK, checks the SHA-256 and opens Android's installer.
The first time, Android asks to allow BSM AI to install apps.

A debug APK from CI is signed with a different key, so a release cannot install over it: uninstall the test build
first.

## Testing on a real phone

Install the debug APK from the CI artifact (allow your browser or file manager to install apps when Android asks).
An admin turns on **Phone control** on the Connectors page and gives the person the Phone control module.

1. Open BSM AI, tap **Connect this phone**: Chrome asks you to approve; after that the app opens signed in.
2. The chat and the mic work in the app.
3. In the phone's chat: "WhatsApp kholo", "9876543210 pe call screen kholo", "Surat ka map dikhao" (approval card),
   "bsm website kholo" (approval card).
4. "Ramesh ko WhatsApp pe hi bhejo" (a name saved in the phone): the first time, Android asks to allow contacts; allow
   it and ask again. The chat with Ramesh opens with "hi" typed; you press Send. "Kisi ko bhi hi bhejo" opens WhatsApp's
   "Send to" list with "hi" ready.
5. In the PC chat, with the phone locked or the app in the background: "mere phone pe WhatsApp kholo". A
   notification appears on the phone; tapping it opens WhatsApp.
6. Tap **Disconnect** on the "BSM AI is connected" notification: the phone disappears from Connectors.

Also check the Setup screen steps (notifications, contacts, battery Unrestricted). Some phones (Xiaomi, Oppo, Vivo, Realme)
also need BSM AI allowed under Auto-start to stay connected.

## Testing screen control (0.2.0)

Design: `docs/superpowers/specs/2026-12-20-phone-screen-control-design.md`.

1. Setup screen, on Android 13 or newer: **Allow restricted settings** (App info, the ⋮ menu, Allow restricted
   settings), then **Turn on BSM AI in Accessibility**. The step shows ✓ and the phone's row on Connectors stops
   saying "Accessibility is off on the phone".
2. On Connectors, turn on **Screen** for the phone (new phones start with it off).
3. "Ramesh ko WhatsApp pe hi bhejo": one card with the number and "hi"; after Approve WhatsApp opens, "hi" is sent
   and the chat says it was sent. In Permission mode Auto there is no card: the chat shows "Auto" with the number and
   the text. Without Accessibility the AI only opens the chat with "hi" typed.
4. A screen job, for example "WhatsApp mein Ramesh ki chat kholo aur last message batao": a plan card, then the bar
   "BSM AI is using your phone" with **Stop** at the top. A Send-type tap asks its own card; when you chat from the
   phone, the bar says "Waiting for your OK in BSM AI" and **Open** brings the chat to the front.
5. Press **Stop** during a job: the AI stops and says what was done.
6. Ask it to open a bank or UPI app and read it: refused ("... is open; BSM AI does not read or use it").
7. Lock the phone and ask for a screen job: "The phone is locked. Ask the person to unlock it."
8. Leave a job without an action for 2 minutes: the bar goes away.
