// The app's colours: one light palette that everyone can read. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const ROOT = path.join(import.meta.dirname, "..");
const CSS = fs.readFileSync(path.join(ROOT, "src/app/globals.css"), "utf8");

function tokens() {
  const block = CSS.match(/:root\s*\{([^}]*)\}/)[1];
  return Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)].map((m) => [m[1], m[2].toLowerCase()]));
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio of two colours, 1 to 21. */
function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const reads = (fg, bg, t) => assert.ok(contrast(fg, bg) >= 4.5, `${t}: ${fg} on ${bg} is ${contrast(fg, bg).toFixed(2)}:1, needs 4.5:1`);

function sourceFiles(dir = path.join(ROOT, "src")) {
  return fs.readdirSync(dir, { recursive: true })
    .filter((f) => /\.(tsx?|css)$/.test(f))
    .map((f) => path.join(dir, f));
}

test("one light palette", () => {
  assert.ok(!CSS.includes("data-theme"), "globals.css still has a data-theme block");
  assert.equal(CSS.match(/:root[^{]*\{/g).length, 1);
  assert.equal(tokens().surface, "#ffffff");
});

test("text reads on surface and paper", () => {
  const t = tokens();
  for (const name of ["ink", "ink-2", "ink-3", "accent"]) {
    reads(t[name], t.surface, `${name} on surface`);
    reads(t[name], t.paper, `${name} on paper`);
  }
});

test("status reads on its soft colour and on white", () => {
  const t = tokens();
  for (const name of ["ok", "attn", "bad"]) {
    reads(t[name], t[`${name}-soft`], `${name} on ${name}-soft`);
    reads(t[name], t.surface, `${name} on surface`);
  }
});

test("white text reads on the accent", () => {
  reads("#ffffff", tokens().accent, "white on accent");
});

test("no indigo left", () => {
  const left = sourceFiles().filter((f) => fs.readFileSync(f, "utf8").includes("indigo")).map((f) => path.relative(ROOT, f));
  assert.deepEqual(left, []);
});

const DARK = [
  "HomeScene", "bsm-glow", "bsm-ship", "bg-night", "text-night", "--night", "text-white/", "bg-white/", "border-white/",
  "bg-black/60", "#04060c", "rgba(0,0,0,0.5)", "rgba(0, 0, 0, 0.5)", "rgba(29,95,214", "#7ea6f2", "#1d5fd6",
];

test("no dark leftovers", () => {
  const left = [];
  for (const f of sourceFiles()) {
    const text = fs.readFileSync(f, "utf8");
    for (const p of DARK) if (text.includes(p)) left.push(`${path.relative(ROOT, f)}: ${p}`);
  }
  assert.deepEqual(left, []);
});

test("other screens are light", () => {
  const checks = [
    ["../desktop/start.html", ["color-scheme: dark", "#15161a", "#0b0d12", "#13161d", "#f0c040"]],
    ["../chrome_extension/panel.html", ["color-scheme: dark", "#15161a", "#0b0d12", "#13161d", "#f0c040"]],
    ["src/app/icon.svg", ["#1d5fd6", "#6fa2ff"]],
  ];
  const left = [];
  for (const [file, patterns] of checks) {
    const text = fs.readFileSync(path.join(ROOT, file), "utf8").toLowerCase();
    for (const p of patterns) if (text.includes(p)) left.push(`${file}: ${p}`);
  }
  assert.deepEqual(left, []);
});

// Tailwind's fixed palette (red-300, blue-500, ...) ignores the tokens and was picked for the old dark look.
const PALETTE = /\b(?:text|bg|border|ring|outline|fill|stroke|from|via|to|divide|placeholder|decoration|accent|caret|shadow)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b/g;

test("colours come from the tokens, not Tailwind's palette", () => {
  const left = [];
  for (const f of sourceFiles()) {
    for (const m of fs.readFileSync(f, "utf8").matchAll(PALETTE)) left.push(`${path.relative(ROOT, f)}: ${m[0]}`);
  }
  assert.deepEqual(left, []);
});
