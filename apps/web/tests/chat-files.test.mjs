// Photos and files added to a question: what is allowed and when it can be sent. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { fileProblem, fitSize, holdFiles, isPhoto, jpgName, MAX_FILES, pastedFiles } from "../src/lib/chatFiles.ts";

const file = (name, type = "", size = 1000) => ({ name, type, size });

test("photos, PDFs, Excel and CSV are taken; the rest says what to do", () => {
  for (const f of [file("a.jpg", "image/jpeg"), file("b.PDF", "application/pdf"), file("c.xlsx"), file("d.xls"), file("e.csv", "text/csv"), file("f.xlsm")])
    assert.equal(fileProblem(f, 0), null, f.name);
  assert.match(fileProblem(file("letter.docx"), 0), /Word.*PDF/);
  assert.match(fileProblem(file("x.zip"), 0), /photo.*PDF.*Excel/);
  assert.match(fileProblem(file("big.pdf", "application/pdf", 11 * 1024 * 1024), 0), /10 MB/);
  assert.equal(fileProblem(file("big.jpg", "image/jpeg", 18 * 1024 * 1024), 0), null); // made smaller before it is sent
  assert.match(fileProblem(file("a.jpg", "image/jpeg"), MAX_FILES), /5 files/);
  assert.match(fileProblem(file("empty.pdf", "application/pdf", 0), 0), /empty/);
});

test("a phone's file without a type is still known by its name", () => {
  assert.equal(isPhoto(file("IMG_1.JPG")), true);
  assert.equal(isPhoto(file("bill.pdf", "application/pdf")), false);
  assert.equal(jpgName("IMG.1.png"), "IMG.1.jpg");
  assert.equal(jpgName("photo"), "photo.jpg");
});

test("big photos are made smaller, small ones are left alone", () => {
  assert.deepEqual(fitSize(4000, 3000, 2000), [2000, 1500]);
  assert.deepEqual(fitSize(1000, 3000, 2000), [667, 2000]);
  assert.deepEqual(fitSize(800, 600, 2000), [800, 600]);
  assert.deepEqual(fitSize(1, 90000, 2000), [1, 2000]);
});

test("the question waits until its files are ready and a Claude model can read them", () => {
  const models = [{ id: "g", label: "GPT-OSS", provider: "groq" }, { id: "c", label: "Claude Opus 5.6", provider: "anthropic" }];
  const ready = { state: "ready" };
  assert.deepEqual(holdFiles([], "g", models), { hold: false, note: "" });
  assert.deepEqual(holdFiles([ready], "auto", models), { hold: false, note: "" });
  assert.deepEqual(holdFiles([ready], "c", models), { hold: false, note: "" });
  assert.deepEqual(holdFiles([ready, { state: "adding" }], "auto", models), { hold: true, note: "" });
  assert.match(holdFiles([ready], "g", models).note, /GPT-OSS can't open.*Auto or a Claude model/);
  assert.equal(holdFiles([ready], "g", models).hold, true);
  assert.match(holdFiles([ready, { state: "failed" }], "auto", models).note, /Remove/);
});

test("copying cells from Excel pastes the text, not a picture of them", () => {
  const png = file("image.png", "image/png");
  assert.deepEqual(pastedFiles({ files: [png], getData: () => "" }), [png]);
  assert.deepEqual(pastedFiles({ files: [png], getData: (t) => (t === "text/plain" ? "12\t13" : "") }), []);
});
