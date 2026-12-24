import assert from "node:assert/strict";
import { test } from "node:test";
import { firstTicks, foundNote, lookNote, lostNote, notFound, partNote, signInNote, uncountedNote, unreadNote } from "../src/lib/fmsSetup.ts";

test("a sheet that did not open is not called a sheet without stages", () => {
  assert.equal(notFound({ error: "The sheet did not open. ...", opened: false }).short, "sheet won't open");
  assert.equal(notFound({ error: "No stage blocks found: ...", opened: true }).short, "no stages found");
  assert.equal(notFound({ error: "old answer" }).short, "no stages found"); // saved before "opened" was kept
  assert.equal(notFound({ stages: [] }), null);
  assert.equal(notFound(null), null);
});

test("the form says where the stages were found", () => {
  assert.equal(foundNote(["Orders"], 3, true), "Found in tab \"Orders\" (looked in all 3 tabs).");
  assert.equal(foundNote(["Orders"], 1, true), "Found in tab \"Orders\" (the only tab).");
  assert.equal(foundNote(["Orders"], 2, false), "Read tab \"Orders\".");
  assert.equal(foundNote(["Joining", "Shortlisting"], 9, true), "2 tabs have stages (looked in all 9 tabs). The ticked ones count together as one system.");
  assert.equal(foundNote(["Joining", "Shortlisting"], 9, false), "2 tabs have stages. The ticked ones count together as one system.");
});

const part = (tab, more = {}) => ({ tab, stages: [{}, {}], jobs: 20, unparsed: 0, unread: [], left_out: [], from: "2026-12-01", to: "2026-12-24", pick: true, note: "", ...more });

test("each tab with stages says what is in it", () => {
  assert.equal(partNote(part("Joining")), "2 stages, 20 jobs, planned 1 Dec 2026 to 24 Dec 2026");
  assert.equal(partNote(part("Joining", { stages: [{}], jobs: 1, to: "2026-12-01" })), "1 stage, 1 job, planned 1 Dec 2026");
  assert.equal(partNote(part("Joining", { jobs: 0, from: null, to: null })), "2 stages, 0 jobs");
  assert.equal(partNote(part("Data Feeder", { jobs: null, from: null, to: null })), "2 stages"); // not read in full
});

test("the first ticks: what BSM AI would count, and what counted until now", () => {
  const parts = [part("Joining"), part("Shortlisting", { pick: false }), part("Data Feeder", { pick: false, jobs: null })];
  assert.deepEqual(firstTicks(parts), ["Joining"]);
  assert.deepEqual(firstTicks(parts, ["Shortlisting"]), ["Joining", "Shortlisting"]);
  assert.deepEqual(firstTicks(parts, ["Data Feeder"]), ["Joining"]); // the score tab is never ticked by itself
});

test("a tab that counted until now does not drop out without a word", () => {
  assert.equal(lostNote(["Joining"], ["Joining", "Shortlisting"]), "");
  assert.equal(lostNote(["Joining", "Data Feeder"], ["Joining"]), "Counted until now, but not ticked: Data Feeder.");
});

test("a connected system names the tabs it does not count yet", () => {
  assert.equal(uncountedNote([]), "");
  assert.equal(uncountedNote(["Shortlisting"]), "1 more tab of this sheet has stages and is not counted: Shortlisting.");
  assert.equal(uncountedNote(["Shortlisting", "Selection"]), "2 more tabs of this sheet have stages and are not counted: Shortlisting, Selection.");
});

test("cells that are not dates are named", () => {
  assert.equal(unreadNote([{ cell: "C2", text: "#N/A" }, { cell: "B3", text: "Not needed" }]),
    "Not dates, for example: C2 \"#N/A\", B3 \"Not needed\".");
  assert.equal(unreadNote([]), "");
  assert.equal(unreadNote(undefined), "");
});

test("a lost Google login is not a sheet that won't open", () => {
  assert.equal(notFound({ error: "The sheet did not open. ...", opened: false, login: true }).short, "sign in again");
});

test("it says whose Google login the sheets wait for", () => {
  assert.equal(signInNote({ name: "Ravi Kumar", me: true, sheets: 12, back: false }),
    "12 sheets are waiting for your Google login. Sign in once and BSM AI reads them again by itself.");
  assert.equal(signInNote({ name: "Ravi Kumar", me: true, sheets: 1, back: false }),
    "1 sheet is waiting for your Google login. Sign in once and BSM AI reads it again by itself.");
  assert.equal(signInNote({ name: "Ravi Kumar", me: false, sheets: 3, back: false }),
    "3 sheets are waiting for the Google login of Ravi Kumar. They need to sign in to BSM AI again, then it reads them again by itself.");
  assert.equal(signInNote({ name: "", me: false, sheets: 1, back: false }),
    "1 sheet is waiting for the Google login of the person who connected it. They need to sign in to BSM AI again, then it reads it again by itself.");
  assert.equal(signInNote({ name: "Ravi Kumar", me: true, sheets: 12, back: true }), "BSM AI is reading 12 sheets again with your Google login.");
});

test("the systems list says why a system is not connected yet, not only that it needs a look", () => {
  assert.deepEqual(lookNote(3, []), { found: "3 stages found · ready to connect", why: [] });
  assert.deepEqual(lookNote(5, [], 2), { found: "5 stages found in 2 tabs · ready to connect", why: [] });
  assert.deepEqual(lookNote(1, ["no job with a date was found in it"]),
    { found: "1 stage found", why: ["No job with a date was found in it"] });
  assert.deepEqual(lookNote(6, ["27 Plan / Actual cells are not dates", "stages are also in the tab Old"]),
    { found: "6 stages found", why: ["27 Plan / Actual cells are not dates", "Stages are also in the tab Old"] });
});

test("many reasons do not fill the list: two are shown, the rest are counted", () => {
  const { why } = lookNote(11, ["S1 has no Actual column", "S2 has no Actual column", "S3 has no Actual column", "S4 has no Actual column"]);
  assert.deepEqual(why, ["S1 has no Actual column", "S2 has no Actual column", "and 2 more"]);
  assert.deepEqual(lookNote(4, ["a", "b", "c"]).why, ["A", "B", "C"]); // "and 1 more" would take the same room as the reason
});
