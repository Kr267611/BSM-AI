// The /link page pairs an app to the signed-in person (PKCE: the app keeps the verifier). The desktop app waits on
// 127.0.0.1; the Android app takes the code back through an intent that Chrome hands only to its package.
// Pure: no imports, so `npm test` can run it (tests/link.test.mjs).

export type LinkApp = "pc" | "phone";
export type LinkRequest = { app: LinkApp; port: number; challenge: string; pc: string; valid: boolean };

export const PHONE_PACKAGE = "com.bsmai.phone";

export function readLink(params: URLSearchParams): LinkRequest {
  const app: LinkApp = params.get("app") === "phone" ? "phone" : "pc";
  const portText = params.get("port") ?? "";
  const port = /^\d{4,5}$/.test(portText) ? Number(portText) : 0;
  const challenge = params.get("challenge") ?? "";
  const pc = (params.get("pc") ?? "").trim();
  const portOk = app === "phone" || (port >= 1024 && port <= 65535);
  const valid = portOk && /^[A-Za-z0-9_-]{43}$/.test(challenge) && pc.length > 0 && pc.length <= 60;
  return { app, port, challenge, pc, valid };
}

/** Where the page sends the one-time code (or cancel=1). */
export function returnUrl(app: LinkApp, port: number, query: string): string {
  return app === "phone"
    ? `intent://linked?${query}#Intent;scheme=bsmai;package=${PHONE_PACKAGE};end`
    : `http://127.0.0.1:${port}/done?${query}`;
}
