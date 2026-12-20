// The /link page pairs the desktop app (over 127.0.0.1) or the Android app (through its intent). Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { PHONE_PACKAGE, readLink, returnUrl } from "../src/lib/link.ts";

const CH = "a".repeat(43);

test("a phone link needs no port and returns through the app's intent", () => {
  const l = readLink(new URLSearchParams(`app=phone&challenge=${CH}&pc=Pixel%208`));
  assert.deepEqual([l.app, l.valid, l.pc], ["phone", true, "Pixel 8"]);
  assert.equal(PHONE_PACKAGE, "com.bsmai.phone");
  assert.equal(returnUrl("phone", 0, "code=x"), "intent://linked?code=x#Intent;scheme=bsmai;package=com.bsmai.phone;end");
});

test("a pc link still needs its port", () => {
  assert.equal(readLink(new URLSearchParams(`challenge=${CH}&pc=OFFICE-PC1`)).valid, false);
  const l = readLink(new URLSearchParams(`port=5000&challenge=${CH}&pc=OFFICE-PC1`));
  assert.deepEqual([l.app, l.valid, l.port], ["pc", true, 5000]);
  assert.equal(returnUrl("pc", 5000, "cancel=1"), "http://127.0.0.1:5000/done?cancel=1");
});

test("an unknown app is treated as a pc link", () => {
  assert.equal(readLink(new URLSearchParams(`app=tablet&challenge=${CH}&pc=X`)).app, "pc");
});

test("bad challenges and names are refused", () => {
  assert.equal(readLink(new URLSearchParams(`app=phone&challenge=short&pc=X`)).valid, false);
  assert.equal(readLink(new URLSearchParams(`app=phone&challenge=${CH}&pc=`)).valid, false);
  assert.equal(readLink(new URLSearchParams(`app=phone&challenge=${CH}&pc=${"x".repeat(61)}`)).valid, false);
});
