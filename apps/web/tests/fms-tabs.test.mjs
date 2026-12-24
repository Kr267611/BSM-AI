// Run: npm test (node --test with type stripping, no packages needed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { fmsTabs } from "../src/lib/fmsTabs.ts";

const ids = (o) => fmsTabs(o).map((t) => t.id);

test("each tab only for those who can use it", () => {
  assert.deepEqual(ids({ chat: true, edit: true, companyWide: true }),
    ["dashboard", "systems", "bysystem", "bydoer", "score", "weak", "reminders", "doers", "report", "ask", "check"]);
  assert.deepEqual(ids({ chat: true, edit: true, companyWide: false }),
    ["dashboard", "systems", "bysystem", "bydoer", "score", "weak", "reminders", "doers", "report", "ask"]);
  assert.deepEqual(ids({ chat: true, edit: false, companyWide: false }), ["dashboard", "systems", "bysystem", "bydoer", "score", "weak", "report", "ask"]);
  assert.deepEqual(ids({ chat: false, edit: false, companyWide: false }), ["dashboard", "systems", "bysystem", "bydoer", "score", "weak", "report"]);
  assert.equal(fmsTabs({ chat: false, edit: false, companyWide: false })[0].label, "Dashboard"); // what /fms opens on
  assert.equal(fmsTabs({ chat: true, edit: false, companyWide: false }).find((t) => t.id === "ask").label, "Ask FMS");
});
