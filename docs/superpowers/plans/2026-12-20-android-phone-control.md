# Android Phone Control, Stage 1: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A BSM AI Android app that shows the chat, pairs with one tap, and lets either chat open apps, WhatsApp chats, the
call screen, maps and websites on the person's own phone.

**Architecture:** A phone is a new kind of personal device on the existing `/api/pc/connect` WebSocket. The server owns the
phone tool table (names, descriptions, cards). The Android app is two Gradle modules: `core` (plain Kotlin, all decisions,
tested here and in CI) and `app` (Android glue: WebView, pairing, foreground service, intents, updates; built only in CI).

**Tech Stack:** FastAPI + Postgres (pytest), Next.js 16 (node tests, tsc, eslint, build), Kotlin 2.1 + kotlinx.serialization
+ JUnit 5 (`core`), Android Gradle Plugin 8.x + OkHttp + androidx.webkit + androidx.browser (`app`), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-20-android-phone-control-design.md`

## Global Constraints

- Stage 1 only. No Accessibility service, no screen control, no `final_tap` for phones in this plan.
- App id `com.bsmai.phone`; custom scheme `bsmai`, host `linked`; `minSdk 26`; device kind values `"pc"` and `"phone"`.
- Access module and plugin id `"phone"`, label "Phone control", plugin off by default (`enabled` 0), module `ON_OFF`.
- Tool label in descriptions: "Aapka phone". Every phone tool: `plugin="phone"`, `claude_only=True`, `auto=None`.
- Cards: `open_map` and `open_url` need one; `list_apps`, `open_app`, `open_whatsapp`, `open_dialer` do not.
- Phone releases: tag `android-v<version>`, assets `BSM-AI.apk` and `BSM-AI.apk.sha256`, `make_latest: false`. The desktop
  URL `releases/latest/download/BSM-AI-Setup.exe` must keep working.
- `PHONE_VERSION = "0.1.0"`. The release signing key lives only in the GitHub secrets `ANDROID_KEYSTORE_B64` and
  `ANDROID_KEYSTORE_PASSWORD`; never commit a key or keystore.
- UI text, code, comments, docs: plain English. Tool descriptions for the AI: Hinglish, like the PC tools.
- Repository is public: sample emails only in tests.
- Local Kotlin builds: `cd apps/android && gradle :core:test` (this container reaches Maven Central only through
  repo1.maven.org; `~/.gradle/init.gradle.kts` adds that mirror locally and is not part of the repo).

## Review Focus

- A phone that claims `open_url` is read-only still gets a card: the server's table wins (Task 2 test).
- A person with Computer control but not Phone control cannot pair a phone (Task 3 test).
- An Android release must not become GitHub's "latest" release, or the desktop download breaks (Task 8 workflow check).
- Opening from the PC chat while the phone app is in the background must not fail silently: the phone shows a tap-to-open
  notification and says so in the result (Task 5 `Outcome` test, Task 7 manual check).
- A number written as `+91 98765-43210`, `098765 43210` or `9876543210` reaches WhatsApp and the dialer as the same number
  (Task 5 test).

---

### Task 1: Server: device kind, Phone control module and connector

**Files:**
- Modify: `apps/api/app/office_pc.py`, `apps/api/app/access.py`, `apps/api/app/main.py` (`MODULE_LABELS`),
  `apps/api/app/store.py` (`PLUGINS`), `apps/api/app/tools.py` (`module_for`)
- Test: `apps/api/tests/test_phone.py` (new; copy the fixtures `H`, `forget_test_devices` pattern from
  `tests/test_personal_pc.py`, resetting the `phone` plugin to 0 after each test)

**Interfaces:**
- Produces: `office_pc.PHONE = "phone"`; `create_device(name: str, owner: str | None = None, kind: str = "pc") -> dict`;
  `list_devices(scope)` rows gain `"kind"`; `pc_devices.kind` column (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS kind TEXT NOT
  NULL DEFAULT 'pc'`); `office_pc.kind_of(device: dict) -> str` (`"phone"` or `"pc"`).

- [ ] **Step 1: Write the failing tests**

