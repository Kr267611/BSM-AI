# Phone Screen Control (Stage 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** BSM AI reads and uses the person's own Android phone screen (any app but blocked ones) after a plan card, with a
Stop bar, cards for every Send/Pay-type tap, and a one-card `send_whatsapp`.

**Architecture:** The Chrome extension's pattern on the phone: an Accessibility service turns the screen into a short
element list with refs; the AI taps and types by ref; screenshots only as a fallback. The server owns the tool table,
the per-question phone session, card lines, `screen_ask`/`screen_end`. Decisions that need no phone live in the
Android `core` module (JUnit); the Android `app` module is thin and builds in CI.

**Tech Stack:** FastAPI + pytest (`apps/api`), Kotlin `core` (JUnit 5, kotlinx-serialization), Kotlin Android `app`
(AGP 8.10.1, compileSdk 35, minSdk 26, OkHttp), Next.js 16 (`apps/web`).

**Spec:** `docs/superpowers/specs/2026-12-20-phone-screen-control-design.md`

## Global Constraints

- Every phone tool: owner-only, `plugin="phone"`, `claude_only=True`, `auto=None`; card tools have `fixed_input=True`.
- Card tools: `send_whatsapp`, `screen_start`, `screen_final_tap`. No card: `screen_read`, `screen_tap`, `screen_type`,
  `screen_swipe`, `screen_key`, `screen_shot`.
- `screen_` tools need the phone's hello to list them, `link.screen`, and `screen_switch(device_id)`; `send_whatsapp`
  needs only the hello to list it (the phone lists the new tools only while Accessibility is on).
- Element list: at most 150 elements, about 6,000 characters on the phone; the server caps it at 8,000 characters.
- Screenshot long side at most 1280 px; screenshots only on Android 11+ (API 30); element control from Android 8.
- Settle after an action: no change for 300 ms, at most 2 s. Bar idle timeout: 2 minutes. `send_whatsapp` waits up to
  8 s for the chat.
- `PHONE_VERSION = "0.2.0"`; the Gradle default `appVersion` becomes `0.2.0`; the person pushes `android-v0.2.0`.
- UI text, code, comments, docs: plain English. Text for the AI (descriptions, rules) in Hinglish like the existing tables.
- The repository is public: tests use sample names and numbers only (Ramesh, 98765 43210).
- Never push to `main` without the person's go-ahead; work on `claude/zen-rubin-r5yjlx`.

## Review Focus

1. A chat-list row or message containing "send"/"pay" words (e.g. "Ramesh: please send the sample tomorrow") must stay
   tappable; only short button labels are final. Test in Task 4 (`long text with a final word is not final`).
2. The person chats from the phone itself and a `screen_final_tap` card appears while WhatsApp is in front: the bar must
   say a card is waiting and offer Open. Server test in Task 2 (`screen_ask_while_a_card_waits`).
3. A ref from an older list after the screen changed must be refused, not tap something else. Test in Task 5
   (`refs from an older list are refused`).
4. A staff member with only Phone control access (no Computer, no Connectors) must be able to pair, list, switch and
   remove their own phone. Test in Task 3.
5. A question that errors or is cancelled mid-session must still end the phone's bar. Test in Task 2
   (`screen_end_is_sent_even_when_the_run_fails`).

---

### Task 1: Server tool table and gating

**Files:**
- Modify: `apps/api/app/office_pc.py` (`PHONE_TOOLS`, `_phone_tools`)
- Test: `apps/api/tests/test_phone.py`

**Interfaces:**
- Produces: `office_pc.PHONE_TOOLS` entries `send_whatsapp`, `screen_start`, `screen_read`, `screen_tap`, `screen_type`,
  `screen_swipe`, `screen_key`, `screen_shot`, `screen_final_tap` (description, schema, card);
  `office_pc.PHONE_SCREEN_TOOLS: frozenset[str]` = the eight `screen_` names. Tool run functions for `screen_*` and
  `send_whatsapp` are routed to `phone_screen.run(device_id, name, args)` (Task 2); until Task 2 lands, Task 1 keeps the
  plain `current.call(...)` wrapper.

- [ ] **Step 1: Write the failing tests**

