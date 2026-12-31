/** Helpers for the FMS panel's Dashboard tab. Pure, so tests/fms-dashboard.test.mjs can run them without a browser. */

export type Tone = "ok" | "bad" | "muted";

/** What the numbers cover: so many full weeks, or some days (both included, YYYY-MM-DD). */
export type Days = number | { start: string; end: string };
/** What can be chosen: also "month", the days the company scores: the 1st of this month to yesterday, as the server says it. */
export type Period = Days | "month";

const DAY = 86_400_000; // ms

function lengthBefore(period: Days) {
  if (typeof period === "number") return period === 1 ? "the week before" : `the ${period} weeks before`;
  const n = Math.round((Date.parse(period.end) - Date.parse(period.start)) / DAY) + 1;
  return n === 1 ? "the day before" : `the ${n} days before`;
}

export const MAX_DAYS = 366; // as fms_dashboard.MAX_DAYS

/** Why these two days can't be shown; "" when they can. */
export function datesFault(start: string, end: string, today: string) {
  if (!start || !end) return "Pick both dates.";
  if (start > end) return "The From date is after the To date.";
  if (end > today) return "The To date can't be after today.";
  if ((Date.parse(end) - Date.parse(start)) / DAY >= MAX_DAYS) return `Pick at most ${MAX_DAYS} days.`;
  return "";
}

/** The score's change in points against as much time before. Scores are 0 or less, so up is better. */
export function change(points: number | null, period: Days): { tone: Tone; text: string } {
  const before = lengthBefore(period);
  if (points === null) return { tone: "muted", text: `Nothing to compare with in ${before}` };
  const size = Math.abs(points).toFixed(1);
  if (size === "0.0") return { tone: "muted", text: `Same as ${before}` };
  return {
    tone: points > 0 ? "ok" : "bad",
    text: `${size} ${size === "1.0" ? "point" : "points"} ${points > 0 ? "better" : "worse"} than ${before}`,
  };
}

const STEPS = [5, 10, 25, 50];
const MAX_STEPS = 4;
const round = (n: number) => Math.round(n * 10) / 10 + 0; // + 0 turns -0 into 0

/** The weekly scores as a line in a 100 x 100 box: 0, the best, on top. A week without jobs has no point and breaks the
 *  line. `good`: where the mark for a good score lies. */
export function trendShape<T extends { score_pct: number | null }>(weeks: T[], goodFrom: number) {
  const low = Math.max(-100, Math.min(goodFrom - 1, ...weeks.map((w) => w.score_pct ?? 0)));
  const step = STEPS.find((s) => Math.ceil(-low / s) <= MAX_STEPS) ?? 50;
  const count = Math.ceil(-low / step);
  const y = (score: number) => round((score / (-step * count)) * 100);
  const points = weeks.map((w, i) => ({
    ...w, x: weeks.length === 1 ? 50 : round((i / (weeks.length - 1)) * 100), y: w.score_pct === null ? null : y(w.score_pct),
  }));
  const lines: string[] = [];
  let run: string[] = [];
  for (const p of [...points, null]) {
    if (p && p.y !== null) {
      run.push(`${p.x},${p.y}`);
      continue;
    }
    if (run.length > 1) lines.push(run.join(" "));
    run = [];
  }
  return { ticks: Array.from({ length: count + 1 }, (_, i) => (i ? -step * i : 0)), points, lines, good: y(goodFrom) };
}

/** What the page is about: nothing = all departments, or one department, one of its systems, or one of its doers. */
export type Place = { dept?: string; system?: string; doer?: string };
export type Go = (place: Place) => void;
/** Whose jobs a count is about: a place, or one stage in it (of one tab of its sheet). */
export type JobsOf = Place & { stage?: string; tab?: string };
/** Opens the jobs behind a count. */
export type OnCount = (what: string, title: string, total: number, where: JobsOf) => void;

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function placeQuery(q: URLSearchParams, place: Place) {
  if (place.dept) q.set("department", place.dept);
  if (place.system) q.set("system", place.system);
  if (place.doer) q.set("doer", place.doer);
  return q;
}

