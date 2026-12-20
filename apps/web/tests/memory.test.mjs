// The person's own memory in chat. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { remembered } from "../src/lib/memory.ts";
import { applyEvent, newAssistantTurn } from "../src/lib/turns.ts";

function turnWith(calls) {
  let t = newAssistantTurn("k");
  calls.forEach(([name, result, ok = true], i) => {
    const id = `c${i}`;
    t = applyEvent(t, { type: "tool_call", step: 1, id, name, input: {}, needs_approval: false });
    if (result !== undefined) t = applyEvent(t, { type: "tool_result", id, ok, result: ok ? result : undefined, error: ok ? undefined : "x" });
  });
  return t;
}

test("only lines that were really saved show as Remembered", () => {
  const t = turnWith([
    ["memory_save", { status: "saved", id: "m1", text: "Reports in lakh." }],
    ["memory_save", { status: "already", id: "m0", text: "My department is Weaving." }],
    ["memory_save", { status: "full", message: "Memory is full" }],
    ["memory_save", null, false],
    ["memory_save", undefined],
    ["sql_query", { status: "saved", id: "x", text: "not memory" }],
  ]);
  assert.deepEqual(remembered(t), [{ id: "m1", text: "Reports in lakh." }]);
  assert.deepEqual(remembered(newAssistantTurn("x")), []);
});
