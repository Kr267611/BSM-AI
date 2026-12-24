/** Helpers for the FMS panel's Dashboard tab. Pure, so tests/fms-dashboard.test.mjs can run them without a browser. */

export type Tone = "ok" | "bad" | "muted";

const weeksBefore = (weeks: number) => (weeks === 1 ? "the week before" : `the ${weeks} weeks before`);

/** The score's change in points against as many weeks before. Scores are 0 or less, so up is better. */
export function change(points: number | null, weeks: number): { tone: Tone; text: string } {
  const before = weeksBefore(weeks);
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

function placeQuery(q: URLSearchParams, place: Place) {
  if (place.dept) q.set("department", place.dept);
  if (place.system) q.set("system", place.system);
  if (place.doer) q.set("doer", place.doer);
  return q;
}

export function boardUrl(weeks: number, place: Place) {
  return `/api/fms/dashboard?${placeQuery(new URLSearchParams({ weeks: String(weeks) }), place)}`;
}

/** The jobs behind one count. */
export function countJobsUrl(what: string, weeks: number, place: Place & { stage?: string }) {
  const q = placeQuery(new URLSearchParams({ what, weeks: String(weeks) }), place);
  if (place.stage) q.set("stage", place.stage);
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

/** Several key columns are stored joined with "|". */
export function jobKey(job: { row_key: string; row_no: number }) {
  return job.row_key.split("|").filter(Boolean).join(", ") || `row ${job.row_no}`;
}
