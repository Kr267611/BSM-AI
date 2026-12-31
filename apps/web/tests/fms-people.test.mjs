import assert from "node:assert/strict";
import { test } from "node:test";
import { employeeLabel, inTwo, listNote, places, why } from "../src/lib/fmsPeople.ts";

const e = { code: "7", name: "ASHA MOHAN DESAI", team: "ACCOUNT", designation: "ASSISTANT" };
const open = (kind, more = {}) => ({ names: ["Asha"], kind, code: "", jobs: 1200, places: [{ department_id: "d1", department: "Account", doer: "Asha", jobs: 1200 }], options: [e], ...more });

test("names of a person are asked, roles and shared cells stand apart", () => {
  const all = [open("person"), open("gone"), open("role"), open("several")];
  assert.deepEqual([inTwo(all).ask, inTwo(all).rest].map((l) => l.map((o) => o.kind)), [["person", "gone"], ["role", "several"]]);
});

test("each open name says where it stands and what is not clear", () => {
  assert.equal(places(open("person", { places: [{ department: "MIS" }, { department: "Account" }, { department: "MIS" }] })), "MIS, Account · 1,200 jobs");
  assert.equal(places(open("person", { jobs: 1 })), "Account · 1 job");
  assert.equal(why(open("person")), "");
  assert.equal(why(open("person", { options: [] })), "Nobody in the list has this name.");
  assert.equal(why(open("gone", { code: "9" })), "The employee ID 9 is no longer in the list.");
  assert.equal(why(open("role")), "A role, not a person.");
  assert.equal(why(open("several")), "More than one person in one cell.");
});

test("an employee and the state of the list in words", () => {
  assert.equal(employeeLabel(e), "ASHA MOHAN DESAI · ACCOUNT · ASSISTANT (7)");
  assert.equal(employeeLabel({ ...e, team: "", designation: "" }), "ASHA MOHAN DESAI (7)");
  assert.equal(listNote({ doers: 193, tied: 65 }), "65 of 193 doers are known employees.");
  assert.equal(listNote({ doers: 0, tied: 0 }), "");
});
