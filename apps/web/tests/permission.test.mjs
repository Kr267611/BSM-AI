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
    "Auto mode: sheet edits, Drive changes and tasks on your PC run without asking. Messages, new websites and Trash still ask.",
  );
});

test("a write that ran in Auto becomes an Auto done step", () => {
  let t = newAssistantTurn("k");
  t = applyEvent(t, { type: "tool_call", step: 1, id: "c1", name: "sheet_edit_apply", input: {}, needs_approval: true });
  t = applyEvent(t, { type: "auto_approved", tool: "sheet_edit_apply", summary: "2 changes to Google Sheet 'Sample' › Sheet1", card: null });
  assert.deepEqual(t.steps[1], { kind: "auto", tool: "sheet_edit_apply", summary: "2 changes to Google Sheet 'Sample' › Sheet1" });
  assert.deepEqual(autoDone(t).map((s) => s.summary), ["2 changes to Google Sheet 'Sample' › Sheet1"]);
  assert.deepEqual(autoDone(newAssistantTurn("x")), []);
});
