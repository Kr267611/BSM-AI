// The words the Usage page uses for this month's money (GET /api/usage, "month").

export type Month = {
  parts: { key: string; cost_inr: number }[];
  from_cache_pct: number | null; // null: no question went to Claude this month
  people: { person: string; questions: number; cost_inr: number }[] | null; // null: only admins see it
};

const PARTS: Record<string, { label: string; hint: string }> = {
  writing: { label: "Reading something the first time", hint: "Instructions, questions, sheet rows and pages, kept for the next step" },
  reading: { label: "Reading it again", hint: "Every step sends the whole chat again, at 5% of the price" },
  plain: { label: "Reading without keeping", hint: "Input that was not kept for the next step, at full price" },
  answers: { label: "Thinking and writing answers", hint: "The dearest words, five times the price of reading" },
  other: { label: "Web searches and other work", hint: "Also document search, and models no longer in the list" },
};

export function partRows(parts: Month["parts"]) {
  return [...parts]
    .sort((a, b) => b.cost_inr - a.cost_inr)
    .map((p) => ({ ...p, label: PARTS[p.key]?.label ?? p.key, hint: PARTS[p.key]?.hint ?? "" }));
}

export function cacheNote(pct: number | null): string {
  if (pct === null) return "";
  const told = `Claude took ${pct}% of what it read from its cache, which costs a twentieth of the price.`;
  return pct >= 80 ? `${told} That is good.` : `${told} Below 80%, it was often asked single questions, or again after a break of over an hour.`;
}

export function personName(email: string): string {
  return email || "Deleted chats, background work, password sign-in";
}