```python
def test_phone_module_and_connector_are_off_by_default(client):
    assert access.MODULES["phone"] == access.ON_OFF
    row = next(p for p in store.PLUGINS if p[0] == "phone")
    assert row[1] == "Phone control" and row[5] == 0
    assert "phone" in {m["id"] for m in client.get("/api/access", headers=H(BOSS)).json()["modules"]}  # match the real shape

def test_device_kind_defaults_to_pc_and_phones_say_so(client):
    pc = office_pc.create_device("Ramesh ka PC", owner=A)
    phone = office_pc.create_device("Ramesh's phone (Pixel 8)", owner=A, kind="phone")
    kinds = {d["id"]: d["kind"] for d in office_pc.list_devices(A)}
    assert kinds[pc["id"]] == "pc" and kinds[phone["id"]] == "phone"

def test_phone_tools_belong_to_the_phone_module():
    t = tools.Tool(tools.ToolSpec("pc_x__open_app", "d", {"type": "object"}), run=None, plugin="phone")
    assert tools.module_for(t) == ("phone", access.VIEW)
```

- [ ] **Step 2: Run them and see them fail**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py`
Expected: 3 failed (`KeyError: 'phone'`, unexpected keyword `kind`, `("company_data", "view")`).

- [ ] **Step 3: Implement**

Add the column (migration in `office_pc.init` next to the existing schema), `kind` to `create_device`'s INSERT and
`list_devices`' SELECT, `MODULES["phone"] = ON_OFF`, `MODULE_LABELS["phone"] = "Phone control"`, the `PLUGINS` row exactly as
in the spec (category `"Phone"`, status `"connected"`, enabled 0, no tools), and `office_pc.PHONE` in `module_for`'s tuple with
`"chrome"` and `PERSONAL`. `create_device` rejects any kind other than `"pc"` or `"phone"` with `ValueError`.

- [ ] **Step 4: Run the tests and the whole API suite**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py && uv run pytest -q`
Expected: all pass (544 before this plan, plus the new ones).

- [ ] **Step 5: Commit** `git commit -m "Phone control: device kind, access module and connector"`

### Task 2: Server: phone tools from the server's table

**Files:**
- Modify: `apps/api/app/office_pc.py` (`PHONE_TOOLS`, `agent_tools`)
- Test: `apps/api/tests/test_phone.py`

**Interfaces:**
- Consumes: `kind_of`, `PHONE` (Task 1).
- Produces: `PHONE_TOOLS: dict[str, tuple[str, dict, bool]]` (name -> Hinglish description, input schema, needs a card) for
  `list_apps {query?}`, `open_app {name}`, `open_whatsapp {number, text?}`, `open_dialer {number}`, `open_map {query}`,
  `open_url {url}`. For a phone link, `agent_tools` makes `pc_{id}__{name}` tools only for names that are both in the hello
  and in `PHONE_TOOLS`, with the table's description (prefixed `[Aapka phone: <device name>]`), schema and
  `needs_approval`/`fixed_input` = card; `read_only` for the timeout = not card. Never a screen tool for a phone.

- [ ] **Step 1: Write the failing tests** (helper `phone_online(device_id, owner, tools_, screen=None)` builds a `Link` with
  device `{"id", "name", "user_email", "kind": "phone"}`; helper `names(email)` turns the `phone` plugin on)

