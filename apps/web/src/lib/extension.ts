// The BSM AI Chrome extension, as the chat in its side panel sees it.
// Its ID is fixed by the public `key` in apps/chrome_extension/manifest.json (a test checks they match), so the
// chat can hand a Chrome key to this extension only, never to another extension or a site that frames BSM AI.

export const EXTENSION_ID = "oagfbncmihdlcaafmlibdjljbfcoaaej";
export const EXTENSION_ORIGIN = `chrome-extension://${EXTENSION_ID}`;

/** "Connect this Chrome" from the panel: the parent frame, exactly the BSM AI extension, asking for a key. */
export function isPairRequest(fromParent: boolean, origin: string, data: unknown): boolean {
  return fromParent && origin === EXTENSION_ORIGIN && typeof data === "object" && data !== null
    && (data as { type?: unknown }).type === "bsm-pair";
}

/** The side panel telling the chat which tab is open: the parent frame, exactly the BSM AI extension. */
export function isTabMessage(fromParent: boolean, origin: string, data: unknown): boolean {
  return fromParent && origin === EXTENSION_ORIGIN && typeof data === "object" && data !== null
    && (data as { type?: unknown }).type === "bsm-tab";
}

/** The name of the new key on the Connectors page, such as "Chrome on Windows". */
export function deviceName(platform: string | undefined): string {
  const os = String(platform ?? "").trim().slice(0, 40);
  return os ? `Chrome on ${os}` : "Chrome";
}

export const PAIR_SIGN_IN = "The chat could not make a key. Sign in with Google in the chat below, then try again.";

/** Why "Connect this Chrome" failed, in words: the server's reason, or a sign-in hint for a bare status code. */
export function pairError(err: unknown): string {
  const text = err instanceof Error ? err.message.trim() : "";
  return !text || /^\d+$/.test(text) ? PAIR_SIGN_IN : text.slice(0, 200);
}