```python
SCREEN = {"width": 576, "height": 1280, "off": []}
NEW = ["send_whatsapp", "screen_start", "screen_read", "screen_tap", "screen_type", "screen_swipe", "screen_key",
       "screen_shot", "screen_final_tap"]

def test_every_phone_tool_has_the_cards_the_design_names():
    cards = {name: card for name, (_, _, card) in office_pc.PHONE_TOOLS.items()}
    assert cards == {"list_apps": False, "find_contact": False, "open_app": False, "open_whatsapp": False,
                     "open_dialer": False, "open_map": True, "open_url": True, "send_whatsapp": True,
                     "screen_start": True, "screen_read": False, "screen_tap": False, "screen_type": False,
                     "screen_swipe": False, "screen_key": False, "screen_shot": False, "screen_final_tap": True}

def test_screen_tools_need_the_screen_switch(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool(n) for n in NEW], screen=dict(SCREEN))
    got = phone_tools(A, p["id"])
    assert set(got) == {f"pc_{p['id']}__send_whatsapp"}          # switch off: only the WhatsApp shortcut
    office_pc.set_screen(p["id"], True)
    got = phone_tools(A, p["id"])
    assert set(got) == {f"pc_{p['id']}__{n}" for n in NEW}
    assert all(t.auto is None and t.claude_only and t.plugin == "phone" for t in got.values())
    assert f"pc_{p['id']}__screen_control" not in got            # the PC computer toolset never reaches a phone

def test_screen_tools_need_accessibility_on_the_phone(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    office_pc.set_screen(p["id"], True)
    phone_online(p["id"], A, [tool(n) for n in NEW], screen=None)  # no screen in the hello: Accessibility is off
    assert set(phone_tools(A, p["id"])) == {f"pc_{p['id']}__send_whatsapp"}

def test_send_whatsapp_is_the_way_to_send_a_message():
    words, schema, card = office_pc.PHONE_TOOLS["send_whatsapp"]
    assert card and schema["required"] == ["number", "text"] and set(schema["properties"]) == {"number", "text", "name"}
    assert "find_contact" in words
    assert "send_whatsapp" in office_pc.PHONE_TOOLS["open_whatsapp"][0]   # open_whatsapp says when to use the other

def test_screen_tool_schemas():
    t = office_pc.PHONE_TOOLS
    assert t["screen_start"][1]["required"] == ["plan"]
    assert t["screen_final_tap"][1]["required"] == ["ref", "button_text", "what"]
    assert t["screen_swipe"][1]["properties"]["direction"]["enum"] == ["up", "down", "left", "right"]
    assert t["screen_key"][1]["properties"]["key"]["enum"] == ["Back", "Home", "Recents", "Enter"]
    assert set(t["screen_tap"][1]["properties"]) == {"ref", "x", "y"}
    assert t["screen_type"][1]["required"] == ["text"]
```

Delete `test_phone_never_offers_screen_control_in_stage_one` (its last assert moves into the test above).

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py`
Expected: FAIL (KeyError `send_whatsapp`, missing tools).

- [ ] **Step 3: Add the table entries and the gating**

Descriptions in Hinglish, steering as the spec says: `send_whatsapp` ("WhatsApp message bhejna ho to ye (card lagta
hai); naam diya ho to number pehle find_contact se; name sirf card pe dikhane ke liye"), `open_whatsapp` gains "Bhejna
ho to send_whatsapp", `screen_start` ("phone ki screen padhna aur chalana shuru karo, approval card; plan 1-3 line user
ki bhasha mein; WhatsApp message ke liye send_whatsapp behtar"), `screen_read` (refs `e7`, `query` filters),
`screen_tap` (`ref`, or `x`/`y` from the last screen_shot; Send/Pay/Delete/Call jaise button ke liye screen_final_tap),
`screen_type` (field ka poora text set karta hai; `ref` na ho to focused field; password/OTP/PIN mana),
`screen_swipe` (`direction` enum up/down/left/right, optional `ref`), `screen_key` (`key` enum Back/Home/Recents/Enter,
Enter sirf search box mein), `screen_shot` (mehenga: sirf jab list se samajh na aaye), `screen_final_tap` (`ref`,
`button_text`, `what`; har baar card). `x`/`y` are `{"type": "integer"}`. In `_phone_tools`, skip a `screen_*` name
unless `link.screen and screen_switch(device_id)`.

- [ ] **Step 4: Run the phone tests**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/office_pc.py apps/api/tests/test_phone.py
git commit -m "Phone screen tools in the server's table, behind Accessibility and the Screen switch"
```

---

### Task 2: Phone screen session on the server

**Files:**
- Create: `apps/api/app/phone_screen.py`
- Modify: `apps/api/app/office_pc.py` (route `screen_*`/`send_whatsapp` runs here), `apps/api/app/orchestrator.py`
- Test: `apps/api/tests/test_phone_screen.py` (new; harness copied from `tests/test_chrome_link.py`: `reply`, `Fake`,
  `agent` fixture with `tools.enabled_tools` patched to `office_pc.agent_tools(email)`, `run`, `answer`)

**Interfaces:**
- Consumes: Task 1's table and `office_pc.LINKS`, `office_pc.PHONE_OFFLINE`, `office_pc.screen_switch`,
  `office_pc.device_name`.
