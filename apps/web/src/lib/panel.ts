// The chat inside the BSM AI Chrome extension's side panel (opened as /?panel=1 in a frame).
// The panel tells the chat which tab is open beside it, so "is page pe kya hai" can mean that tab.
import { useSyncExternalStore } from "react";

const KEY = "bsm:panel";

export type PanelTab = { id: number; url: string; title: string };

let tab: PanelTab | null = null;
let listening = false;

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

/**
 * Listens for the panel's "bsm-tab" messages, then says it is ready so the panel sends the open tab.
 * Only the parent frame, and only a chrome-extension:// page, may set the tab: another site that frames
 * BSM AI cannot feed it one.
 */
export function listenForPanelTab() {
  if (listening || !isPanel()) return;
  listening = true;
  window.addEventListener("message", (e) => {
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
