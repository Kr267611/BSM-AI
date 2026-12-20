// The chat inside the BSM AI Chrome extension's side panel (opened as /?panel=1 in a frame).
// The panel tells the chat which tab is open beside it, so "is page pe kya hai" can mean that tab.
// Its "Connect this Chrome" button asks the chat for a key, which the chat hands to the BSM AI extension only.
import { useSyncExternalStore } from "react";
import { post } from "./api";
import { EXTENSION_ORIGIN, deviceName, isPairRequest, pairError } from "./extension";

const KEY = "bsm:panel";

export type PanelTab = { id: number; url: string; title: string };

let tab: PanelTab | null = null;
let listening = false;
let pairing = false; // one key at a time, however often the button is clicked

/** True inside the extension's side panel: opened with ?panel=1 (remembered for this frame) and framed. */
export function isPanel(): boolean {
  if (typeof window === "undefined" || window.parent === window) return false;
  if (new URLSearchParams(window.location.search).get("panel") === "1") sessionStorage.setItem(KEY, "1");
  return sessionStorage.getItem(KEY) === "1";
}

const never = () => () => {};

/** isPanel() for components: false while the page is drawn on the server, the real answer after. */
export function usePanel(): boolean {
  return useSyncExternalStore(never, isPanel, () => false);
}

/** Makes a Chrome key for the signed-in person and posts it, or why it failed, to the BSM AI extension only. */
async function answerPair() {
  if (pairing) return;
  pairing = true;
  const platform = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData?.platform;
  let answer: { type: "bsm-key"; key?: string; error?: string };
  try {
    const device = await post<{ key: string }>("/api/chrome/devices", { name: deviceName(platform) });
    answer = { type: "bsm-key", key: device.key };
  } catch (err) {
    answer = { type: "bsm-key", error: pairError(err) };
  } finally {
    pairing = false;
  }
  window.parent.postMessage(answer, EXTENSION_ORIGIN); // the browser drops it unless the parent is that extension
}

/**
 * Listens for the panel's "bsm-tab" messages, then says it is ready so the panel sends the open tab.
 * Only the parent frame, and only a chrome-extension:// page, may set the tab: another site that frames
 * BSM AI cannot feed it one. Only the BSM AI extension itself may ask for a key ("bsm-pair").
 */
export function listenForPanelTab() {
  if (listening || !isPanel()) return;
  listening = true;
  window.addEventListener("message", (e) => {
    if (isPairRequest(e.source === window.parent, e.origin, e.data)) return void answerPair();
    if (e.source !== window.parent || !e.origin.startsWith("chrome-extension://") || e.data?.type !== "bsm-tab") return;
    const t = e.data.tab;
    tab = t && typeof t.id === "number" && typeof t.url === "string"
      ? { id: t.id, url: t.url.slice(0, 500), title: String(t.title ?? "").slice(0, 300) }
      : null; // null: a browser, bank, payment or account page, which BSM AI must not know about
  });
  window.parent.postMessage({ type: "bsm-ready" }, "*");
}

/** The tab open beside the panel, or null (not in the panel, or a page BSM AI must not see). */
export function panelTab(): PanelTab | null {
  return isPanel() ? tab : null;
}
