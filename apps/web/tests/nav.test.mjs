// Which pages the rail and the panel show. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { panelFor, railCurrent, railItems, settingsItems } from "../src/lib/nav.ts";

const hrefs = (items) => items.map((i) => i.href);

test("panel per page", () => {
  assert.equal(panelFor("/"), "chats");
  assert.equal(panelFor("/access"), "settings");
  assert.equal(panelFor("/logs"), "settings");
  assert.equal(panelFor("/plugins"), null);
  assert.equal(panelFor("/fms"), null);
  assert.equal(panelFor("/skills"), null);
});

test("rail for an admin", () => {
  assert.deepEqual(hrefs(railItems(() => true)), ["/", "/plugins", "/skills", "/sheet-changes", "/artifacts", "/fms"]);
});

test("rail for a person with chat and FMS", () => {
  const canOpen = (h) => h === "/" || h === "/fms";
  assert.deepEqual(hrefs(railItems(canOpen)), ["/", "/fms"]);
  assert.deepEqual(settingsItems(canOpen), []);
});

test("settings for usage only", () => {
  assert.deepEqual(hrefs(settingsItems((h) => h === "/usage")), ["/usage"]);
});

test("current rail item", () => {
  assert.equal(railCurrent("/"), "/");
  assert.equal(railCurrent("/fms"), "/fms");
  assert.equal(railCurrent("/models"), "settings");
  assert.equal(railCurrent("/bots"), null);
});
