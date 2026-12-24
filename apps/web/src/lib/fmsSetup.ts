/** What BSM AI says after looking for the stages of an FMS sheet (the systems list, its side panel and the setup form). */

export type Looked = { error?: string; opened?: boolean } | null;
export type Found = { tab: string; tabs: string[]; also: string[]; left_out: string[] };

/** Why a system has no stages yet: the sheet did not open, or it opened and no tab has stages. null: nothing went wrong. */
export function notFound(p: Looked | object): { short: string; title: string } | null {
  const { error, opened } = (p ?? {}) as { error?: string; opened?: boolean };
  if (!error) return null;
  return opened === false
    ? { short: "sheet won't open", title: "BSM AI could not read this sheet" }
    : { short: "no stages found", title: "BSM AI found no stages in this sheet" };
}

/** Plan / Actual cells that hold something that is not a date, so that a person can look them up in the sheet. "": none. */
export function unreadNote(cells: { cell: string; text: string }[] | undefined): string {
  return cells?.length ? `Not dates, for example: ${cells.map((c) => `${c.cell} "${c.text}"`).join(", ")}.` : "";
}

/** Lines under the form's stage list. `searched`: BSM AI chose the tab itself. */
export function foundNote(f: Found, searched: boolean): string[] {
  const tabs = f.tabs.length === 1 ? "the only tab" : `looked in all ${f.tabs.length} tabs`;
  const out = [searched ? `Found in tab "${f.tab}" (${tabs}).` : `Read tab "${f.tab}".`];
  if (f.also.length) out.push(`Stages are also in: ${f.also.join(", ")}.`);
  if (f.left_out.length) out.push(`Left out, because it has no Actual column: ${f.left_out.join(", ")}.`);
  return out;
}
