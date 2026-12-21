// Run: npm test. The chat hands a Chrome key only to the BSM AI extension, found by its fixed ID.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { EXTENSION_ID, EXTENSION_ORIGIN, PAIR_SIGN_IN, deviceName, isPairRequest, isTabMessage, pairError } from "../src/lib/extension.ts";

test("the fixed ID is the one Chrome computes from the manifest key", () => {
  const manifest = JSON.parse(readFileSync(new URL("../../chrome_extension/manifest.json", import.meta.url), "utf8"));
  const hex = createHash("sha256").update(Buffer.from(manifest.key, "base64")).digest("hex").slice(0, 32);
  const id = [...hex].map((c) => String.fromCharCode(97 + parseInt(c, 16))).join("");
  assert.equal(EXTENSION_ID, id);
  assert.equal(EXTENSION_ORIGIN, `chrome-extension://${id}`);
});

test("only the BSM AI extension around the chat may ask for a key", () => {
  assert.equal(isPairRequest(true, EXTENSION_ORIGIN, { type: "bsm-pair" }), true);
  assert.equal(isPairRequest(false, EXTENSION_ORIGIN, { type: "bsm-pair" }), false); // not the parent frame
  assert.equal(isPairRequest(true, "chrome-extension://abcdefghijklmnopabcdefghijklmnop", { type: "bsm-pair" }), false);
  assert.equal(isPairRequest(true, "https://evil.example.com", { type: "bsm-pair" }), false);
  assert.equal(isPairRequest(true, EXTENSION_ORIGIN, { type: "bsm-tab" }), false);
  assert.equal(isPairRequest(true, EXTENSION_ORIGIN, null), false);
  assert.equal(isPairRequest(true, EXTENSION_ORIGIN, "bsm-pair"), false);
});

test("the new key is named after the computer", () => {
  assert.equal(deviceName("Windows"), "Chrome on Windows");
  assert.equal(deviceName("macOS"), "Chrome on macOS");
  assert.equal(deviceName(""), "Chrome");
  assert.equal(deviceName(undefined), "Chrome");
  assert.equal(deviceName("x".repeat(200)).length <= 60, true);
});

test("a failed key says why in words", () => {
  assert.equal(pairError(new Error("Sign in with Google to connect Chrome.")), "Sign in with Google to connect Chrome.");
  assert.equal(pairError(new Error("401")), PAIR_SIGN_IN); // a bare status code means nothing to a person
  assert.equal(pairError(new Error("500")), PAIR_SIGN_IN);
  assert.equal(pairError("oops"), PAIR_SIGN_IN);
  assert.equal(pairError(new Error("x".repeat(500))).length, 200);
});

test("only the BSM AI extension around the chat may say which tab is open", () => {
  const msg = { type: "bsm-tab", tab: { id: 1, url: "https://example.com", title: "x" } };
  assert.equal(isTabMessage(true, EXTENSION_ORIGIN, msg), true);
  assert.equal(isTabMessage(false, EXTENSION_ORIGIN, msg), false); // not the parent frame
  assert.equal(isTabMessage(true, "chrome-extension://abcdefghijklmnopabcdefghijklmnop", msg), false); // another extension
  assert.equal(isTabMessage(true, "https://evil.example.com", msg), false);
  assert.equal(isTabMessage(true, EXTENSION_ORIGIN, { type: "bsm-pair" }), false);
  assert.equal(isTabMessage(true, EXTENSION_ORIGIN, null), false);
});
