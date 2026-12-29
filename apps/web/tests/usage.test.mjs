// What the Usage page says about this month's money. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { cacheNote, partRows, personName } from "../src/lib/usage.ts";

test("parts of the cost in plain words, the biggest first", () => {
  const rows = partRows([{ key: "answers", cost_inr: 10 }, { key: "writing", cost_inr: 40 }, { key: "new-kind", cost_inr: 1 }]);
  assert.deepEqual(rows.map((r) => r.key), ["writing", "answers", "new-kind"]);
  assert.match(rows[0].label, /first time/);
  assert.equal(rows[2].label, "new-kind"); // a newer server may know more kinds
});

test("the cache share says if it is good", () => {
  assert.equal(cacheNote(null), "");
  assert.match(cacheNote(91), /91%/);
  assert.match(cacheNote(91), /good/);
  assert.match(cacheNote(60), /60%/);
  assert.doesNotMatch(cacheNote(60), /good/);
});

test("people without an email", () => {
  assert.equal(personName("asha@example.com"), "asha@example.com");
  assert.match(personName(""), /[Dd]eleted chats/);
});
