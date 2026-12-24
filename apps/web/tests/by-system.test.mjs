import assert from "node:assert/strict";
import { test } from "node:test";
import { days, sortRows, sheetNote } from "../src/lib/bySystem.ts";

const rows = [
  { system: "Order FMS", score_pct: -62.5, planned: 4, avg_delay: 4, worst: { days: 6 } },
  { system: "New FMS", score_pct: null, planned: 0, avg_delay: null, worst: null },
  { system: "Spare FMS", score_pct: -10, planned: 9, avg_delay: 1.3, worst: { days: 40 } },
];
const names = (key, down) => sortRows(rows, key, down).map((r) => r.system);

test("systems sort by any column, and those without a number always come last", () => {
  assert.deepEqual(names("score_pct", false), ["Order FMS", "Spare FMS", "New FMS"]);
  assert.deepEqual(names("score_pct", true), ["Spare FMS", "Order FMS", "New FMS"]);
  assert.deepEqual(names("worst", true), ["Spare FMS", "Order FMS", "New FMS"]);
  assert.deepEqual(names("avg_delay", true), ["Order FMS", "Spare FMS", "New FMS"]);
  assert.deepEqual(names("system", false), ["New FMS", "Order FMS", "Spare FMS"]);
  assert.equal(rows[0].system, "Order FMS"); // the list itself is not changed
});

test("doers sort by their own name, and the same score goes to who had more work", () => {
  const doers = [
    { doer: "Ramesh", score_pct: -20, planned: 40, worst: null },
    { doer: "Lucky", score_pct: 0, planned: 5, worst: null },
    { doer: "Asha", score_pct: 0, planned: 60, worst: null },
  ];
  const order = (key, down) => sortRows(doers, key, down, "doer").map((r) => r.doer);
  assert.deepEqual(order("score_pct", true), ["Asha", "Lucky", "Ramesh"]);
  assert.deepEqual(order("score_pct", false), ["Ramesh", "Asha", "Lucky"]);
  assert.deepEqual(order("doer", false), ["Asha", "Lucky", "Ramesh"]);
});

test("days are written as people say them", () => {
  assert.equal(days(1), "1 day");
  assert.equal(days(6), "6 days");
  assert.equal(days(1.3), "1.3 days");
  assert.equal(days(null), "—");
});

test("a system that is not scored says why, and what still works", () => {
  const sheet = { kind: "Sheet", url: "https://docs.google.com/spreadsheets/d/x/edit" };
  const looker = { kind: "Looker", url: "https://lookerstudio.google.com/x" };
  assert.match(sheetNote("Other", [looker, sheet, sheet]), /Format is Other.*not scored.*Ask FMS.*2 linked sheets/);
  assert.match(sheetNote("", [sheet]), /no Format.*its linked sheet/);
  assert.equal(sheetNote("Other", [looker]), "This system has no Google Sheet, so only its link is kept.");
});
