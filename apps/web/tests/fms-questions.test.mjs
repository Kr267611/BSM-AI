import assert from "node:assert/strict";
import { test } from "node:test";
import { draftOf, groups, halfFilled, nextSystem, openIn, parts, toSave, waitingNote } from "../src/lib/fmsQuestions.ts";

const q = (key, more = {}) => ({ key, tab: "FMS", stage: "S1", topic: key, kind: "text", ask: "?", why: "", optional: false, guess: null, guess_text: "", value: null, answer: "", by: "", at: null, open: true, ...more });
const sure = (key, more = {}) => q(key, { open: false, ...more });

test("one group per stage, the doers together", () => {
  const got = groups({ questions: [q("kind", { stage: "" }), q("a"), q("b"), q("c", { stage: "S2" }), q("p1", { tab: "", stage: "", kind: "person" }), q("p2", { tab: "", stage: "", kind: "person" }), sure("o", { tab: "", stage: "", optional: true })] });
  assert.deepEqual(got.map((g) => [g.title, g.questions.length]), [["The whole sheet", 1], ["S1", 2], ["S2", 1], ["Who the doers are", 2], ["Anything else", 1]]);
  assert.equal(got[1].tab, ""); // one tab: its name says nothing
  assert.equal(openIn(got[4].questions), 0);
});

test("what needs a person stands apart from what BSM AI took by itself", () => {
  const all = [sure("kind", { stage: "" }), q("doer"), sure("rule"), sure("plan"), sure("from", { answer: "Order date" }), sure("other", { tab: "", stage: "", optional: true })];
  const got = parts({ questions: all });
  assert.deepEqual([got.needed, got.known, got.more].map((list) => list.map((g) => [g.title, g.questions.map((x) => x.key)])),
    [[["S1", ["doer"]]], [["The whole sheet", ["kind"]], ["S1", ["rule", "plan", "from"]]], [["Anything else", ["other"]]]]);
});

test("what BSM AI took by itself is only saved when a person changes it", () => {
  const plan = sure("plan", { kind: "column", guess: { col: 3 } });
  const who = sure("who", { kind: "person", name: "Asha", guess: { name: "Asha", emp_id: "" } });
  assert.deepEqual(toSave([plan, who], {}), []);
  assert.deepEqual(toSave([plan, who], { plan: { ...draftOf(plan), col: 4 }, who: { ...draftOf(who), name: "Asha Rao" } }),
    [{ key: "plan", value: { col: 4 } }, { key: "who", value: { name: "Asha Rao", emp_id: "" } }]);
});

test("saving agrees with the guesses, and leaves out what is empty or was saved before", () => {
  const all = [q("plan", { kind: "column", guess: { col: 3 } }), q("doer", { kind: "doer" }), q("rule", { kind: "rule", guess: { rules: [] } }),
    sure("from", { value: { text: "Order date" }, answer: "Order date" }), q("who", { kind: "person" })];
  assert.deepEqual(toSave(all, {}), [{ key: "plan", value: { col: 3 } }, { key: "rule", value: { rules: [] } }]);
  const drafts = { from: { ...draftOf(all[3]), text: "Lot date " }, who: { ...draftOf(all[4]), name: "Asha", emp_id: "E7" } };
  assert.deepEqual(toSave(all, drafts).slice(2), [{ key: "from", value: { text: "Lot date" } }, { key: "who", value: { name: "Asha", emp_id: "E7" } }]);
});

test("a condition that is half filled in is not saved", () => {
  const rule = q("rule", { kind: "rule" });
  assert.match(halfFilled([rule], { rule: { ...draftOf(rule), rules: [{ col: 1, is: "Export", doer: "" }] } }), /every condition/);
  assert.equal(halfFilled([rule], { rule: { ...draftOf(rule), rules: [{ col: 1, is: "Export", doer: "Asha" }] } }), "");
});

test("the line above the list, and which system comes next", () => {
  const w = { open: 12, waiting: 1, not_connected: 3, systems: [{ system_id: "a", open: 0 }, { system_id: "b", open: 12 }] };
  assert.equal(waitingNote(w), "BSM AI needs 12 answers about 1 connected system: the sheet does not say it, and the score needs it.");
  assert.equal(waitingNote({ ...w, open: 1 }), "BSM AI needs 1 answer about 1 connected system: the sheet does not say it, and the score needs it.");
  assert.equal(nextSystem(w, "a"), "b");
  assert.equal(nextSystem(w, "b"), null);
});
