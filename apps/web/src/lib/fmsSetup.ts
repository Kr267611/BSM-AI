/** What BSM AI says after looking for the stages of an FMS sheet (the systems list, its side panel and the setup form). */

export type Looked = { error?: string; opened?: boolean; login?: boolean } | null;
export type SignIn = { name: string; me: boolean; sheets: number; back: boolean };
/** One tab with stages. `jobs` null: not read in full. `pick`: BSM AI would count it; `note`: why, or why not. */
export type Part = {
  tab: string; stages: { name: string; doer: string; doer_col: number | null }[]; jobs: number | null; unparsed: number;
  unread: { cell: string; text: string }[]; left_out: string[]; from: string | null; to: string | null; pick: boolean; note: string;
};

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
export function lookNote(stages: number, toCheck: string[], tabs = 1): { found: string; why: string[] } {
  const found = `${stages} ${stages === 1 ? "stage" : "stages"} found${tabs > 1 ? ` in ${tabs} tabs` : ""}`;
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

/** The line above the form's tabs. `found`: the tabs with stages; `all`: how many the sheet has; `searched`: BSM AI looked
 *  in every tab itself. */
export function foundNote(found: string[], all: number, searched: boolean): string {
  const looked = all === 1 ? "the only tab" : `looked in all ${all} tabs`;
  if (found.length > 1) return `${found.length} tabs have stages${searched ? ` (${looked})` : ""}. The ticked ones count together as one system.`;
  return searched ? `Found in tab "${found[0]}" (${looked}).` : `Read tab "${found[0]}".`;
}

function when(iso: string): string {
  return new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** What is in a tab: its stages, its jobs and the days they are planned for. */
export function partNote({ stages, jobs, from, to }: Part): string {
  const out = [`${stages.length} ${stages.length === 1 ? "stage" : "stages"}`];
  if (jobs !== null) out.push(`${jobs} ${jobs === 1 ? "job" : "jobs"}`);
  if (from && to) out.push(`planned ${when(from)}${to === from ? "" : ` to ${when(to)}`}`);
  return out.join(", ");
}

/** The tabs ticked at first: those BSM AI would count, and those that count until now (`counted`); never one that it left
 *  out by its name alone, such as the company's score tab. */
export function firstTicks(parts: Part[], counted: string[] = []): string[] {
  return parts.filter((p) => p.pick || (p.jobs !== null && counted.includes(p.tab))).map((p) => p.tab);
}

/** Tabs that count until now and would not any more. "": none. */
export function lostNote(counted: string[], ticks: string[]): string {
  const lost = counted.filter((t) => !ticks.includes(t));
  return lost.length ? `Counted until now, but not ticked: ${lost.join(", ")}.` : "";
}

/** Tabs with stages of a connected system that nobody has decided about yet. "": none. */
export function uncountedNote(tabs: string[]): string {
  if (!tabs.length) return "";
  const one = tabs.length === 1;
  return `${tabs.length} more ${one ? "tab" : "tabs"} of this sheet ${one ? "has" : "have"} stages and ${one ? "is" : "are"} not counted: ${tabs.join(", ")}.`;
}
