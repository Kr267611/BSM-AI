// Other sites must not show BSM AI inside a frame (clickjacking); only the BSM AI side panel may. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import config from "../next.config.ts";
import { EXTENSION_ORIGIN } from "../src/lib/extension.ts";

async function headersFor(path) {
  const rules = await config.headers();
  const out = {};
  for (const r of rules) {
    const re = new RegExp("^" + r.source.replace("/:path*", "(/.*)?") + "$");
    if (re.test(path)) for (const h of r.headers) out[h.key.toLowerCase()] = h.value;
  }
  return out;
}

test("every page says only this site and the BSM AI extension may frame it", async () => {
  for (const path of ["/", "/access", "/login", "/chat/abc"]) {
    const csp = (await headersFor(path))["content-security-policy"] ?? "";
    const ancestors = csp.split(";").map((d) => d.trim()).find((d) => d.startsWith("frame-ancestors"));
    assert.equal(ancestors, `frame-ancestors 'self' ${EXTENSION_ORIGIN}`, path);
  }
});
