// Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { closeNote, phoneLabel, waLink } from "../src/lib/followUp.ts";

test("a WhatsApp link carries the whole message", () => {
  const url = new URL(waLink("919876543210", "Hello A & B,\n1. Order FMS #5: 50% + more"));
  assert.equal(url.origin + url.pathname, "https://wa.me/919876543210");
  assert.equal(url.searchParams.get("text"), "Hello A & B,\n1. Order FMS #5: 50% + more");
  assert.equal(new URL(waLink("", "Report")).pathname, "/"); // no number: WhatsApp asks whom to send it to
});

test("phone numbers read easily", () => {
  assert.equal(phoneLabel("919876543210"), "98765 43210");
  assert.equal(phoneLabel("4915112345678"), "+4915112345678");
  assert.equal(phoneLabel(""), "");
});

test("the score at week close is shown with what it is now", () => {
  assert.equal(closeNote(null, -10), "");
  assert.equal(closeNote({ score_pct: -62.5 }, -50), "At week close -62.50, now -50.00");
  assert.equal(closeNote({ score_pct: -62.5 }, -62.5), "At week close -62.50, unchanged");
  assert.equal(closeNote({ score_pct: -62.5 }, null), "At week close -62.50, these jobs are no longer in the sheet");
  assert.equal(closeNote({ score_pct: -62.5 }, null, false), "At week close -62.50 (live scores go back 8 weeks)");
  assert.equal(closeNote({ score_pct: -62.5, from: "2026-12-14" }, -50), "At week close (week from 14 Dec) -62.50, now -50.00");
});
