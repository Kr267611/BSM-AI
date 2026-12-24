// The FMS dashboard's words and its line of weekly scores. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { boardUrl, change, countJobsUrl, jobKey, trendShape } from "../src/lib/fmsDashboard.ts";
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

test("addresses carry the filters", () => {
  assert.equal(boardUrl(4, ""), "/api/fms/dashboard?weeks=4");
  assert.equal(boardUrl(1, "d 1"), "/api/fms/dashboard?weeks=1&department=d+1");
  assert.equal(countJobsUrl("late_old", ""), "/api/fms/jobs?what=late_old");
  assert.equal(countJobsUrl("late", "d1"), "/api/fms/jobs?what=late&department=d1");
});

test("a job is named by its key columns, or by its row", () => {
  assert.equal(jobKey({ row_key: "L1|Party A|", row_no: 9 }), "L1, Party A");
  assert.equal(jobKey({ row_key: "", row_no: 9 }), "row 9");
});

test("every state of a system has a name", () => {
  for (const s of ["juda", "setup_baaki", "login_gaya", "sheet_nahi_khuli", "layout_badla", "sirf_link"]) assert.ok(STATE_TEXT[s]);
});
