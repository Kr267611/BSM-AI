/** Helpers for the FMS panel's System-wise and Doer-wise tabs, and what the Systems tab says about a system that is not scored. */

type SortRow = { planned: number; worst: { days: number } | null };

/** A sorted copy. Rows without a number (nothing planned, nothing late) come last either way; on the same value more
 *  planned jobs come first, then the name (`name`: the field that holds it). */
export function sortRows<T extends SortRow>(rows: T[], key: string, down: boolean, name = "system"): T[] {
  const field = (r: T, k: string) => (r as Record<string, unknown>)[k];
  const value = (r: T) => (key === "worst" ? r.worst?.days ?? null : field(r, key)) as number | string | null;
  return [...rows].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    const order = typeof x === "string" ? x.localeCompare(String(y)) : x - Number(y);
    return (down ? -order : order) || b.planned - a.planned || String(field(a, name)).localeCompare(String(field(b, name)));
  });
}

export function days(n: number | null) {
  return n === null ? "—" : `${n} ${n === 1 ? "day" : "days"}`;
}

export function isSheet(link: { kind: string }) {
  return link.kind === "Sheet";
}

export function sheetNote(format: string, links: { kind: string }[]) {
  const n = links.filter(isSheet).length;
  if (!n) return "This system has no Google Sheet, so only its link is kept.";
  const why = format ? `In the company list its Format is ${format}` : "The company list gives it no Format";
  return `${why}, so it is not scored. Ask FMS can still read its ${n > 1 ? `${n} linked sheets` : "linked sheet"}.`;
}
