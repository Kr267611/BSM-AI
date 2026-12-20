// Permission mode (Ask every time / Auto). Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { modeNote, modeToSend, PERMISSION_KEY } from "../src/lib/permission.ts";
import { applyEvent, autoDone, newAssistantTurn } from "../src/lib/turns.ts";

test("Auto is sent only when chosen and allowed", () => {
  assert.equal(modeToSend("auto", true), "auto");
  assert.equal(modeToSend("auto", false), "ask");
  assert.equal(modeToSend("ask", true), "ask");
  assert.equal(modeToSend(null, true), "ask");
  assert.equal(modeToSend("yes", true), "ask");
  assert.equal(PERMISSION_KEY, "bsm:permission");
});

test("the note under the question box says which mode is on", () => {
  assert.equal(modeNote("ask"), "BSM AI can make mistakes. It asks for your approval before sending or writing anything.");
  assert.equal(
    modeNote("auto"),
    "Auto mode: sheet edits, Drive changes, tasks on your PC and WhatsApp messages from your phone run without asking. Other messages, new websites and Trash still ask.",
  );
});

test("a write that ran in Auto becomes an Auto step", () => {
  let t = newAssistantTurn("k");
  t = applyEvent(t, { type: "tool_call", step: 1, id: "c1", name: "sheet_edit_apply", input: {}, needs_approval: true });
  t = applyEvent(t, { type: "auto_approved", id: "c1", tool: "sheet_edit_apply", summary: "2 changes to Google Sheet 'Sample' › Sheet1", card: null });
  assert.deepEqual(t.steps[1], { kind: "auto", id: "c1", tool: "sheet_edit_apply", summary: "2 changes to Google Sheet 'Sample' › Sheet1" });
  assert.deepEqual(autoDone(newAssistantTurn("x")), []);
});

test("Auto done only when the write really finished", () => {
  const ran = (result) => {
    let t = newAssistantTurn("k");
    t = applyEvent(t, { type: "tool_call", step: 1, id: "c1", name: "w", input: {}, needs_approval: true });
    t = applyEvent(t, { type: "auto_approved", id: "c1", tool: "w", summary: "S", card: null });
    if (result) t = applyEvent(t, { type: "tool_result", id: "c1", ...result });
    return autoDone(t).map((s) => s.state);
  };
  assert.deepEqual(ran(null), ["running"]);
  assert.deepEqual(ran({ ok: true, result: { status: "applied", written: 2 } }), ["done"]);
  assert.deepEqual(ran({ ok: true, result: { ok: true } }), ["done"]); // a PC task: no status means it ran
  assert.deepEqual(ran({ ok: true, result: { status: "stale", message: "The sheet had changed" } }), ["failed"]);
  assert.deepEqual(ran({ ok: true, result: { status: "partial" } }), ["failed"]);
  assert.deepEqual(ran({ ok: false, error: "Tool failed: offline" }), ["failed"]);
});
