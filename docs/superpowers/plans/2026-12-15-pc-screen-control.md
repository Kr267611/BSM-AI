# Office PC Screen Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude in BSM AI can look at and drive an office PC's screen, after one approval per question, with live view, Stop and mouse takeover.

**Architecture:** The PC connector gains a `screen` call that runs one member of Claude's computer toolset on the real screen (mss/Pillow/pyautogui behind a swappable backend). The server adds a per-PC `screen_control` tool; once approved it opens a screen session for the rest of the run, the Claude request carries `computer_toolset_20260801`, and Claude's computer calls are forwarded to that PC.

**Tech Stack:** Python 3.12 (connector: mss, Pillow, pyautogui, pyperclip), FastAPI, Anthropic SDK, Next.js.

**Spec:** `docs/superpowers/specs/2026-12-15-pc-screen-control-design.md`

## Global Constraints

- Both switches off by default: `[screen] enabled` in the PC's config.toml, and `pc_devices.screen_enabled` (admin switch).
- Toolset entry: `{"type": "computer_toolset_20260801", "configs": {<member>: {"enabled": false}}}`, no name; results echo `"toolset_name": "computer"`.
- Supported members: screenshot, zoom, left_click, right_click, middle_click, double_click, triple_click, mouse_move, left_click_drag, scroll, type, key, wait, cursor_position. Off: left_mouse_down, left_mouse_up, hold_key.
- Batch failure text, exact: `Not executed: an earlier computer action in this turn failed.`
- Screenshots: JPEG, fit inside 1280x800; thumbnail 360 px wide for the chat; `wait` capped at 10 s.
- Session limits: 50 steps, 900 s, ₹150 (`SCREEN_MAX_STEPS`, `SCREEN_MAX_SECONDS`, `SCREEN_MAX_COST_INR`).
- Claude only; a Claude failure during a session ends the run (no hand-over).
- Screenshots never saved in the messages table; non-Claude providers see "[screenshot]".

## Review Focus

- A person moves the mouse mid-task: every later action in that session is refused, not only the next one (connector test).
- The admin switch is turned off while a PC is connected: `screen_control` disappears from the tool list at the next question (server test).
- Claude batches 3 calls and the 2nd fails: 3rd gets the exact "Not executed" text (server test).
- Non-Claude model answers the next question in the same chat: history with image results still converts (server test).
- Coordinates on a 1920x1080 screen map back exactly (connector test).

---

### Task 1: Connector screen calls

**Files:** Create `apps/pc_connector/screen.py`, `apps/pc_connector/tests/test_screen.py`; modify `connector.py` (Config.screen, load_config, hello, handle), `requirements.txt`, `config.example.toml`.

**Interfaces:**
- Produces: `class Screen(backend=None, max_w=1280, max_h=800)`, `Screen.call(member: str, args: dict, session: str) -> dict`, returning `{"image": b64jpeg, "thumb": b64jpeg, "width": int, "height": int}` for screenshot/zoom, else `{"text": str}`; raises `ScreenError`.
- Hello gains `"screen": {"width": w, "height": h}` when enabled (absent otherwise). Server call shape: `{"tool": "screen", "args": {"member": str, "input": dict, "session": str}}`.

- [ ] Tests first (FakeBackend 1920x1080): `test_screenshot_scaled_to_fit` (1280x720 image), `test_click_maps_to_real_pixels` ([640,360] → (960,540)), `test_key_names_mapped` ("Return"→["enter"], "ctrl+s"→["ctrl","s"], "Page_Down"→["pagedown"], unknown → ScreenError), `test_takeover_pauses_session` (move fake mouse, next click and every later action in that session refused, other session fine), `test_wait_capped`, `test_unknown_member_refused`, `test_screen_off_by_default` (no `screen` in hello, `screen` call refused).
- [ ] Run, see them fail; implement; run connector suite green.

### Task 2: Server screen session

**Files:** modify `apps/api/app/llm/base.py` (ToolCall.toolset, `content_text`), `llm/anthropic_provider.py` (toolset entry, toolset_name in/out, list content), `llm/openai_provider.py` + `llm/gemini_provider.py` (`content_text`), `office_pc.py` (screen_enabled column, Link.screen, `set_screen`, screen_control tool, `screen_call`, `SCREEN` ContextVar), `orchestrator.py` (session limits, toolset pass-through, computer call loop, no hand-over), `config.py`, `main.py` (PUT `/api/pc/devices/{id}/screen`, plugin status fields, steps without images). Test: `apps/api/tests/test_pc_screen.py`.

**Interfaces:**
- Produces: `office_pc.set_screen(device_id: str, enabled: bool) -> bool`; plugin `pc` status gains `screen_ready: bool`, `screen_enabled: bool`; chat event `{"type": "screen", "step": n, "image": "data:image/jpeg;base64,..."}` (live only).

- [ ] Tests first: tool absent unless both switches on; approval card then computer toolset sent on the next Claude call; screenshot result is an image block with toolset_name; batch failure text; limits switch to 50/900/150; Claude failure ends the run; `content_text` for OpenAI replay; saved steps carry no image; admin-only switch endpoint.
- [ ] Run, see them fail; implement; full API suite green.

### Task 3: Web

**Files:** modify `apps/web/src/app/plugins/page.tsx` (Screen control switch on PC cards, admin only; "PC ke config me band" note when not ready), the run-steps view (latest screenshot thumbnail while running).

- [ ] tsc, eslint, build green; check in the browser.

### Task 4: Docs and end-to-end

- [ ] README section (Hinglish): turning screen on, what it can and cannot do, the rules.
- [ ] End to end on this machine: local API + real connector with real screen + fake Claude doing screenshot, cursor_position, mouse_move only; check approval, image round trip, takeover pause.
