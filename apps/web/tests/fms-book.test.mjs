import assert from "node:assert/strict";
import test from "node:test";
import { bookNote, broken, facts, found, holds, links, sums, whatItIs } from "../src/lib/fmsBook.ts";

const col = (name, more = {}) => ({ col: "A", name, holds: "words", filled: 3, how: "Typed in", ...more });
const FMS = { tab: "FMS", is: "FMS, 2 stages", rows: 1060, header_row: 3, from: ["Master"], used_by: ["Report"], other_sheets: [], columns: [col("Lot"), col("Plan", { formula: "=[Lot]+1", how: "Worked out from Lot", errors: 2 })] };
const RATES = { tab: "Rates", is: "Rows from another Google Sheet", rows: 1, header_row: 1, from: [], used_by: [], other_sheets: ["the sheet of Rate List"], columns: [col("Party Rate")] };
const NOTES = { tab: "Notes", is: "Notes", rows: 2, header_row: 0, from: [], used_by: [], other_sheets: [], columns: [], lines: ["Send the photo", "Ask the fitter"] };
const EMPTY = { tab: "Sheet9", is: "Empty", rows: 0, header_row: 0, from: [], used_by: [], other_sheets: [], columns: [], lines: [] };

test("a tab in one line", () => {
  assert.equal(facts(FMS), "1,060 rows · 2 columns, 1 worked out by a formula");
  assert.equal(facts(RATES), "1 row · 1 column");
  assert.equal(facts(NOTES), "2 lines of text");
  assert.equal(facts(EMPTY), "");
});

test("a tab whose name says it all", () => {
  assert.equal(whatItIs({ ...NOTES, tab: "NOTES " }), "");
  assert.equal(whatItIs(FMS), "FMS, 2 stages");
});

test("where a tab's data comes from and goes to", () => {
  assert.deepEqual(links(FMS), ["Takes data from Master", "Used by Report"]);
  assert.deepEqual(links(RATES), ["Takes data from the sheet of Rate List"]);
  assert.deepEqual(links(EMPTY), []);
});

test("what a column holds, with its repeated words", () => {
  assert.equal(holds(col("Status", { values: ["Done (45)", "Hold (15)"], filled: 60 })), "words, 60 filled: Done (45), Hold (15)");
  assert.equal(holds(col("Remarks", { holds: "", filled: 0, how: "Nothing in it yet" })), "");
  assert.equal(holds(col("Plan", { holds: "", filled: 0, formula: "=[Lot]+1" })), "empty");
});

test("broken cells are counted", () => {
  assert.equal(broken(FMS), 2);
  assert.equal(broken(NOTES), 0);
});

test("the search looks at tabs, headings, words, formulas and lines", () => {
  const tabs = [FMS, RATES, NOTES, EMPTY];
  assert.deepEqual(found(tabs, "").map((f) => f.tab.tab), ["FMS", "Rates", "Notes", "Sheet9"]);
  assert.deepEqual(found(tabs, "party").map((f) => [f.tab.tab, f.columns.length]), [["Rates", 1]]);
  assert.deepEqual(found(tabs, "photo").map((f) => f.tab.tab), ["Notes"]);
  assert.deepEqual(found(tabs, "fms")[0].columns.length, 2); // the tab itself fits: all its columns
  assert.deepEqual(found(tabs, "zebra"), []);
});

test("the sums above the list", () => {
  assert.equal(sums([FMS, RATES, NOTES, EMPTY]), "4 tabs, 1,063 rows, 3 columns, 1 with a formula");
});

test("when a sheet was read", () => {
  assert.equal(bookNote({ at: null, error: "", tabs: [] }), "Not read yet. BSM AI reads a few sheets every 15 minutes, each once a day.");
  assert.equal(bookNote({ at: 1, error: "", tabs: [FMS] }), "");
});
