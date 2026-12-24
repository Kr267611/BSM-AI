/** What BSM AI says after looking for the stages of an FMS sheet (the systems list, its side panel and the setup form). */

export type Looked = { error?: string; opened?: boolean; login?: boolean } | null;
export type SignIn = { name: string; me: boolean; sheets: number; back: boolean };
export type Found = { tab: string; tabs: string[]; also: string[]; left_out: string[] };

/** Why a system has no stages yet: a Google login is missing, the sheet did not open, or it opened and no tab has stages.
 *  null: nothing went wrong. */
export function notFound(p: Looked | object): { short: string; title: string } | null {
  const { error, opened, login } = (p ?? {}) as { error?: string; opened?: boolean; login?: boolean };
  if (!error) return null;
  if (login) return { short: "sign in again", title: "BSM AI needs a Google login to open this sheet" };
  return opened === false
    ? { short: "sheet won't open", title: "BSM AI could not read this sheet" }
    : { short: "no stages found", title: "BSM AI found no stages in this sheet" };
}

/** The systems list's words for a system whose stages were found: what a person has to look at before it is connected. */
export function lookNote(stages: number, toCheck: string[]): { found: string; why: string[] } {
  const found = `${stages} ${stages === 1 ? "stage" : "stages"} found`;
  if (!toCheck.length) return { found: `${found} · ready to connect`, why: [] };
  const shown = toCheck.length > 3 ? toCheck.slice(0, 2) : toCheck;
  const why = shown.map((x) => x.charAt(0).toUpperCase() + x.slice(1));
  return { found, why: shown.length < toCheck.length ? [...why, `and ${toCheck.length - shown.length} more`] : why };
}

/** Whose Google login sheets wait for. `back`: that person has signed in, and the sheets are being read. */
export function signInNote({ name, me, sheets, back }: SignIn): string {
  const [one, whose] = [sheets === 1, me ? "your Google login" : `the Google login of ${name || "the person who connected it"}`];
  const count = `${sheets} ${one ? "sheet" : "sheets"}`;
  if (back) return `BSM AI is reading ${count} again with ${whose}.`;
  const then = `reads ${one ? "it" : "them"} again by itself.`;
  return `${count} ${one ? "is" : "are"} waiting for ${whose}. ` +
    (me ? `Sign in once and BSM AI ${then}` : `They need to sign in to BSM AI again, then it ${then}`);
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
