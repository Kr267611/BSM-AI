// The FMS panel's tabs and who sees each. Pure, so tests/fms-tabs.test.mjs can run it without a browser.

export type FmsTab = {
  id: "dashboard" | "systems" | "bysystem" | "bydoer" | "score" | "weak" | "reminders" | "doers" | "report" | "ask" | "check";
  label: string;
  /** What the tab needs besides seeing the FMS panel. */
  needs?: "chat" | "edit" | "companyWide";
};

const TABS: FmsTab[] = [
  { id: "dashboard", label: "Dashboard" }, // the first one is what /fms opens on
  { id: "systems", label: "Systems" },
  { id: "bysystem", label: "System-wise" },
  { id: "bydoer", label: "Doer-wise" },
  { id: "score", label: "Score" },
  { id: "weak", label: "Weak spots" },
  { id: "reminders", label: "Reminders", needs: "edit" }, // phone numbers
  { id: "doers", label: "Doers", needs: "edit" },
  { id: "report", label: "Weekly report" },
  { id: "ask", label: "Ask FMS", needs: "chat" },
  { id: "check", label: "Accuracy check", needs: "companyWide" }, // every department, edit
];

export function fmsTabs(who: { chat: boolean; edit: boolean; companyWide: boolean }): FmsTab[] {
  return TABS.filter((t) => !t.needs || who[t.needs]);
}
