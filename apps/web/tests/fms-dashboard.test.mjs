// The FMS dashboard's words and its line of weekly scores. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { boardUrl, byName, change, countJobsUrl, crumbs, datesFault, doersOf, fillText, jobKey, leads, matchSum, matchText, minusText, pageUrl, placeOf, planText, sortLines, trendShape } from "../src/lib/fmsDashboard.ts";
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

test("a count of one stage also names its tab, because two tabs can have a stage of the same name", () => {
  assert.equal(countJobsUrl("open", 1, { system: "s1", stage: "Check", tab: "FMS 2" }), "/api/fms/jobs?what=open&weeks=1&system=s1&stage=Check&tab=FMS+2");
});

test("a status says where it leads, and stands out when no rule says it", () => {
  const to = (o) => leads({ text: "Done", n: 1, ...o });
  assert.equal(to({}), null); // the sheet has no Rules tab
  assert.deepEqual(to({ next: "2", closed: false }), { text: "stage 2", missing: false });
  assert.deepEqual(to({ next: "", closed: true }), { text: "closed", missing: false });
  assert.deepEqual(to({ next: "Dispatch", closed: false }), { text: "Dispatch", missing: false });
  assert.deepEqual(to({ next: null, closed: false }), { text: "no rule", missing: true });
  assert.deepEqual(to({ next: "", closed: false }), { text: "no next stage", missing: true });
});

test("the source of a Plan date in one line", () => {
  const plan = (o) => planText({ typed: false, from: [], days: null, off: "", ...o });
  assert.equal(planText(null), "");
  assert.equal(plan({ typed: true }), "The Plan date is typed by hand.");
  assert.equal(plan({}), "A formula makes the Plan date.");
  assert.equal(plan({ from: ["S1 Actual"], days: 1 }), "The Plan date is made from S1 Actual + 1 day.");
  assert.equal(plan({ from: ["Date", "S1 Status", "S1 Actual"], days: 15, off: "Sundays" }), "The Plan date is made from Date, S1 Status and S1 Actual + 15 days, Sundays skipped.");
});

test("what the doer fills in", () => {
  assert.equal(fillText({ plan: "D", actual: "E", status: "F" }), "Fill in Actual in column E and Status in column F.");
  assert.equal(fillText({ plan: "D", actual: "E", status: "" }), "Fill in Actual in column E.");
});

test("who does a stage: the people, and the sheet's own word for them when it is another", () => {
  const who = (o) => doersOf({ who: "", who_column: "", doers: [], more_doers: 0, ...o });
  assert.deepEqual(who({ who: "Asha", doers: ["asha "] }), { role: "", names: ["asha "], more: 0 });
  assert.deepEqual(who({ who: "Master", who_column: "Master Name", doers: ["Asha", "Ramesh"], more_doers: 3 }), { role: "Master", names: ["Asha", "Ramesh"], more: 3 });
  assert.deepEqual(who({ who: "PC" }), { role: "PC", names: [], more: 0 });
  assert.deepEqual(who({ who_column: "Doer Name" }), { role: "Named in the column Doer Name", names: [], more: 0 });
  assert.deepEqual(who({}), { role: "", names: [], more: 0 });
});

test("dates picked by hand go to the server instead of the weeks, also for the jobs behind a count", () => {
  const dates = { start: "2026-12-01", end: "2026-12-10" };
  assert.equal(boardUrl(dates, { dept: "d1" }), "/api/fms/dashboard?start=2026-12-01&end=2026-12-10&department=d1");
  assert.equal(countJobsUrl("pending", dates, { system: "s1", stage: "Check", doer: "Asha" }), "/api/fms/jobs?what=pending&start=2026-12-01&end=2026-12-10&system=s1&doer=Asha&stage=Check");
  assert.equal(change(-2, dates).text, "2.0 points worse than the 10 days before");
  assert.equal(change(0, { start: "2026-12-01", end: "2026-12-01" }).text, "Same as the day before");
});

test("dates that make no period say why", () => {
  const fault = (start, end) => datesFault(start, end, "2026-12-10");
  assert.equal(fault("2026-12-01", "2026-12-10"), "");
  assert.equal(fault("", "2026-12-10"), "Pick both dates.");
  assert.equal(fault("2026-12-09", "2026-12-08"), "The From date is after the To date.");
  assert.equal(fault("2026-12-01", "2026-12-11"), "The To date can't be after today.");
  assert.equal(fault("2025-12-10", "2026-12-10"), ""); // 366 days
  assert.equal(fault("2025-12-09", "2026-12-10"), "Pick at most 366 days.");
});

test("a doer's minus in words: pending costs full, delayed half", () => {
  const t = { planned: 8, late: 4, pending: 4, minus: 8, score_pct: -75 };
  assert.equal(minusText(t), "8 of 8 planned tasks cost score: 4 pending (a full minus each) and 4 delayed (half a minus each). The minus points of all systems together make the score, -75.00.");
  assert.equal(minusText({ planned: 6, late: 0, pending: 0, minus: 0, score_pct: 0 }), "All 6 planned tasks were done on time: no minus.");
  assert.equal(minusText({ planned: 0, late: 0, pending: 0, minus: 0, score_pct: null }), "No tasks were planned in this period, so there is no score.");
});

test("a doer is found by any part of the name", () => {
  const rows = [{ name: "Asha Rao" }, { name: "Ramesh" }];
  assert.deepEqual(byName(rows, " asha  r"), [rows[0]]);
  assert.deepEqual(byName(rows, ""), rows);
});

test("this month is asked for as the company counts it, also for the jobs behind a number", () => {
  assert.equal(boardUrl("month", { dept: "d1" }), "/api/fms/dashboard?weeks=0&department=d1");
  assert.equal(countJobsUrl("late", "month", {}), "/api/fms/jobs?what=late&weeks=0");
});

test("the check against the sheet's own score says in words how it came out", () => {
  assert.deepEqual(matchText(null), { tone: "muted", text: "Not compared yet" });
  assert.deepEqual(matchText({ state: "same" }), { tone: "ok", text: "Counts the same" });
  assert.deepEqual(matchText({ state: "none" }), { tone: "muted", text: "The sheet has no score tab of its own" });
  assert.deepEqual(matchText({ state: "differs" }), { tone: "warn", text: "Does not count the same" });
});

test("how many sheets agree, in one line", () => {
  const sum = (o) => matchSum({ same: 0, none: 0, waiting: 0, differs: [], ...o });
  assert.equal(sum({ same: 9, differs: [{}, {}], none: 1, waiting: 3 }), "9 of 11 sheets count the same as BSM AI. 1 has no score tab, 3 are not compared yet.");
  assert.equal(sum({ same: 1 }), "1 of 1 sheet counts the same as BSM AI.");
  assert.equal(sum({ waiting: 1 }), "1 is not compared yet.");
  assert.equal(sum({ none: 2 }), "2 have no score tab.");
});