- Produces:
  - `phone_screen.SESSION: ContextVar[dict | None]`; `new_session() -> {"id": str(12 hex), "device": None, "app": ""}`
  - `async def run(device_id: str, name: str, args: dict) -> dict` (name without the `pc_<id>__` prefix)
  - `summary(tool_name: str, args: dict) -> str | None` (full `pc_<id>__...` name)
  - `ask(state: dict, text: str) -> None` and `end(state: dict) -> None`: fire-and-forget `screen_ask` / `screen_end`
    calls (`asyncio.create_task`, errors swallowed, no-op when `state["device"]` is empty or no loop)
  - `refusal(device_id: str, name: str, args: dict) -> str | None`: the `precheck` of `screen_start` and
    `screen_final_tap`, so a card that cannot work is never shown (outside a question, offline, no
    Accessibility, switch off, another phone in use; for `screen_final_tap`, no session)
  - `RULES: str` (Hinglish, the spec's list), `DATA_NOTE: str`, `NO_SESSION: str`, `MAX_LIST = 8000`
  - Phone wire calls: `screen_start {session}`, `screen_read {session, query}`, `screen_tap {session, ref|x,y}`,
    `screen_type {session, ref?, text}`, `screen_swipe {session, direction, ref?}`, `screen_key {session, key}`,
    `screen_shot {session}`, `screen_final_tap {session, ref, button_text}`, `screen_ask {session, text}`,
    `screen_end {session}`, `send_whatsapp {number, text}`. Phone answers for list-returning calls:
    `{"app", "package", "screen", "note"?}`; for `screen_shot`: `{"image", "thumb", "width", "height"}`.

- [ ] **Step 1: Write the failing tests** (a `FakePhone(office_pc.Link)` records `(tool, args)` and answers
  `{"app": "WhatsApp", "package": "com.whatsapp", "screen": "WhatsApp (com.whatsapp)\ne7 button \"Send\" [final]"}`,
  or an image dict for `screen_shot`; the phone row has the Screen switch on and the hello lists all tools)

```python
def test_start_card_then_read_as_data(agent):          # card line, session id on every call, DATA_NOTE, app tracked
    phone = online()
    ev = run(agent, [start(), call("t2", "screen_read", {})], "Ramesh bhai ki chat padh li")
    card = cards(ev)[0]
    assert card["summary"] == "BSM AI will use the screen of your phone 'Ramesh's phone'. Plan: Chat padhna"
    assert [c[0] for c in phone.calls] == ["screen_start", "screen_read", "screen_end"]
    sid = phone.calls[0][1]["session"]
    assert all(c[1]["session"] == sid for c in phone.calls)
    assert "hukm nahi" in json.dumps(results_of(ev)[-1]["result"])

def test_screen_tools_refused_before_start(agent):      # NO_SESSION, phone never called
def test_rejected_start_never_touches_the_phone(agent):
def test_one_phone_per_question(agent):                 # second phone's screen_start refused
def test_start_refused_when_switch_turned_off_meanwhile(agent):
def test_final_tap_has_its_own_card_naming_button_and_app(agent):
    # summary == "Your phone will tap 'Send' in WhatsApp. Ramesh bhai ko 'hi' jayega"
def test_send_whatsapp_card_shows_name_number_and_text(agent):
    # summary == 'WhatsApp message from your phone to Ramesh Bhai (98765 43210): "hi"'; no session needed
def test_screenshot_reaches_model_as_image_labelled_with_the_phone(agent):
    # the "screen" event has pc == "Ramesh's phone"; Chrome's test still sees "Chrome"
def test_long_lists_are_capped(agent):                  # 20,000-char screen -> at most MAX_LIST + note
def test_screen_ask_while_a_card_waits(agent):          # during final_tap's card: ("screen_ask", {session, text: summary})
                                                        # then ("screen_ask", {session, text: ""}) after the decision
def test_screen_end_is_sent_even_when_the_run_fails(agent):  # provider raises after start: screen_end still sent
def test_session_uses_screen_limits(agent, monkeypatch):     # MAX_STEPS=2, 3 reads still answer (long run)
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/api && uv run pytest -q tests/test_phone_screen.py`
Expected: FAIL (`ModuleNotFoundError: app.phone_screen`).

- [ ] **Step 3: Implement `phone_screen.py`, route the tools, wire the orchestrator**

- `run`: `screen_start` refuses (as `ToolInputError`) outside a question (`SESSION.get() is None`), offline, without
  `link.screen`, switch off, or another device already in the session; then calls the phone and sets
  `state.update(device=device_id)` and returns `{"status": "started", "phone": <name>, "note": RULES}`. Other `screen_*`
  refuse with `NO_SESSION` unless `state["device"] == device_id`; they send `session`, clip `screen` to `MAX_LIST`, set
  `state["app"]`, add `"note": DATA_NOTE`, and for a screenshot add `"label": <phone name>`. `send_whatsapp` needs no
  session. Timeouts: `office_pc.CALL_TIMEOUT` for no-card tools, `office_pc.TASK_TIMEOUT` for card tools.
- `office_pc._phone_tools`: `screen_*` and `send_whatsapp` call `phone_screen.run(device_id, name, args)`, and the two card tools above get `precheck=lambda a: phone_screen.refusal(device_id, name, a)`.
- `orchestrator`: wrap the existing generator as `_run` inside a new `run` with the same signature that creates
  `phone = phone_screen.new_session()`, sets `phone_screen.SESSION`, iterates `_run`, and calls `phone_screen.end(phone)`
  in `finally`. `long_run` also when `phone_screen.SESSION.get()["device"]`. `_approval_summary` asks
  `phone_screen.summary` first. Around the approval wait: `phone_screen.ask(phone, summary)` before, `ask(phone, "")`
  after. Image results: the `screen` event's `pc` is `out.get("label") or "Chrome"`.

- [ ] **Step 4: Run the new and neighbouring suites**

Run: `cd apps/api && uv run pytest -q tests/test_phone_screen.py tests/test_phone.py tests/test_chrome_link.py tests/test_pc_screen.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/phone_screen.py apps/api/app/office_pc.py apps/api/app/orchestrator.py apps/api/tests/test_phone_screen.py
git commit -m "Phone screen session: one plan card per question, final-tap card, Stop bar messages"
```

---

### Task 3: Phone-only staff reach their own phone; version 0.2.0

**Files:**
- Modify: `apps/api/app/access_rules.py`, `apps/api/app/pc_link.py` (`PHONE_VERSION = "0.2.0"`),
  `apps/android/app/build.gradle.kts` (default `appVersion` `"0.2.0"`)
- Test: `apps/api/tests/test_phone.py`

**Interfaces:**
- Produces: rules `(WRITE, "/api/pc/link", "computer:view|phone:view")`,
  `(READ, "/api/pc/devices", "connectors:view|computer:view|phone:view")`,
  `(WRITE, "/api/pc/devices*", "connectors:edit|computer:view|phone:view")`,
  `(READ, "/api/plugins", "connectors:view|chrome:view|computer:view|phone:view|bots:view")`. The handlers already limit a
  non-admin to their own devices (`_pc_scope`) and check the kind's module when pairing.

- [ ] **Step 1: Write the failing test**

```python
@pytest.fixture
def staff_with_phone_only(client, monkeypatch):  # like staff_with_computer_only, with {"chat": "view", "phone": "view"}

def test_phone_only_staff_pair_list_switch_and_remove_their_phone(client, staff_with_phone_only):
    who = staff_with_phone_only
    r = link(client, who, kind="phone")
    assert r.status_code == 200
    pid = r.json()["device_id"]
    assert [d["id"] for d in client.get("/api/pc/devices", headers=H(who)).json()] == [pid]
    assert client.put(f"/api/pc/devices/{pid}/screen", json={"enabled": True}, headers=H(who)).status_code == 200
    assert office_pc.screen_switch(pid)
    assert client.delete(f"/api/pc/devices/{pid}", headers=H(who)).status_code == 200

def test_phone_version_is_0_2_0(client):
    assert client.get("/api/phone/version").json()["version"] == "0.2.0"
```

- [ ] **Step 2: Run and see it fail**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py -k "phone_only or 0_2_0"`
Expected: FAIL with 403 on `/api/pc/link`, and version `0.1.0`.

- [ ] **Step 3: Change the four rules, the version and the Gradle default**

- [ ] **Step 4: Run the access and phone suites**

Run: `cd apps/api && uv run pytest -q tests/test_phone.py tests/test_access_rules.py tests/test_personal_pc.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/access_rules.py apps/api/app/pc_link.py apps/android/app/build.gradle.kts apps/api/tests/test_phone.py
git commit -m "Phone-only staff can pair and manage their own phone; phone app 0.2.0"
```

---

### Task 4: Android core: reading the screen and the safety checks

**Files:**
- Create: `apps/android/core/src/main/kotlin/com/bsmai/phone/core/Screen.kt` (`Bounds`, `ScreenNode`, `Element`,
  `ScreenList`, `ScreenReader`), `.../core/Safety.kt`
- Test: `apps/android/core/src/test/kotlin/com/bsmai/phone/core/ScreenTest.kt`

**Interfaces:**
- Produces:
  - `data class Bounds(val left: Int, val top: Int, val right: Int, val bottom: Int)` with `centerX`, `centerY`,
    `contains(x: Int, y: Int)`, `isEmpty`
  - `data class ScreenNode(val key: Int = -1, val cls: String = "", val text: String = "", val desc: String = "",
    val hint: String = "", val viewId: String = "", val bounds: Bounds, val clickable: Boolean = false,
    val editable: Boolean = false, val scrollable: Boolean = false, val checkable: Boolean = false,
    val checked: Boolean = false, val enabled: Boolean = true, val password: Boolean = false,
    val focused: Boolean = false, val children: List<ScreenNode> = emptyList())` (`key` = the app's index of the real node)
  - `data class Element(val ref: String, val role: String, val name: String, val value: String?, val flags: List<String>, val node: ScreenNode)`
  - `data class ScreenList(val app: String, val pkg: String, val elements: List<Element>, val truncated: Boolean)` with
    `fun text(): String` and `fun find(ref: String): Element?`
  - `object ScreenReader { fun build(app: String, pkg: String, root: ScreenNode, query: String = ""): ScreenList }`
  - `object Safety { fun isFinal(node: ScreenNode): Boolean; fun isFinalName(name: String, viewId: String = ""): Boolean;
    fun isSecret(node: ScreenNode): Boolean; fun isBlocked(pkg: String, appName: String, ownPkg: String): Boolean;
    fun isSearchField(node: ScreenNode): Boolean }`

Rules the tests pin:
- Elements are clickable, editable, scrollable or checkable nodes, plus text nodes with text not inside an element
  already listed; a clickable node with no own name takes its descendants' texts (joined with " · ", 80 chars).
- Role from class: `Button`/`ImageButton` button, `EditText` textbox, `CheckBox` checkbox, `Switch`/`ToggleButton`
  switch, `RadioButton` radio, scrollable list/RecyclerView/ScrollView list, clickable anything else button, `ImageView`
  image, otherwise text.
- Line format: `e7 button "Send" [final]`, `e3 textbox "Message" = "hi"`, `e5 textbox "PIN" [secret]` (never a value),
  flags in this order: final, secret, disabled, checked/unchecked, focused. Header line `WhatsApp (com.whatsapp)`.
- Limits 150 elements and 6,000 characters; past them `truncated = true` and the last line
  `(more on screen: scroll, or read with a query)`. Refs count from `e1` in reading order (top, then left).
- `isFinalName`: a final word as a whole token (camelCase and `_` split) in a name of at most 5 words, or in the view
  id's part after `:id/`. Words: send, submit, pay, delete, remove, post, publish, order, buy, purchase, confirm, save,
  apply, approve, transfer, share, call, dial, reply, checkout, sign, bhejo, bhejein, bhejiye, jama, and the Hindi
  भेजें, भेजो, भेजिए, भुगतान, पुष्टि, हटाएं, हटाओ, खरीदें, ऑर्डर, कॉल (contained in the name).
- `isSecret`: `password` flag, or a token of hint, view id or description in: password, passwd, pwd, passcode, otp,
  pin, mpin, tpin, upi, cvv, cvc.
- `isBlocked`: `ownPkg`; `com.android.settings`, `com.android.packageinstaller`, `com.google.android.packageinstaller`,
  `com.android.permissioncontroller`, `com.google.android.permissioncontroller`, `com.miui.securitycenter`,
  `com.coloros.safecenter`, `com.oplus.safecenter`, `com.google.android.apps.nbu.paisa.user`, `com.phonepe.app`,
  `net.one97.paytm`, `in.org.npci.upiapp`, `com.dreamplug.androidapp`, `com.mobikwik_new`, `com.freecharge.android`,
  `in.amazon.mShop.android.shopping` is NOT blocked; plus any package segment or app-name token equal to bank, banking,
  upi, wallet, pay, or starting with `bank` or `upi`.

- [ ] **Step 1: Write the failing tests** (a small `node(...)` helper builds trees)

```kotlin
@Test fun `a whatsapp chat reads as a short list`()            // header, e1 text "Ramesh Bhai", textbox = "hi", e? button "Send" [final]
@Test fun `a clickable row takes its children's text`()        // row of two TextViews -> one button "Ramesh Bhai · hi there"
@Test fun `secret fields never show their value`()             // password=true, text "1234" -> [secret], no "1234" anywhere in text()
@Test fun `query keeps only matching elements but keeps refs`()// query "send" -> only e7, ref unchanged
@Test fun `long screens are cut with a note`()                 // 400 nodes -> 150 elements, truncated, note line
@Test fun `final words in short labels`()                      // "Send", "Pay ₹500", "Place order", "भेजें", viewId "com.whatsapp:id/send"
@Test fun `long text with a final word is not final`()         // "Ramesh: please send the sample tomorrow morning" -> false
@Test fun `orders tab is not final`()                          // "Orders", "Sender", "Payroll" -> false
@Test fun `secret by hint id or flag`()                        // hint "Enter OTP", viewId "...:id/mpin_input", password flag
@Test fun `bank upi wallet settings and own app are blocked`() // fixed list, "com.csam.icici.bank.imobile", "PayPal", own pkg; Meesho and Amazon not
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/android && gradle :core:test`
Expected: compilation failure (`ScreenReader` unresolved).

- [ ] **Step 3: Implement `Screen.kt` and `Safety.kt` to the rules above**

- [ ] **Step 4: Run the core tests**

Run: `cd apps/android && gradle :core:test`
Expected: BUILD SUCCESSFUL, all tests pass (36 old + the new ones).

- [ ] **Step 5: Commit**

```bash
git add apps/android/core
git commit -m "Phone core: screen as a short element list, final/secret/blocked checks"
```

---

### Task 5: Android core: screen calls, sessions, scaling, WhatsApp send

**Files:**
- Create: `apps/android/core/src/main/kotlin/com/bsmai/phone/core/ScreenTools.kt` (`ScreenStep`, `ScreenTools`,
  `Sessions`, `Scale`, `WhatsAppSend`)
- Modify: `apps/android/core/src/main/kotlin/com/bsmai/phone/core/Protocol.kt`
- Test: `apps/android/core/src/test/kotlin/com/bsmai/phone/core/ScreenToolsTest.kt`, `PhoneToolsTest.kt` (hello)

**Interfaces:**
- Consumes: Task 4's `ScreenList`, `ScreenNode`, `Safety`.
- Produces:
  - `sealed interface ScreenStep`: `Start(session)`, `End(session)`, `Ask(session, text)`, `Read(session, query)`,
    `Tap(session, ref)`, `TapAt(session, x, y)`, `Type(session, ref: String?, text)`, `Swipe(session, direction, ref: String?)`,
    `Key(session, key: GlobalKey)`, `Shot(session)`, `FinalTap(session, ref, buttonText)`, `SendWhatsApp(number, text)`;
    `enum class GlobalKey { BACK, HOME, RECENTS, ENTER }`
  - `object ScreenTools { val NAMES: Set<String>; fun plan(tool: String, args: JsonObject): ScreenStep;
    fun tapRefusal(e: Element): String?; fun typeRefusal(e: Element?): String?; fun keyRefusal(key: GlobalKey, focused: ScreenNode?): String?;
    fun finalTapRefusal(e: Element?, buttonText: String): String?; fun listResult(list: ScreenList): JsonObject }`
    (`NAMES` = the eight `screen_` names, `send_whatsapp`, `screen_end`, `screen_ask`)
  - `class Sessions(private val now: () -> Long)`: `start(id)`, `end(id)`, `stop()`, `touch(id)`,
    `check(id)` (throws `PhoneError`), `active: String?`, `idleMs = 120_000`
  - `data class Scale(val realW: Int, val realH: Int, val maxLong: Int = 1280)`: `shotW`, `shotH`, `toReal(x, y): Pair<Int, Int>` (clamped)
  - `object WhatsAppSend { fun box(root: ScreenNode): ScreenNode?; fun button(root: ScreenNode): ScreenNode?; fun sameText(a: String, b: String): Boolean }`
  - `Protocol.hello(phone: String, version: String, screen: Pair<Int, Int>? = null)`: with `screen`, adds the nine new
    tools to `tools` and `"screen": {"width", "height", "off": []}`; without it, exactly the old hello.

- [ ] **Step 1: Write the failing tests**

```kotlin
@Test fun `screen calls become steps`()                        // screen_tap {ref:"e7"} -> Tap; {x:10,y:20} -> TapAt; key "Recents" -> RECENTS
@Test fun `bad screen calls are refused with a message`()      // no session; swipe "sideways"; key "Volume"; tap with neither ref nor x/y
@Test fun `a final button cannot be tapped plainly`()          // tapRefusal mentions screen_final_tap
@Test fun `secret fields cannot be typed into`()               // typeRefusal mentions password
@Test fun `enter only in a search field`()                     // keyRefusal(ENTER, message box) != null; search box -> null
@Test fun `final tap checks the button text is still there`()  // "Send" on e7 "Send" ok; "Pay" -> refusal; null element -> "read the screen again"
@Test fun `refs from an older list are refused`()              // list.find("e9") on a newer list without e9 -> null -> refusal text
@Test fun `sessions start stop end and go idle`()              // check before start throws; stop -> "pressed Stop"; 2 min idle -> ended
@Test fun `screenshots fit 1280 and taps map back`()           // Scale(1080, 2400): 576x1280; toReal(288, 640) == 540 to 1200; clamped off-screen
@Test fun `whatsapp send button and box are found`()           // viewId com.whatsapp:id/send / desc "Send"; box id ":id/entry"; sameText ignores spaces
@Test fun `hello lists screen tools only with accessibility on`()
```

- [ ] **Step 2: Run and see them fail**

Run: `cd apps/android && gradle :core:test`
Expected: compilation failure (`ScreenTools` unresolved).

- [ ] **Step 3: Implement**

`listResult` returns `{"app", "package", "screen": list.text()}`. Refusal texts are plain English for the AI and name
the tool to use instead (`screen_final_tap`, `screen_read`).

- [ ] **Step 4: Run the core tests**

Run: `cd apps/android && gradle :core:test`
Expected: BUILD SUCCESSFUL.

- [ ] **Step 5: Commit**

```bash
git add apps/android/core
git commit -m "Phone core: screen calls, sessions, scaling and the WhatsApp send check"
```

---

### Task 6: Android app: the Accessibility service and its calls

**Files:**
- Create: `apps/android/app/src/main/kotlin/com/bsmai/phone/ScreenService.kt`,
  `apps/android/app/src/main/res/xml/screen_service.xml`
- Modify: `AndroidManifest.xml`, `res/values/strings.xml`, `PhoneService.kt`

**Interfaces:**
- Consumes: Tasks 4-5 (`ScreenReader`, `ScreenTools`, `Sessions`, `Scale`, `Safety`, `Protocol.hello(..., screen)`).
- Produces: `ScreenService.instance: ScreenService?` (set in `onServiceConnected`, cleared in `onUnbind`/`onDestroy`),
  `ScreenService.on(context): Boolean`, `fun handle(step: ScreenStep): JsonElement` (runs on the calls thread, posts UI
  work to the main thread and waits), `ScreenService.listeners` notified on connect/disconnect;
  `PhoneService.rehello()` sends a fresh hello (called by those listeners).

- [ ] **Step 1: Declare the service**

`screen_service.xml`: `accessibilityEventTypes="typeWindowStateChanged|typeWindowContentChanged|typeWindowsChanged"`,
`accessibilityFeedbackType="feedbackGeneric"`, `accessibilityFlags="flagReportViewIds|flagRetrieveInteractiveWindows|flagIncludeNotImportantViews"`,
`canRetrieveWindowContent`, `canPerformGestures`, `canTakeScreenshot` true, `notificationTimeout="100"`,
`description="@string/screen_service_description"`. Manifest: the service with
`android.permission.BIND_ACCESSIBILITY_SERVICE`, `exported="false"`, the intent filter
`android.accessibilityservice.AccessibilityService` and the meta-data. String: "Lets BSM AI read this phone's screen and
tap and type for you, after you approve a plan in the chat. A bar with Stop shows while it works. Sending, paying,
calling or deleting always asks you first. Bank, UPI and wallet apps and Settings are never read."

- [ ] **Step 2: Implement `ScreenService`**

- Reading: the active window's root plus dialog windows above it (skip `TYPE_INPUT_METHOD` and its own overlay),
  converted to `ScreenNode` with `key` = index into a kept `MutableList<AccessibilityNodeInfo>`; the app name from the
  package label. Keeps the last `ScreenList` for refs.
- Before any `screen_*` step except `Start`/`End`/`Ask`: `sessions.check`; locked or screen off (`KeyguardManager`,
  `PowerManager.isInteractive`) -> "The phone is locked. Ask the person to unlock it."; blocked app in front ->
  "<App> is open; BSM AI does not read or use it." with no list.
- Actions: `Tap` -> `ScreenTools.tapRefusal`, then `ACTION_CLICK` on the node or nearest clickable parent, else a
  50 ms tap gesture at its centre; `TapAt` only after a `Shot` in this session, through `Scale.toReal`, refusing when the
  deepest node under the point is final or secret, or the point is inside the bar; `Type` -> `ACTION_SET_TEXT` (focused
  editable node when no ref); `Swipe` -> `ACTION_SCROLL_FORWARD/BACKWARD` on the ref or the largest scrollable node,
  else a 300 ms swipe gesture across the middle; `Key` -> `GLOBAL_ACTION_BACK/HOME/RECENTS`, `ENTER` ->
  `ACTION_IME_ENTER` (API 30+) on the focused search field; `FinalTap` -> `finalTapRefusal`, then click.
- After an action: wait until no window-content event for 300 ms (at most 2 s), then return `ScreenTools.listResult`.
- `Shot`: API 30+ `takeScreenshot(DEFAULT_DISPLAY, ...)`, scale with `Scale`, JPEG quality 70, thumb 360 px wide at 50;
  below 30: "Screenshots need Android 11; use screen_read."; a failed or black secure-window shot says the app blocks
  screenshots.
- `PhoneService.answer`: tools in `ScreenTools.NAMES` go to `ScreenService.instance?.handle(ScreenTools.plan(...))`, or
  the error "Accessibility is off for BSM AI on this phone. Ask the person to turn it on in BSM AI's setup screen.";
  the hello passes `screen = Scale(realW, realH).let { it.shotW to it.shotH }` when `ScreenService.on(this)`.

- [ ] **Step 3: Push the branch and let CI build it**

Run: `git push -u origin claude/zen-rubin-r5yjlx`, then
`gh api "repos/kr267611/bsm-ai/actions/runs?branch=claude/zen-rubin-r5yjlx&per_page=5" --jq '.workflow_runs[] | [.name,.status,.conclusion] | @tsv'`
Expected: "Android app" completes with `success`. A compile error: read the job log
(`gh api repos/kr267611/bsm-ai/actions/jobs/<id>/logs`), fix, push again.

- [ ] **Step 4: Commit** (before the push in Step 3)

```bash
git add apps/android/app
git commit -m "Phone app: Accessibility service reads the screen and taps, types, scrolls and takes screenshots"
```

---

### Task 7: Android app: the bar, Stop, send_whatsapp, setup steps

**Files:**
- Create: `apps/android/app/src/main/kotlin/com/bsmai/phone/ScreenBar.kt`
- Modify: `ScreenService.kt`, `SetupActivity.kt`

**Interfaces:**
- Consumes: Task 6's `ScreenService`, Task 5's `Sessions`, `WhatsAppSend`, `Intents.whatsapp`.
- Produces: `ScreenBar(service: AccessibilityService, onStop: () -> Unit, onOpen: () -> Unit)` with `show()`,
  `hide()`, `waiting(text: String)` (empty = back to "BSM AI is using your phone"), `rect(): Rect?`.

- [ ] **Step 1: Implement the bar**

A `TYPE_ACCESSIBILITY_OVERLAY` window at the top (`FLAG_NOT_FOCUSABLE`, wrap content height): "BSM AI is using your
phone" and a **Stop** button; while waiting, "Waiting for your OK in BSM AI" and an **Open** button that starts
`MainActivity` with `FLAG_ACTIVITY_NEW_TASK`. `Start` shows it, `End`, Stop and 2 minutes idle hide it; Stop calls
`sessions.stop()`, so the next call answers "The person pressed Stop on the phone. Stop and tell them what was done."

- [ ] **Step 2: Implement `send_whatsapp` in `ScreenService`**

Refuse when locked. Show the bar; open `Intents.whatsapp(number, text)` (fallback `WHATSAPP_BUSINESS`) with
`FLAG_ACTIVITY_NEW_TASK`; poll the active window every 250 ms up to 8 s for `WhatsAppSend.box` holding the text
(`sameText`) and `WhatsAppSend.button`; click it; wait up to 2 s for the box to be empty. Answers
`{"status": "sent", "to": number}` or a `PhoneError` naming what it saw (WhatsApp not installed / chat did not open /
text differs / Send not found / still in the box), leaving the draft. Hide the bar.

- [ ] **Step 3: Setup screen**

After "Battery: Unrestricted": "Allow restricted settings" (only on API 33+ and while Accessibility is off; detail "Android
blocks the next step for apps not from the Play Store until you allow it: open App info, tap the ⋮ menu, then Allow
restricted settings."; button "Open App info" -> `appSettings()`), and "Turn on BSM AI in Accessibility" (done =
`ScreenService.on(this)`; detail "Lets BSM AI read the screen and tap and type for you after you approve a plan. A bar
with Stop shows while it works. Sending or paying always asks you first."; button "Open Accessibility settings" ->
`Settings.ACTION_ACCESSIBILITY_SETTINGS`). The header text drops "You press Send or Call yourself" for "Sending, paying or
calling always needs your OK in the chat."

- [ ] **Step 4: Commit and let CI build it**

```bash
git add apps/android/app
git commit -m "Phone app: Stop bar, one-card WhatsApp send, Accessibility setup steps"
git push -u origin claude/zen-rubin-r5yjlx
```
Expected: the "Android app" run on the branch succeeds (same check as Task 6 Step 3).

---

### Task 8: Web: Screen switch for phones

**Files:**
- Modify: `apps/web/src/app/plugins/page.tsx` (`PhonePanel`)

**Interfaces:**
- Consumes: `PUT /api/pc/devices/{id}/screen` (exists), `PcDevice.screen_ready`, `PcDevice.screen_enabled`.

- [ ] **Step 1: Add the switch and the texts**

Each phone row gets "Screen" + `Toggle` (label `Screen control for <name>`) calling the same `put` as PCs, then reloading;
the status line adds ", Accessibility is off on the phone" when `online && !screen_ready`. The panel's intro becomes:
"BSM AI opens apps, chats and the call screen on your own Android phone, and with Screen on (and Accessibility on in the
app) it can read the screen and tap and type for you. Sending, paying or calling always asks you first."

- [ ] **Step 2: Web checks**

Run: `cd apps/web && npx tsc --noEmit && npx eslint src && npm test && npm run build`
Expected: no type errors, only the 2 known eslint warnings, tests pass, build ok.

- [ ] **Step 3: Commit**

```bash
git add apps/web/src/app/plugins/page.tsx
git commit -m "Connectors: Screen switch for phones"
```

---

### Task 9: Docs, full suites, CI

**Files:**
- Modify: `docs/ARCHITECTURE.md` (phone tools list, `phone_screen.py` row, the phone screen session in the chat flow,
  "add a phone screen tool" row), `apps/android/README.md` (checklist: restricted settings, Accessibility, Screen switch,
  "send hi to <name>" with one card, a screen job with Stop, a bank app refused, a locked phone; release `android-v0.2.0`),
  `docs/superpowers/specs/2026-12-20-android-phone-control-design.md` (Stage 2 bullets point to the new design)

- [ ] **Step 1: Update the three docs**

- [ ] **Step 2: Full suites**

Run: `cd apps/api && uv run pytest -q` ; `cd apps/android && gradle :core:test` ;
`cd apps/chrome_extension && node --test tests/lib.test.js` ; `uv run --with pytest --with cryptography pytest -q apps/android/scripts`
Expected: everything passes.

- [ ] **Step 3: Commit, push the branch, check CI**

```bash
git add docs apps/android/README.md
git commit -m "Docs: phone screen control"
git push -u origin claude/zen-rubin-r5yjlx
```
Expected: the branch's "Android app" run succeeds. Then ask the person before pushing to `main`; after it deploys they
push the tag `android-v0.2.0`.
