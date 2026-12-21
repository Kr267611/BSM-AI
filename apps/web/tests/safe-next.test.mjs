// After sign-in the login page sends people on only to a page of BSM AI, never to another site. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { safeNext } from "../src/lib/safe-next.ts";

const BASE = "https://bsm-ai-rho.vercel.app/login";

test("pages of the app are kept", () => {
  for (const p of ["/", "/models", "/access?tab=people", "/chat#top"]) assert.equal(safeNext(p), p);
});

test("anything that could reach another site goes home", () => {
  for (const p of [null, "", "models", "https://evil.example", "//evil.example", "/\\evil.example",
    "/\t/evil.example", "/\n/evil.example", "/\r/evil.example", "\t//evil.example", "/ /evil.example",
    "/x\u0000y", "/x\u007fy"]) {
    assert.equal(safeNext(p), "/", JSON.stringify(p));
  }
});

test("whatever passes stays on this site in a real browser parser", () => {
  for (const p of ["/\t/evil.example", "/\n/evil.example", "/%09/evil.example", "/%2F/evil.example"]) {
    assert.equal(new URL(safeNext(p), BASE).host, "bsm-ai-rho.vercel.app", JSON.stringify(p));
  }
});
