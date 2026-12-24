/** Helpers for the FMS panel's Dashboard tab. Pure, so tests/fms-dashboard.test.mjs can run them without a browser. */

export type Tone = "ok" | "bad" | "muted";

/** The score's change in points against as many weeks before. Scores are 0 or less, so up is better. */
export function change(points: number | null, weeks: number): { tone: Tone; text: string } {
  const before = weeks === 1 ? "the week before" : `the ${weeks} weeks before`;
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

export function boardUrl(weeks: number, department: string) {
  const q = new URLSearchParams({ weeks: String(weeks) });
  if (department) q.set("department", department);
  return `/api/fms/dashboard?${q}`;
}

/** The jobs behind one count of the "Right now" part. */
export function countJobsUrl(what: string, department: string) {
  const q = new URLSearchParams({ what });
  if (department) q.set("department", department);
  return `/api/fms/jobs?${q}`;
}

/** Several key columns are stored joined with "|". */
export function jobKey(job: { row_key: string; row_no: number }) {
  return job.row_key.split("|").filter(Boolean).join(", ") || `row ${job.row_no}`;
}
