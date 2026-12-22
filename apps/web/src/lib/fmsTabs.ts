// The FMS panel's tabs and who sees each. Pure, so tests/fms-tabs.test.mjs can run it without a browser.

export type FmsTab = { id: "systems" | "score" | "weak" | "ask" | "check"; label: string };

const TABS: FmsTab[] = [
  { id: "systems", label: "Systems" },
  { id: "score", label: "Score" },
  { id: "weak", label: "Weak spots" },
  { id: "ask", label: "Ask FMS" },
  { id: "check", label: "Accuracy check" },
];

/** Ask FMS is a chat, so it needs the Chat module; the accuracy check is company-wide work (every department, edit). */
export function fmsTabs(who: { chat: boolean; companyWide: boolean }): FmsTab[] {
  return TABS.filter((t) => (t.id !== "ask" || who.chat) && (t.id !== "check" || who.companyWide));
}
