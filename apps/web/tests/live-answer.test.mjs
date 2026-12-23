// The answer while it is written (answer_delta), Stop, and following the text down the page. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { applyEvent, endTurn, newAssistantTurn, turnTitle } from "../src/lib/turns.ts";
import { follows } from "../src/lib/follow.ts";

const run = (...events) => events.reduce(applyEvent, newAssistantTurn("k"));
const delta = (text) => ({ type: "answer_delta", text });

test("words show as they come and the finished answer replaces them", () => {
  let t = run({ type: "step_start", step: 1, model: "m" }, delta("Kul "), delta("₹500"));
  assert.equal(t.draft, "Kul ₹500");
  assert.equal(t.text, "");
  t = applyEvent(t, { type: "llm", step: 1, model: "m", thinking: "", text: "" });
  assert.equal(t.draft, "Kul ₹500"); // stays until the answer itself is here, so the text does not blink
  t = applyEvent(t, { type: "answer", text: "Kul ₹500." });
  assert.equal(t.text, "Kul ₹500.");
  assert.equal(t.draft, undefined);
});

test("words before a tool call move into the steps", () => {
  const t = run(delta("Sheet dekhta hoon"), { type: "llm", step: 1, model: "m", thinking: "", text: "Sheet dekhta hoon" });
  assert.equal(t.draft, undefined);
  assert.equal(t.steps[0].text, "Sheet dekhta hoon");
});

test("another model starts with a clean page", () => {
  assert.equal(run(delta("Adha"), { type: "route", model: "b" }).draft, undefined);
  assert.equal(run(delta("Adha"), { type: "step_start", step: 2, model: "b" }).draft, undefined);
  assert.equal(run(delta("Adha"), { type: "error", message: "No model" }).draft, undefined);
});

test("Stop keeps the words that were written", () => {
  const t = endTurn(run(delta("Kul ₹500 aur")), "stopped");
  assert.deepEqual([t.text, t.status, t.note, t.draft], ["Kul ₹500 aur", "done", "Stopped here.", undefined]);
  const none = endTurn(newAssistantTurn("k"), "stopped");
  assert.deepEqual([none.text, none.status, none.note], ["You stopped it.", "done", undefined]);
});

test("a broken connection keeps the words and says so", () => {
  const t = endTurn(run(delta("Kul ₹500 aur")), "broken", "network error");
  assert.equal(t.text, "Kul ₹500 aur");
  assert.equal(t.status, "done");
  assert.match(t.note, /connection broke/i);
  const none = endTurn(newAssistantTurn("k"), "broken", "Could not reach the server: network error");
  assert.deepEqual([none.text, none.status], ["Could not reach the server: network error", "error"]);
});

test("a finished answer is not changed by the end of the stream", () => {
  const t = run({ type: "answer", text: "ok" }, { type: "done", message_id: "1" });
  assert.equal(endTurn(t, "broken", "x"), t);
});

test("a question with only files is named after them", () => {
  assert.equal(turnTitle({ text: "total?", attached: [{ name: "a.jpg" }] }), "total?");
  assert.equal(turnTitle({ text: "", attached: [{ name: "a.jpg" }, { name: "b.pdf" }] }), "a.jpg, b.pdf");
  assert.equal(turnTitle(undefined), "");
});

test("the page follows the text until the person scrolls up", () => {
  const last = { top: 500, height: 1000 };
  assert.equal(follows(true, { top: 500, height: 1100, view: 500 }, last), true); // text grew
  assert.equal(follows(true, { top: 490, height: 1000, view: 500 }, last), false); // scrolled up a little
  assert.equal(follows(false, { top: 495, height: 1000, view: 500 }, { top: 400, height: 1000 }), true); // back down
  assert.equal(follows(false, { top: 300, height: 1000, view: 500 }, { top: 200, height: 1000 }), false);
  assert.equal(follows(true, { top: 380, height: 900, view: 500 }, last), true); // steps folded: the page got shorter
  assert.equal(follows(true, { top: 400, height: 1000, view: 600 }, last), true); // the window got taller
});
