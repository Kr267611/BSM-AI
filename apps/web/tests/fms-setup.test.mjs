import assert from "node:assert/strict";
import { test } from "node:test";
import { foundNote, notFound, unreadNote } from "../src/lib/fmsSetup.ts";

test("a sheet that did not open is not called a sheet without stages", () => {
  assert.equal(notFound({ error: "The sheet did not open. ...", opened: false }).short, "sheet won't open");
  assert.equal(notFound({ error: "No stage blocks found: ...", opened: true }).short, "no stages found");
  assert.equal(notFound({ error: "old answer" }).short, "no stages found"); // saved before "opened" was kept
  assert.equal(notFound({ stages: [] }), null);
  assert.equal(notFound(null), null);
});

test("the form says where the stages were found, which other tabs have some, and which stage was left out", () => {
  assert.deepEqual(foundNote({ tab: "Orders", tabs: ["How to use", "Orders", "Rules"], also: [], left_out: [] }, true),
    ["Found in tab \"Orders\" (looked in all 3 tabs)."]);
  assert.deepEqual(foundNote({ tab: "Orders", tabs: ["Orders", "Old"], also: ["Old"], left_out: ["S2 - Dispatch"] }, true), [
    "Found in tab \"Orders\" (looked in all 2 tabs).",
    "Stages are also in: Old.",
    "Left out, because it has no Actual column: S2 - Dispatch.",
  ]);
  assert.deepEqual(foundNote({ tab: "Orders", tabs: ["Orders", "Old"], also: [], left_out: [] }, false), ["Read tab \"Orders\"."]);
});

test("cells that are not dates are named", () => {
  assert.equal(unreadNote([{ cell: "C2", text: "#N/A" }, { cell: "B3", text: "Not needed" }]),
    "Not dates, for example: C2 \"#N/A\", B3 \"Not needed\".");
  assert.equal(unreadNote([]), "");
  assert.equal(unreadNote(undefined), "");
});
