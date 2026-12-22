// Run: npm test (node --test with type stripping, no packages needed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { fmsTabs } from "../src/lib/fmsTabs.ts";

const ids = (o) => fmsTabs(o).map((t) => t.id);

test("Ask FMS needs chat; the accuracy check needs company-wide edit", () => {
  assert.deepEqual(ids({ chat: true, companyWide: true }), ["systems", "score", "weak", "ask", "check"]);
  assert.deepEqual(ids({ chat: true, companyWide: false }), ["systems", "score", "weak", "ask"]);
  assert.deepEqual(ids({ chat: false, companyWide: false }), ["systems", "score", "weak"]);
  assert.equal(fmsTabs({ chat: true, companyWide: false }).find((t) => t.id === "ask").label, "Ask FMS");
});
