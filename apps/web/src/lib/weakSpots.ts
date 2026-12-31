/** Helpers for the FMS panel's Weak spots tab and the jobs list behind any score. */

/** Which jobs to list: one department, optionally a system, doer, stage, `weeks` weeks from `week` (0: its month, up to
 *  yesterday), or late now. */
export type JobQuery = {
  dept: string; system?: string; doer?: string; stage?: string; week?: string; weeks?: number; late?: boolean;
};

/** The periods the System-wise, Doer-wise and Weak spots tabs offer beside this month (0), in weeks. */
export const PERIODS = [1, 4, 8] as const;

export function periodName(weeks: number) {
  return weeks === 1 ? "Last week" : `${weeks} weeks`;
}

export function jobsUrl(q: JobQuery) {
  const p = new URLSearchParams();
  if (q.system) p.set("system", q.system);
  if (q.doer) p.set("doer", q.doer);
  if (q.week) p.set("week", q.week);
  if (q.weeks !== undefined && q.weeks !== 1) p.set("weeks", String(q.weeks));
  if (q.stage) p.set("stage", q.stage);
  if (q.late) p.set("late", "true");
  return `/api/departments/${encodeURIComponent(q.dept)}/jobs?${p}`;
}
