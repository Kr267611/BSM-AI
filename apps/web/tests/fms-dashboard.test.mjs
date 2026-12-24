// The FMS dashboard's words and its line of weekly scores. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { boardUrl, change, countJobsUrl, crumbs, jobKey, pageUrl, placeOf, sortLines, trendShape } from "../src/lib/fmsDashboard.ts";
import { STATE_TEXT } from "../src/lib/fmsStates.ts";

const week = (score_pct, i) => ({ week: `2026-11-0${i + 1}`, score_pct });

test("the change says better or worse in words, and against which weeks", () => {
  assert.deepEqual(change(7.89, 1), { tone: "ok", text: "7.9 points better than the week before" });
  assert.deepEqual(change(-4.68, 4), { tone: "bad", text: "4.7 points worse than the 4 weeks before" });
  assert.deepEqual(change(1, 8), { tone: "ok", text: "1.0 point better than the 8 weeks before" });
  assert.deepEqual(change(-0.04, 1), { tone: "muted", text: "Same as the week before" });
  assert.deepEqual(change(null, 1), { tone: "muted", text: "Nothing to compare with in the week before" });
});

test("the line has 0 at the top and round steps down to below the lowest score", () => {
  const t = trendShape([week(-33.33, 0), week(-8, 1), week(0, 2)], -10);
  assert.deepEqual(t.ticks, [0, -10, -20, -30, -40]);
  assert.deepEqual(t.points.map((p) => [p.x, p.y]), [[0, 83.3], [50, 20], [100, 0]]);
  assert.deepEqual(t.lines, ["0,83.3 50,20 100,0"]);
  assert.equal(t.good, 25);
});

test("a week without jobs breaks the line, and a single week is only a dot", () => {
  const t = trendShape([week(-50, 0), week(null, 1), week(-20, 2), week(-100, 3)], -10);
  assert.deepEqual(t.ticks, [0, -25, -50, -75, -100]);
  assert.deepEqual(t.lines, ["66.7,20 100,100"]);
  assert.deepEqual(t.points.map((p) => p.y), [50, null, 20, 100]);
});

test("very good weeks still get a readable scale, and no scores no line", () => {
  assert.deepEqual(trendShape([week(-1, 0), week(0, 1)], -10).ticks, [0, -5, -10, -15]); // the mark for Good stays in view
  assert.deepEqual(trendShape([week(null, 0), week(null, 1)], -10).lines, []);
  assert.equal(trendShape([week(-3, 0)], -10).points[0].x, 50);
});

test("the server is asked about the place that is open", () => {
  assert.equal(boardUrl(4, {}), "/api/fms/dashboard?weeks=4");
  assert.equal(boardUrl(1, { dept: "d 1" }), "/api/fms/dashboard?weeks=1&department=d+1");
  assert.equal(boardUrl(1, { dept: "d1", system: "s1", doer: "Asha & co" }), "/api/fms/dashboard?weeks=1&department=d1&system=s1&doer=Asha+%26+co");
});

test("a count asks for its own jobs", () => {
  assert.equal(countJobsUrl("late_old", 1, {}), "/api/fms/jobs?what=late_old&weeks=1");
  assert.equal(countJobsUrl("delayed", 4, { dept: "d1", system: "s1", stage: "S2 Check" }), "/api/fms/jobs?what=delayed&weeks=4&department=d1&system=s1&stage=S2+Check");
});

test("the open place is in the page's address, so Back goes one step up", () => {
  for (const place of [{}, { dept: "d1" }, { dept: "d1", system: "s1" }, { dept: "d1", doer: "Asha Rao" }]) {
    assert.deepEqual(placeOf(new URLSearchParams(pageUrl(place).split("?")[1])), place);
  }
  assert.equal(pageUrl({}), "/fms?tab=dashboard");
});

test("the path runs from all departments to what is open", () => {
  const at = (o) => crumbs({ department: "", system: "", doer: "", names: { department: "Sales", system: "Order FMS", doer: "Asha" }, departments: [{ id: "d1" }, { id: "d2" }], ...o });
  assert.deepEqual(at({}), []); // nothing above it
  assert.deepEqual(at({ department: "d1" }), [{ name: "All departments", place: {} }, { name: "Sales", place: { dept: "d1" } }]);
  assert.deepEqual(at({ department: "d1", system: "s1" }).at(-1), { name: "Order FMS", place: { dept: "d1", system: "s1" } });
  assert.deepEqual(at({ department: "d1", doer: "Asha" }).map((c) => c.name), ["All departments", "Sales", "Asha"]);
  // A person with one department never sees "all".
  assert.deepEqual(at({ department: "d1", departments: [{ id: "d1" }] }), []);
  assert.deepEqual(at({ department: "d1", system: "s1", departments: [{ id: "d1" }] }).map((c) => c.name), ["Sales", "Order FMS"]);
});

test("a table is sorted by any number, and lines without one stay last", () => {
  const rows = [{ name: "B", score_pct: -5, late_now: 2 }, { name: "a", score_pct: null, late_now: 9 }, { name: "C", score_pct: -50, late_now: 2 }];
  const names = (key, down) => sortLines(rows, key, down).map((r) => r.name).join("");
  assert.equal(names("score_pct", false), "CBa");
  assert.equal(names("score_pct", true), "BCa");
  assert.equal(names("late_now", true), "aBC"); // equal ones keep their order
  assert.equal(names("name", false), "aBC");
  assert.equal(rows[0].name, "B"); // the given list is left alone
});

test("a job is named by its key columns, or by its row", () => {
  assert.equal(jobKey({ row_key: "L1|Party A|", row_no: 9 }), "L1, Party A");
  assert.equal(jobKey({ row_key: "", row_no: 9 }), "row 9");
});

test("every state of a system has a name", () => {
  for (const s of ["juda", "setup_baaki", "login_gaya", "sheet_nahi_khuli", "layout_badla", "sirf_link"]) assert.ok(STATE_TEXT[s]);
});
