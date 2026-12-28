/** Every tab of a system's sheets as BSM AI understood it (fms_shelf on the server): the lines that the panel shows of it.
 *  Pure, so tests/fms-book.test.mjs can run it without a browser. */

export type BookColumn = { col: string; name: string; holds: string; filled: number; how: string; formula?: string; values?: string[]; errors?: number };
export type BookTab = {
  tab: string; is: string; rows: number; header_row: number; columns: BookColumn[]; lines?: string[];
  from?: string[]; used_by?: string[]; other_sheets: string[];
};
export type BookSheet = { sheet: string; at: number | null; error: string; tabs: BookTab[]; used_by_systems: string[] };
export type Book = { sheets: BookSheet[] };

const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;
const withLogic = (t: BookTab) => t.columns.filter((c) => c.formula).length;

/** "1,060 rows · 2 columns, 1 worked out by a formula" */
export function facts(t: BookTab): string {
  if (!t.columns.length) return t.lines?.length ? `${count(t.lines.length, "line")} of text` : "";
  const n = withLogic(t);
  return `${count(t.rows, "row")} · ${count(t.columns.length, "column")}${n ? `, ${n} worked out by a formula` : ""}`;
}

/** What the tab is, unless its name says just that. */
export function whatItIs(t: BookTab): string {
  return t.is.toLowerCase() === t.tab.trim().toLowerCase() ? "" : t.is;
}

export function links(t: BookTab): string[] {
  const from = [...(t.from ?? []), ...t.other_sheets];
  return [from.length ? `Takes data from ${from.join(", ")}` : "", t.used_by?.length ? `Used by ${t.used_by.join(", ")}` : ""].filter(Boolean);
}

export function holds(c: BookColumn): string {
  if (!c.filled) return c.formula ? "empty" : ""; // a column without a formula says so itself
  return `${c.holds}, ${c.filled.toLocaleString("en-IN")} filled${c.values?.length ? `: ${c.values.join(", ")}` : ""}`;
}

/** Cells that show an error like #REF!. */
export function broken(t: BookTab): number {
  return t.columns.reduce((n, c) => n + (c.errors ?? 0), 0);
}

/** The tabs with these words, each with the columns that have them; all columns when the tab itself fits. */
export function found(tabs: BookTab[], want: string): { tab: BookTab; columns: BookColumn[] }[] {
  const words = want.toLowerCase().split(/\s+/).filter(Boolean);
  const has = (...texts: (string | undefined)[]) => words.every((w) => texts.join(" ").toLowerCase().includes(w));
  return tabs.flatMap((tab) => {
    if (has(tab.tab, tab.is)) return [{ tab, columns: tab.columns }];
    const columns = tab.columns.filter((c) => has(c.name, c.how, c.formula, ...(c.values ?? [])));
    return columns.length || has(...(tab.lines ?? [])) ? [{ tab, columns }] : [];
  });
}

export function sums(tabs: BookTab[]): string {
  const all = (n: (t: BookTab) => number) => tabs.reduce((x, t) => x + n(t), 0);
  return `${count(tabs.length, "tab")}, ${count(all((t) => t.rows), "row")}, ${count(all((t) => t.columns.length), "column")}, ${all(withLogic)} with a formula`;
}

export function bookNote(s: Pick<BookSheet, "at" | "error" | "tabs">): string {
  return s.at || s.error || s.tabs.length ? "" : "Not read yet. BSM AI reads a few sheets every 15 minutes, each once a day.";
}
