// Run: npm test (node --test with type stripping, no packages needed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { PERIODS, jobsUrl, periodName } from "../src/lib/weakSpots.ts";

test("jobs url carries every filter, including several weeks and one stage", () => {
  assert.equal(jobsUrl({ title: "x", dept: "d1" }), "/api/departments/d1/jobs?");
  const url = jobsUrl({ title: "x", dept: "d 1", system: "s1", doer: "CRM team", week: "2026-11-09", weeks: 4, stage: "S2 - Dispatch", late: true });
  const [path, query] = url.split("?");
  assert.equal(path, "/api/departments/d%201/jobs");
  assert.deepEqual(Object.fromEntries(new URLSearchParams(query)), {
    system: "s1", doer: "CRM team", week: "2026-11-09", weeks: "4", stage: "S2 - Dispatch", late: "true",
  });
});

test("one week is the default and is not sent", () => {
  assert.equal(jobsUrl({ title: "x", dept: "d1", week: "2026-11-30", weeks: 1 }), "/api/departments/d1/jobs?week=2026-11-30");
});

test("this month is sent as 0 weeks, with its first day", () => {
  assert.equal(jobsUrl({ title: "x", dept: "d1", week: "2026-12-01", weeks: 0 }), "/api/departments/d1/jobs?week=2026-12-01&weeks=0");
});

test("period names", () => {
  assert.deepEqual(PERIODS, [1, 4, 8]);
  assert.equal(periodName(1), "Last week");
  assert.equal(periodName(4), "4 weeks");
});