function periodQuery(period: Period): Record<string, string> {
  if (period === "month") return { weeks: "0" };
  return typeof period === "number" ? { weeks: String(period) } : { start: period.start, end: period.end };
}

export function boardUrl(period: Period, place: Place) {
  return `/api/fms/dashboard?${placeQuery(new URLSearchParams(periodQuery(period)), place)}`;
}

/** The jobs behind one count. */
export function countJobsUrl(what: string, period: Period, place: JobsOf) {
  const q = placeQuery(new URLSearchParams({ what, ...periodQuery(period) }), place);
  if (place.stage) q.set("stage", place.stage);
  if (place.tab) q.set("tab", place.tab);
  return `/api/fms/jobs?${q}`;
}

const IN_ADDRESS = ["dept", "system", "doer"] as const;

/** The page's own address for a place, so the browser's Back goes one step up. */
export function pageUrl(place: Place) {
  const q = new URLSearchParams({ tab: "dashboard" });
  for (const k of IN_ADDRESS) if (place[k]) q.set(k, place[k]);
  return `/fms?${q}`;
}

export function placeOf(params: { get: (name: string) => string | null }): Place {
  return Object.fromEntries(IN_ADDRESS.map((k) => [k, params.get(k)]).filter(([, v]) => v));
}

/** The path from the top to what is open; empty at the top. */
export function crumbs(at: {
  department: string; system: string; doer: string; names: { department: string; system: string; doer: string }; departments: unknown[];
}): { name: string; place: Place }[] {
  const dept = at.department;
  const path = [
    at.departments.length > 1 && { name: "All departments", place: {} },
    dept && { name: at.names.department, place: { dept } },
    at.system && { name: at.names.system, place: { dept, system: at.system } },
    at.doer && { name: at.names.doer, place: { dept, doer: at.doer } },
  ].filter((c) => !!c);
  return path.length > 1 ? path : [];
}

/** `rows` by one column; lines without a value come last either way. */
export function sortLines<T>(rows: T[], key: keyof T, down: boolean): T[] {
  return [...rows].sort((a, b) => {
    const [x, y] = [a[key], b[key]];
    if (x == null || y == null) return Number(x == null) - Number(y == null);
    const order = typeof x === "string" ? x.localeCompare(String(y), "en", { sensitivity: "base" }) : Number(x) - Number(y);
    return down ? -order : order;
  });
}

/** The lines whose name has `find` in it, however it is typed. */
export function byName<T extends { name: string }>(rows: T[], find: string): T[] {
  const same = (s: string) => s.trim().replace(/\s+/g, " ").toLowerCase();
  return rows.filter((r) => same(r.name).includes(same(find)));
}

/** Which jobs took how much from a doer's score, in words. */
export function minusText(t: { planned: number; late: number; pending: number; minus: number; score_pct: number | null }) {
  if (t.score_pct === null) return "No tasks were planned in this period, so there is no score.";
  if (t.minus === 0) return `All ${t.planned} planned tasks were done on time: no minus.`;
  return `${t.minus} of ${t.planned} planned tasks cost score: ${t.pending} pending (a full minus each) and ${t.late} delayed (half a minus each). The minus points of all systems together make the score, ${t.score_pct.toFixed(2)}.`;
}

/** Several key columns are stored joined with "|". */
export function jobKey(job: { row_key: string; row_no: number }) {
  return job.row_key.split("|").filter(Boolean).join(", ") || `row ${job.row_no}`;
}

// ---- the sheets' own scores (the "match" of GET /api/fms/dashboard) -------------------------

export type Side = { planned: number; done: number; on_time: number; score_pct: number | null };
/** One sheet's own score tab against BSM AI's counts for the same days. together: how many systems are in that sheet;
 *  until_end: work done after the last day is not counted, as in BSM AI's scores; false: this sheet counts it too. */