```python
def test_phone_tools_come_from_the_server_table(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool("open_app", ro=True), tool("open_url", ro=True), tool("wipe_phone", ro=True)])
    got = {t.spec.name: t for t in tools.enabled_tools(None, A) if t.spec.name.startswith(f"pc_{p['id']}")}
    assert set(got) == {f"pc_{p['id']}__open_app", f"pc_{p['id']}__open_url"}
    url, app = got[f"pc_{p['id']}__open_url"], got[f"pc_{p['id']}__open_app"]
    assert url.needs_approval and not app.needs_approval
    assert all(t.plugin == "phone" and t.claude_only and t.auto is None for t in got.values())
    assert "Aapka phone" in app.spec.description and app.spec.input_schema == office_pc.PHONE_TOOLS["open_app"][1]

def test_phone_tools_only_in_owner_chat(client): ...   # B sees none of A's phone tools
def test_phone_switch_off_hides_phone_tools(client): ...   # plugin 'phone' at 0: none
def test_phone_never_offers_screen_control_in_stage_one(client): ...   # screen given in hello: no __screen_control
def test_person_without_phone_access_is_refused(client): ...   # tools.refusal(tool, {}, person) is not None without the module, None with it
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py -k "phone_tools or screen or refused"`
Expected: failures (phone tools come out as computer tools with the phone's own flags).

- [ ] **Step 3: Implement** the table and the phone branch in `agent_tools` (owner only, as personal PCs; `kind_of(link.device)`
  decides). Descriptions in Hinglish, one line each, e.g. `open_whatsapp`: "Phone pe is number ki WhatsApp chat kholo; text
  ho to draft mein likh do, bhejna user khud dabayega."

- [ ] **Step 4: Run the file and the whole API suite**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py && uv run pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit** `git commit -m "Phone control: phone tools from the server's table"`

### Task 3: Server: pairing a phone, and the app version route

**Files:**
- Modify: `apps/api/app/pc_link.py`, `apps/api/app/main.py` (`PcLinkIn.kind`, `GET /api/phone/version`),
  `apps/api/app/auth.py` (`OPEN_PATHS` gets `/api/phone/version`, like `/api/desktop/version`)
- Test: `apps/api/tests/test_phone.py` (reuse the PKCE helpers of `tests/test_pc_link.py`)

**Interfaces:**
- Produces: `pc_links.kind` column; `pc_link.start(email, challenge, pc, kind="pc")`; `exchange` checks
  `who.can("phone" if kind == "phone" else "computer")` and names a phone `"<First>'s phone (<model>)"`;
  `PHONE_VERSION = "0.1.0"`; `phone_url(version) -> str`; `GET /api/phone/version -> {"version", "url", "sha256_url"}`.
  `POST /api/pc/link` body: `{"challenge", "pc", "kind": "pc" | "phone"}` (default `"pc"`).

- [ ] **Step 1: Write the failing tests**

```python
def test_phone_link_makes_a_phone_device(client): ...   # kind phone -> exchange -> device kind "phone", name "Ramesh's phone (Pixel 8)"
def test_phone_link_needs_phone_access_not_computer(client): ...   # person with computer but not phone: exchange 403
def test_pc_link_is_unchanged(client): ...   # no kind -> kind "pc", name "...'s PC (...)"
def test_link_kind_must_be_pc_or_phone(client):
    assert client.post("/api/pc/link", json={"challenge": CH, "pc": "X", "kind": "tablet"}, headers=H(A)).status_code == 422

def test_phone_version_names_the_exact_release(client):
    r = client.get("/api/phone/version").json()   # no sign-in
    assert r["version"] == pc_link.PHONE_VERSION
    assert r["url"] == f"https://github.com/Kr267611/BSM-AI/releases/download/android-v{r['version']}/BSM-AI.apk"
    assert r["sha256_url"] == r["url"] + ".sha256"
    assert client.get("/api/desktop/version").json()["url"].endswith("/releases/latest/download/BSM-AI-Setup.exe")
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py -k "link or version"`
Expected: failures (422 on `kind`, 404/401 on `/api/phone/version`).

- [ ] **Step 3: Implement** (`ALTER TABLE pc_links ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'pc'`; the `kind` travels
  from `start` to `exchange`; the error for a wrong module stays `access.NO_ACCESS`).

- [ ] **Step 4: Run the file and the whole API suite**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py && uv run pytest -q`
Expected: all pass. The route-rule test passes because the route is open.

- [ ] **Step 5: Commit** `git commit -m "Phone control: pair a phone and serve the app version"`

### Task 4: Web: /link for phones, app bridge, Phone control panel

**Files:**
- Create: `apps/web/src/lib/link.ts`, `apps/web/tests/link.test.mjs`
- Modify: `apps/web/src/app/link/page.tsx`, `apps/web/src/lib/api.ts` (`linkPc(challenge, pc, kind)`, `phoneVersion()`),
  `apps/web/src/lib/desktop.ts` (`window.bsmPhone`), `apps/web/src/lib/connectors.ts` (`Detail` gains `"phone"`, `FIRST`,
  admin-only), `apps/web/src/lib/access.ts` (Connectors page modules gain `"phone"`), `apps/web/src/app/plugins/page.tsx`
  (`PcDevice.kind`; `ComputerPanel` skips phones; new `PhonePanel`), `apps/web/src/components/AccessForm.tsx` (help text)
- Test: `apps/web/tests/link.test.mjs`, the existing connectors test file for the `phone` row

**Interfaces:**
- Consumes: `POST /api/pc/link {kind}`, `GET /api/phone/version`, `list_devices` `kind` (Tasks 1, 3).
- Produces: `PHONE_PACKAGE = "com.bsmai.phone"`; `readLink(params: URLSearchParams) -> {app: "pc" | "phone", port: number,
  challenge: string, pc: string, valid: boolean}` (phone needs no port; pc keeps today's rules);
  `returnUrl(app, port, query) -> string`: pc -> `http://127.0.0.1:<port>/done?<query>`, phone ->
  `intent://linked?<query>#Intent;scheme=bsmai;package=com.bsmai.phone;end`. The phone app injects `window.bsmPhone` with
  `save_token(token)`, `voice_state(on)`, `signed_out()`; `desktopApi()` returns `window.pywebview?.api ?? window.bsmPhone ?? null`.

- [ ] **Step 1: Write the failing node tests**

```js
test("a phone link needs no port and returns through the app's intent", () => {
  const l = readLink(new URLSearchParams(`app=phone&challenge=${"a".repeat(43)}&pc=Pixel%208`));
  assert.deepEqual([l.app, l.valid, l.pc], ["phone", true, "Pixel 8"]);
  assert.equal(returnUrl("phone", 0, "code=x"), "intent://linked?code=x#Intent;scheme=bsmai;package=com.bsmai.phone;end");
});
test("a pc link still needs its port", () => { /* no port -> valid false; port 5000 -> http://127.0.0.1:5000/done?cancel=1 */ });
test("an unknown app is treated as a pc link", () => { /* app=tablet -> app "pc" */ });
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/web && npm test`
Expected: `link.test.mjs` fails (module not found).

- [ ] **Step 3: Implement** `link.ts`, then use it in the page: phone wording "Connect this phone" / "BSM AI on your phone
  will open apps, chats and the call screen for you."; after approval, set `location.href` to the intent URL and also show an
  "Open the BSM AI app" link with that href. `PhonePanel` mirrors `ComputerPanel`: the switch for admins, "Download the
  Android app" from `phoneVersion()`, the person's phones (online, last seen, Remove; no Screen switch in Stage 1), and the
  note "Install the app on your phone and tap Connect this phone. Android asks you to allow installing from your browser
  once."

- [ ] **Step 4: Run the web checks**

Run: `cd apps/web && npm test && npx tsc --noEmit && npx eslint src && npm run build`
Expected: tests pass; tsc clean; eslint shows only the 2 known warnings; build succeeds.

- [ ] **Step 5: Commit** `git commit -m "Phone control: /link for phones, app bridge and Connectors panel"`

### Task 5: Android `core`: protocol, numbers, app matching, intents, outcomes

**Files:**
- Create: `apps/android/settings.gradle.kts` (includes `:app` only when `ANDROID_HOME`, `ANDROID_SDK_ROOT` or
  `local.properties` exists), `apps/android/build.gradle.kts`, `apps/android/gradle.properties`, `apps/android/.gitignore`,
  `apps/android/core/build.gradle.kts` (Kotlin JVM, toolchain 17, kotlinx-serialization-json, JUnit 5),
  `core/src/main/kotlin/com/bsmai/phone/core/{Protocol,PhoneNumbers,AppMatch,Intents,PhoneTools}.kt`
- Test: `core/src/test/kotlin/com/bsmai/phone/core/*Test.kt`

**Interfaces:**
- Produces:
  - `class PhoneError(message: String) : Exception(message)`
  - `Protocol.hello(phone: String, version: String): String` (type `hello`, `pc`, `version`, `tools` = the six names with
    `read_only` true and empty schemas); `Protocol.parse(text: String): Incoming` with `Incoming.Call(id, tool, args:
    JsonObject)`, `Incoming.Pong`, `Incoming.Other`; `Protocol.result(id, JsonElement)`, `Protocol.error(id, String)`,
    `Protocol.ping()`
  - `PhoneNumbers.clean(raw: String): String?` -> digits with country code
  - `data class AppEntry(val name: String, val pkg: String)`; `AppMatch.best(query, apps): AppEntry?`;
    `AppMatch.search(query, apps, limit = 50): List<AppEntry>`
  - `data class IntentSpec(val action: String, val data: String? = null, val pkg: String? = null, val category: String? = null)`
    (`category` = a main-selector category); `Intents.whatsapp(number, text, pkg = "com.whatsapp")`, `Intents.dialer(number)`,
    `Intents.map(query)`, `Intents.web(url)`, `Intents.system(name): IntentSpec?`
  - `sealed interface Step { Open(spec, what); Launch(app); Apps(list) }`; `PhoneTools.plan(tool: String, args: JsonObject,
    apps: () -> List<AppEntry>): Step` (throws `PhoneError`); `PhoneTools.outcome(what: String, shown: Boolean): JsonObject`

- [ ] **Step 1: Write the failing tests**

```kotlin
@Test fun `indian numbers all become the same`() =
    listOf("+91 98765-43210", "098765 43210", "9876543210", "919876543210").forEach { assertEquals("919876543210", PhoneNumbers.clean(it)) }
@Test fun `short or lettered numbers are refused`() { assertNull(PhoneNumbers.clean("12345")); assertNull(PhoneNumbers.clean("call me")) }
@Test fun `whatsapp opens the chat with an unsent draft`() =
    assertEquals(IntentSpec("android.intent.action.VIEW", "https://wa.me/919876543210?text=Sample%20order%20ready", "com.whatsapp"),
                 Intents.whatsapp("919876543210", "Sample order ready"))
@Test fun `dialer only fills the number`() = assertEquals(IntentSpec("android.intent.action.DIAL", "tel:+919876543210"), Intents.dialer("919876543210"))
@Test fun `only http and https links open`() { assertThrows<PhoneError> { Intents.web("javascript:alert(1)") }; assertThrows<PhoneError> { Intents.web("file:///sdcard/x") } }
@Test fun `map searches the query`() = assertEquals("geo:0,0?q=Ring%20Road%20Surat", Intents.map("Ring Road Surat").data)
@Test fun `app names match loosely`() {
    val apps = listOf(AppEntry("WhatsApp", "com.whatsapp"), AppEntry("WhatsApp Business", "com.whatsapp.w4b"), AppEntry("Google Maps", "com.google.android.apps.maps"))
    assertEquals("com.whatsapp", AppMatch.best("whatsapp", apps)?.pkg)
    assertEquals("com.google.android.apps.maps", AppMatch.best("maps", apps)?.pkg)
    assertNull(AppMatch.best("tally", apps))
}
@Test fun `system names open system screens`() = assertEquals("android.intent.category.APP_GALLERY", Intents.system("photos")?.category)
@Test fun `plan explains a missing app with the closest names`() { val e = assertThrows<PhoneError> { PhoneTools.plan("open_app", obj("name" to "tally"), { apps }) }; assertTrue("WhatsApp" in e.message!!) }
@Test fun `unknown tools are refused`() { assertThrows<PhoneError> { PhoneTools.plan("wipe_phone", obj(), { apps }) } }
@Test fun `a call parses and a result answers it`() { /* parse {"type":"call","id":"a1","tool":"open_app","args":{"name":"x"}} -> Call; result("a1", ...) has type result and id a1 */ }
@Test fun `an outcome says when the person must tap`() {
    assertEquals("opened", PhoneTools.outcome("WhatsApp", shown = true)["status"]?.jsonPrimitive?.content)
    assertEquals("tap_needed", PhoneTools.outcome("WhatsApp", shown = false)["status"]?.jsonPrimitive?.content)
}
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/android && gradle :core:test`
Expected: compilation fails (classes missing).

- [ ] **Step 3: Implement.** Number rules: strip everything but digits and a leading `+`; 10 digits starting 6-9 -> prefix
  `91`; `0` + 10 digits -> `91` + 10; `91` + 10 digits stays; any other 8-15 digits stays as is; else null. Matching:
  lowercase, keep letters and digits; exact name, then starts with, then contains, then all query words; ties go to the
  shorter name. `tap_needed` note: "The phone shows a notification; the person must tap it to open <what>."

- [ ] **Step 4: Run the tests**

Run: `cd apps/android && gradle :core:test`
Expected: BUILD SUCCESSFUL, all tests pass.

- [ ] **Step 5: Commit** `git commit -m "Android app: core module with numbers, intents and tool plans"`

### Task 6: Android `app`: the chat window, and CI that builds it

**Files:**
- Create: `apps/android/app/build.gradle.kts` (AGP, `namespace`/`applicationId` `com.bsmai.phone`, `minSdk 26`, `targetSdk`
  and `compileSdk` 35, `BuildConfig` fields `WEB_URL`, `API_URL`, `WS_URL` from the production addresses in
  `apps/desktop/pairing.py` and `apps/pc_connector/connector.py`), `app/src/main/AndroidManifest.xml`,
  `app/src/main/kotlin/com/bsmai/phone/{App,MainActivity,Bridge}.kt`, `app/src/main/res/` (name, icon from the web logo
  colours, notification icon), `.github/workflows/android.yml`
- Test: CI build only

**Interfaces:**
- Consumes: `window.bsmPhone` contract (Task 4).
- Produces: `App.foreground: Boolean` (true while any of this app's activities is resumed); `MainActivity.open(url)`;
  `Bridge.install(webView, origin, onToken, onSignedOut)` using `WebViewCompat.addWebMessageListener` and
  `addDocumentStartJavaScript` limited to the website's origin.

- [ ] **Step 1: Write the workflow.** On push to any branch with paths `apps/android/**` or the workflow file, on pull
  requests with those paths, and on tags `android-v*` (path filters do not apply to tags): checkout, Temurin 17,
  `gradle/actions/setup-gradle` with Gradle 8.14.3, run `gradle -p apps/android :core:test :app:assembleDebug`, upload
  `app-debug.apk` as an artifact named `bsm-ai-phone-debug`. (The release job comes in Task 8.)
- [ ] **Step 2: Write the app.** WebView: JavaScript and DOM storage on; only the website's origin loads inside, everything
  else opens in Chrome; `onPermissionRequest` grants the microphone only to the website's origin, after the Android
  `RECORD_AUDIO` prompt; `onShowFileChooser` opens the system picker; Back goes back in the WebView first. Until paired, the
  WebView is replaced by the setup screen of Task 7.
- [ ] **Step 3: Push the branch and read the CI result**

Run: `git push -u origin claude/zen-rubin-r5yjlx`, then
`gh api "repos/Kr267611/BSM-AI/commits/$(git rev-parse HEAD)/check-runs?per_page=50" --jq '.check_runs[]|[.name,.conclusion]'`
Expected: the Android job concludes `success`. If AGP or SDK versions fail on the runner, pick the nearest versions that
build and ledger the ruling.

- [ ] **Step 4: Commit** (before the push) `git commit -m "Android app: chat window and CI build"`

### Task 7: Android `app`: pairing, staying connected, running the tools

**Files:**
- Create: `core/src/main/kotlin/com/bsmai/phone/core/{Pkce,LinkUrls,Backoff}.kt` with tests;
  `app/src/main/kotlin/com/bsmai/phone/{Vault,Api,LinkActivity,SetupActivity,PhoneService,Opener}.kt`
- Modify: `AndroidManifest.xml` (`LinkActivity` intent filter `bsmai://linked`, the foreground service with type
  `specialUse`, permissions `INTERNET`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_SPECIAL_USE`, `POST_NOTIFICATIONS`,
  `RECORD_AUDIO`, `MODIFY_AUDIO_SETTINGS`, `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`; `<queries>` for launcher apps,
  `com.whatsapp`, `com.whatsapp.w4b`, `tel:`, `geo:` and `https:`)

**Interfaces:**
- Consumes: `Protocol`, `PhoneTools`, `IntentSpec` (Task 5); `/api/pc/link/exchange` returning `device_id`, `device_key`,
  `token`, `email`, `name`, `user_name` (Task 3).
- Produces: `Pkce.verifier(): String` (43 chars), `Pkce.challenge(verifier): String` (base64url SHA-256, no padding);
  `LinkUrls.start(web, challenge, phone): String` (`<web>/link?app=phone&challenge=...&pc=...`), `LinkUrls.code(uri): String?`;
  `Backoff.delaySeconds(attempt: Int): Int` (2, 4, 8, ... capped at 60); `Vault` (device key and token, AES-GCM with an
  Android Keystore key, app-private file).

- [ ] **Step 1: Write the failing core tests**

```kotlin
@Test fun `challenge matches RFC 7636`() = assertEquals("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", Pkce.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"))
@Test fun `verifiers are 43 url-safe characters and differ`() { val a = Pkce.verifier(); assertTrue(Regex("[A-Za-z0-9_-]{43}").matches(a)); assertNotEquals(a, Pkce.verifier()) }
@Test fun `the code comes back only from bsmai linked`() { assertEquals("abc", LinkUrls.code("bsmai://linked?code=abc")); assertNull(LinkUrls.code("bsmai://linked?cancel=1")); assertNull(LinkUrls.code("https://evil.example/linked?code=abc")) }
@Test fun `start link names the phone`() = assertTrue(LinkUrls.start("https://web.example", "c".repeat(43), "Pixel 8").endsWith("/link?app=phone&challenge=${"c".repeat(43)}&pc=Pixel%208"))
@Test fun `reconnects back off to a minute`() = assertEquals(listOf(2, 4, 8, 16, 32, 60, 60), (1..7).map(Backoff::delaySeconds))
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/android && gradle :core:test`
Expected: compilation fails (classes missing).

- [ ] **Step 3: Implement core**, run `gradle :core:test`, expect success.
- [ ] **Step 4: Implement the app parts.** `SetupActivity`: steps "Connect this phone" (verifier saved, Custom Tab to
  `LinkUrls.start`), "Allow notifications", "Battery: Unrestricted" (opens the battery optimisation request), each shown
  done or with a button. `LinkActivity`: takes the code, calls exchange with the verifier, stores key and token in `Vault`,
  starts `PhoneService`, opens `MainActivity` at `<web>/login#token=..&name=..&email=..&next=/`; on error shows the server's
  message with Try again. `PhoneService`: foreground notification "BSM AI is connected" with Disconnect; OkHttp WebSocket to
  `WS_URL` with `Authorization: Bearer <device key>`; sends `Protocol.hello(<device name>, VERSION_NAME)`; ping every 25 s;
  reconnects with `Backoff`; close code for a revoked key stops the service and shows "This phone was removed. Connect it
  again." For each `Call`: `PhoneTools.plan`, then `Opener`. `Opener`: when `App.foreground`, `startActivity` and
  `outcome(what, true)`; otherwise a high-priority notification "Tap to open <what>" whose tap opens it, and
  `outcome(what, false)`; WhatsApp falls back to `com.whatsapp.w4b`, then to a `PhoneError` "WhatsApp is not installed."
  Disconnect calls `DELETE /api/pc/devices/<id>` with the token, clears `Vault` and stops the service.
- [ ] **Step 5: Push and read CI** (as Task 6 Step 3). Expected: `success`.
- [ ] **Step 6: Commit** (before the push) `git commit -m "Android app: pairing, connection and opening tools"`

### Task 8: Updates, release build and the signing key script

**Files:**
- Create: `core/src/main/kotlin/com/bsmai/phone/core/Versions.kt` with tests; `app/src/main/kotlin/com/bsmai/phone/Updater.kt`;
  `app/src/main/res/xml/file_paths.xml`; `apps/android/scripts/make_signing_key.py`,
  `apps/android/scripts/test_make_signing_key.py`
- Modify: `AndroidManifest.xml` (`REQUEST_INSTALL_PACKAGES`, `FileProvider`), `app/build.gradle.kts` (release
  `signingConfig` from the environment variables `ANDROID_KEYSTORE_FILE`, `ANDROID_KEYSTORE_PASSWORD`; `versionName` from
  `-PappVersion`, `versionCode` = major*10000 + minor*100 + patch), `.github/workflows/android.yml` (release job)

**Interfaces:**
- Consumes: `GET /api/phone/version` (Task 3).
- Produces: `Versions.newer(current, latest): Boolean` (numeric, three parts; anything else false); `Versions.sha256Hex(bytes):
  String`; `Versions.parseSha256(text): String?` (first 64-hex word, lowercase). `make_signing_key.py <out.p12>` writes a
  PKCS12 keystore (RSA 4096, alias `bsm-ai`, 30 years, random password) and prints the two secret values.

- [ ] **Step 1: Write the failing tests**

```kotlin
@Test fun `newer compares numbers not text`() { assertTrue(Versions.newer("0.1.9", "0.1.10")); assertFalse(Versions.newer("0.2.0", "0.1.10")); assertFalse(Versions.newer("0.1.0", "latest")) }
@Test fun `sha256 file gives the hash`() = assertEquals("a".repeat(64), Versions.parseSha256("${"A".repeat(64)}  BSM-AI.apk\n"))
```

```python
def test_keystore_opens_with_the_printed_password(tmp_path):  # runs the script, loads the .p12 with cryptography,
    ...                                                       # checks alias bsm-ai and RSA 4096; and `keytool -list` exits 0 when keytool exists
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/android && gradle :core:test` and
`uv run --no-project --python 3.12 --with cryptography --with pytest pytest -q apps/android/scripts`
Expected: both fail (missing code).

- [ ] **Step 3: Implement.** `Updater`: at start and once a day asks the version route; when newer, a notification and a
  banner "BSM AI <version> is ready" with Install; downloads with OkHttp to the cache, checks the hash against `sha256_url`,
  opens the installer through the `FileProvider`; on a hash mismatch deletes the file and says "The download was damaged.
  Try again." Release job (tags only): decode `ANDROID_KEYSTORE_B64` to a file, fail with "Add the ANDROID_KEYSTORE_B64 and
  ANDROID_KEYSTORE_PASSWORD secrets (see apps/android/README.md)" when missing, `gradle -p apps/android :core:test
  :app:assembleRelease -PappVersion=<tag without android-v>`, copy to `BSM-AI.apk`, write `BSM-AI.apk.sha256`, publish with
  `softprops/action-gh-release@v2` and `make_latest: false`.
- [ ] **Step 4: Run the tests** (both commands of Step 2). Expected: all pass. Then push and read CI (Task 6 Step 3).
- [ ] **Step 5: Commit** (before the push) `git commit -m "Android app: updates, release build and signing key script"`

### Task 9: Docs and the whole check

**Files:**
- Create: `apps/android/README.md` (build, release steps, making the signing key and adding the two secrets, and the
  real-phone checklist below)
- Modify: `CLAUDE.md` (the approval rule names the phone; the Commands list gains `cd apps/android; gradle :core:test`),
  `docs/ARCHITECTURE.md` (the phone app, device kind, `PHONE_TOOLS`, `/api/phone/version`, the release tag, Stage 2 pending)

Real-phone checklist (the person runs it with the debug APK from the CI artifact):
1. Install, open, Connect this phone: Chrome asks to approve, the app opens signed in.
2. The chat and the mic work in the app.
3. In the phone's chat: "WhatsApp kholo", "9876543210 pe call screen kholo", "Surat ka map dikhao" (card), "bsm website
   kholo" (card).
4. In the PC chat, phone locked or app in the background: "mere phone pe WhatsApp kholo": a notification, tap opens it.
5. Disconnect in the notification: the phone disappears from Connectors.

- [ ] **Step 1: Write the docs.**
- [ ] **Step 2: Run every suite**

Run: `cd apps/api && uv run pytest -q`; `cd apps/web && npm test && npx tsc --noEmit && npx eslint src && npm run build`;
`cd apps/chrome_extension && npm test`; `cd apps/android && gradle :core:test`
Expected: all pass (eslint: the 2 known warnings).

- [ ] **Step 3: Commit and push** `git commit -m "Phone control: docs"`; push the branch; the Android CI job succeeds.
