import assert from "node:assert/strict";
import { test } from "node:test";
import { ask, forget, lastSeen } from "../src/lib/kept.ts";

const answer = (value) => async () => value;

test("a page opened again has its last answer at once, each period its own", async () => {
  assert.equal(lastSeen("asha", "/doers?weeks=4"), null);
  assert.deepEqual(await ask("asha", "/doers?weeks=4", answer({ n: 1 })), { n: 1 });
  assert.deepEqual(lastSeen("asha", "/doers?weeks=4"), { n: 1 });
  assert.equal(lastSeen("asha", "/doers?weeks=8"), null);
  await ask("asha", "/doers?weeks=4", answer({ n: 2 }));
  assert.deepEqual(lastSeen("asha", "/doers?weeks=4"), { n: 2 });
});

test("nobody sees what another person's page showed", async () => {
  await ask("asha", "/systems", answer("hers"));
  assert.equal(lastSeen("ramesh", "/systems"), null);
  forget();
  assert.equal(lastSeen("asha", "/systems"), null);
});

test("when the server does not answer, the last numbers stay and the error is told", async () => {
  await ask("asha", "/weak", answer("old"));
  await assert.rejects(ask("asha", "/weak", async () => { throw new Error("no answer"); }), /no answer/);
  assert.equal(lastSeen("asha", "/weak"), "old");
});

test("an answer that comes after access was taken away is not kept", async () => {
  let arrive;
  const late = ask("asha", "/late", () => new Promise((r) => { arrive = r; }));
  forget();
  arrive("too late");
  assert.equal(await late, "too late");
  assert.equal(lastSeen("asha", "/late"), null);
});