export type Match = { state: "same" | "differs" | "none"; tab: string; at: number; start?: string | null; end?: string | null;
  sheet?: Side | null; ours?: Side | null; reasons?: string[]; together?: number; until_end?: boolean };
export type Matches = { same: number; none: number; waiting: number; differs: (Match & { system: string; system_id: string; department: string; department_id: string })[] };

export function matchText(m: Pick<Match, "state"> | null): { tone: "ok" | "warn" | "muted"; text: string } {
  if (!m) return { tone: "muted", text: "Not compared yet" };
  if (m.state === "same") return { tone: "ok", text: "Counts the same" };
  if (m.state === "none") return { tone: "muted", text: "The sheet has no score tab of its own" };
  return { tone: "warn", text: "Does not count the same" };
}

export function matchSum({ same, none, waiting, differs }: Matches) {
  const all = same + differs.length;
  const rest = [none && `${none} ${none === 1 ? "has" : "have"} no score tab`, waiting && `${waiting} ${waiting === 1 ? "is" : "are"} not compared yet`].filter(Boolean);
  return [all && `${same} of ${plural(all, "sheet")} ${same === 1 ? "counts" : "count"} the same as BSM AI.`, rest.length && `${rest.join(", ")}.`].filter(Boolean).join(" ");
}

// ---- how a system works (the "how" of GET /api/fms/dashboard) ------------------------------

export type Word = { text: string; n: number; next?: string | null; closed?: boolean };
export type Stage = {
  no: number; name: string; what: string; who: string; who_column: string; how: string; when: string;
  fill: { plan: string; actual: string; status: string }; words: Word[]; texts: number;
  plan: { typed: boolean; from: string[]; days: number | null; off: string } | null;
  open: number; late: number; longest: number; doers: string[]; more_doers: number;
};
export type Part = {
  tab: string; lines: { what: string; who: string; how: string; when: string }; row: string[]; stages: Stage[];
  final: { name: string; words: Word[]; texts: number } | null; items: { all: number; running: number } | null;
  tasks: { total: number; rows: { task: string; who: string; often: string }[] } | null;
};
export type How = {
  people: { pc: string; hod: string; owner: string }; parts: Part[]; notes: { tab: string; lines: string[] }[];
  checks: { key: string; text: string; ok: boolean | null; why: string }[]; looked: boolean;
};

export function listed(items: string[]) {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/** Where a status leads, as the sheet's Rules tab says; null when the sheet has no such tab. missing: the tab does not say. */
export function leads(w: Word): { text: string; missing: boolean } | null {
  if (w.next === undefined) return null;
  if (w.closed) return { text: "closed", missing: false };
  if (!w.next) return { text: w.next === null ? "no rule" : "no next stage", missing: true };
  return { text: /^\d+$/.test(w.next) ? `stage ${w.next}` : w.next, missing: false };
}

export function planText(p: Stage["plan"]) {
  if (!p) return "";
  if (p.typed) return "The Plan date is typed by hand.";
  if (p.from.length === 0) return "A formula makes the Plan date.";
  return `The Plan date is made from ${listed(p.from)}${p.days ? ` + ${plural(p.days, "day")}` : ""}${p.off ? `, ${p.off} skipped` : ""}.`;
}

export function fillText(fill: Stage["fill"]) {
  return `Fill in Actual in column ${fill.actual}${fill.status ? ` and Status in column ${fill.status}` : ""}.`;
}

/** Who does a stage: the people in its jobs, and the sheet's own word for them when that is not one of those names. */
export function doersOf(s: Pick<Stage, "who" | "who_column" | "doers" | "more_doers">) {
  const same = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();
  const role = s.doers.some((d) => same(d) === same(s.who)) ? "" : s.who || (s.doers.length || !s.who_column ? "" : `Named in the column ${s.who_column}`);
  return { role, names: s.doers, more: s.more_doers };
}
