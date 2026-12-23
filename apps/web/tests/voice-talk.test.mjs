// The rules of voice mode: what is read aloud, what is said while waiting, and when talking stops the voice. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { approvalLine, Interrupt, isEcho, languageOf, spokenPart, speakable, waitingLine } from "../src/lib/voiceTalk.ts";

test("only the part above the --- line is read aloud", () => {
  const md = "42 PO **pending** hain. Sabse purana 12 din ka hai.\n\n---\n\n| PO | Days |\n|---|---|\n| 101 | 12 |\n\nBaaki note.";
  assert.equal(spokenPart(md), "42 PO pending hain. Sabse purana 12 din ka hai.");
});

test("a table's own |---| line is not the cut, and tables are never read", () => {
  assert.equal(spokenPart("Do party hain.\n\n| Party | Rs |\n|---|---|\n| A | 5 |"), "Do party hain. Baaki details screen par hain.");
});

test("a model that forgets the line still gives a short spoken answer", () => {
  const long = Array.from({ length: 12 }, (_, i) => `Ye vakya number ${i + 1} hai.`).join(" ");
  const said = spokenPart(long);
  assert.ok(said.startsWith("Ye vakya number 1 hai. Ye vakya number 2 hai. Ye vakya number 3 hai."));
  assert.ok(!said.includes("number 4"));
  assert.match(said, /screen/i);
});

test("list lines are left on the screen when there is a sentence before them", () => {
  assert.equal(spokenPart("Teen kaam baaki hain.\n\n- PO banana\n- Rate lena\n1. Call karna"), "Teen kaam baaki hain. Baaki details screen par hain.");
});

test("a line that only introduces a table is not read", () => {
  assert.equal(spokenPart("74 tasks pending hain.\n\nDoer-wise:\n\n| Doer | Tasks |\n|---|---|\n| A | 9 |"), "74 tasks pending hain. Baaki details screen par hain.");
  assert.match(spokenPart("Doer-wise:\n\n| Doer |\n|---|\n| A |"), /screen/i);
});

test("a list or a table alone still says something", () => {
  assert.match(spokenPart("- PO banana\n- Rate lena"), /PO banana/);
  assert.match(spokenPart("| A | B |\n|---|---|\n| 1 | 2 |"), /screen/i);
  assert.equal(spokenPart(""), "");
});

test("one endless sentence is cut", () => {
  assert.ok(spokenPart("shabd ".repeat(400)).length < 700);
});

test("speakable drops markdown", () => {
  assert.equal(speakable("## Hi **you** [link](http://x.y) `a`"), "Hi you link a");
});

test("the language of the question picks the waiting line", () => {
  assert.equal(languageOf("कितने PO बाकी हैं?"), "hi");
  assert.equal(languageOf("kitne PO pending hain"), "hinglish");
  assert.equal(languageOf("How many POs are pending?"), "en");
  assert.equal(waitingLine("en", 0), "One second, I'm checking.");
  assert.equal(waitingLine("hinglish", 0), "Ek second, dekh raha hoon.");
  assert.notEqual(waitingLine("hinglish", 1), waitingLine("hinglish", 0));
  assert.match(waitingLine("hi", 0), /[ऀ-ॿ]/);
  for (const l of ["en", "hinglish", "hi"]) assert.ok(approvalLine(l));
});

/** Feeds 50 ms steps; returns the time (ms) at which the voice was interrupted, or null. */
function play(levels) {
  const it = new Interrupt();
  for (let i = 0; i < levels.length; i++) if (it.hear(levels[i], 50)) return (i + 1) * 50;
  return null;
}
const steps = (ms, level) => Array(ms / 50).fill(level);

test("quiet and steady echo never interrupt", () => {
  assert.equal(play(steps(10_000, 0.005)), null);
  assert.equal(play(steps(10_000, 0.05)), null); // loud speakers from the first moment
});

test("a cough does not interrupt, half a second of speech does", () => {
  assert.equal(play([...steps(1000, 0.005), ...steps(250, 0.3), ...steps(2000, 0.005)]), null);
  const at = play([...steps(1000, 0.005), ...steps(1000, 0.15)]);
  assert.ok(at >= 1400 && at <= 1600, `interrupted at ${at}`);
});

test("speech with short gaps between words still interrupts, also over echo", () => {
  const words = Array.from({ length: 6 }, () => [...steps(200, 0.2), ...steps(50, 0.01)]).flat();
  assert.ok(play([...steps(1000, 0.005), ...words]) !== null);
  assert.ok(play([...steps(1000, 0.05), ...steps(1000, 0.25)]) !== null);
});

test("speaking() is true from the first loud moment until it dies down", () => {
  const it = new Interrupt();
  for (let i = 0; i < 20; i++) it.hear(0.005, 50);
  assert.equal(it.speaking, false);
  it.hear(0.2, 50);
  assert.equal(it.speaking, true);
  for (let i = 0; i < 4; i++) it.hear(0.005, 50);
  assert.equal(it.speaking, false);
});

test("the answer's own words are echo, a new question is not", () => {
  const said = "42 PO pending hain. Sabse purana 12 din ka hai.";
  assert.equal(isEcho("PO pending hain sabse purana", said), true);
  assert.equal(isEcho("पीओ पेंडिंग हैं सबसे पुराना", said), true); // the same sound written in Hindi letters
  assert.equal(isEcho("pending PO kitne din ke hain", said), false);
  assert.equal(isEcho("ruko", said), false);
  assert.equal(isEcho("haan", said), false);
  assert.equal(isEcho("", said), false);
});
