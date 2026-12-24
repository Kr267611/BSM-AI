// Run: npm test (node --test with type stripping, no packages needed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { isTalkKey, showsButton, startsFresh, talksHere } from "../src/lib/talk.ts";

const key = (o) => ({ code: "KeyM", ctrlKey: true, shiftKey: false, altKey: false, metaKey: false, repeat: false, ...o });

test("only Ctrl+M opens the panel, on any keyboard language", () => {
  assert.equal(isTalkKey(key({})), true);
  assert.equal(isTalkKey(key({ key: "स" })), true); // a Hindi keyboard: the same key, another letter
  for (const o of [{ ctrlKey: false }, { shiftKey: true }, { altKey: true }, { metaKey: true }, { code: "KeyN" }])
    assert.equal(isTalkKey(key(o)), false);
  assert.equal(isTalkKey(key({ repeat: true })), false); // held down: do not flicker
});

test("no panel where nobody is signed in, nor inside its own window", () => {
  for (const p of ["/login", "/link", "/talk"]) assert.equal(talksHere(p), false);
  for (const p of ["/", "/fms", "/usage"]) assert.equal(talksHere(p), true);
});

test("the round button stays away from pages with a voice button in the same place", () => {
  assert.equal(showsButton("/", null), false);
  assert.equal(showsButton("/fms", "ask"), false);
  assert.equal(showsButton("/fms", null), true);
  assert.equal(showsButton("/fms", "weak"), true);
  assert.equal(showsButton("/usage", "ask"), true);
  assert.equal(showsButton("/login", null), false);
});

test("a panel closed for more than ten minutes starts a new chat", () => {
  const now = 1_000_000_000;
  assert.equal(startsFresh(null, now), false); // never closed yet
  assert.equal(startsFresh(now - 9 * 60_000, now), false);
  assert.equal(startsFresh(now - 11 * 60_000, now), true);
});
