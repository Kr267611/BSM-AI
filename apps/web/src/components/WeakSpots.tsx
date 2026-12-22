"use client";

import { useEffect, useState } from "react";
import { ErrorNote, Section, inputCls } from "@/components/Page";
import { GradeChip, JobsPanel, day, errText, pct, type Grade, type JobFilter, type Score } from "@/components/DepartmentScore";
import { api } from "@/lib/api";
import { PERIODS, periodName } from "@/lib/weakSpots";

// ---- types (as GET /api/fms/weak-spots sends them) --------------------------------------

type Row = Score & { grade: Grade; department: string; department_id: string };
type SystemRow = Row & {
  system: string; system_id: string; late_now: number; weakest_stage: (Score & { stage: string }) | null;
};
type DoerSystem = Row & { system: string; system_id: string; doer: string };
type Doer = Row & { doer: string; systems: (Score & { system: string; system_id: string; grade: Grade })[] };
type WeakData = {
  week: string; weeks: number; start: string; end: string; current_week: string; min_jobs: number;
  departments: { id: string; name: string }[]; systems: SystemRow[]; system_doers: DoerSystem[]; doers: Doer[]; few: number;
};

const SHOWN = 10;
const th = "px-3 py-2 text-left font-medium";
const td = "px-3 py-2 tabular-nums";
const link = "tabular-nums hover:underline";

/** The Weak spots tab of the FMS panel: the weakest systems, stages and doers over 1, 4 or 8 weeks. */
export default function WeakSpots() {
  const [weeks, setWeeks] = useState<number>(4);
  const [data, setData] = useState<WeakData | null>(null);
  const [error, setError] = useState("");
  const [jobs, setJobs] = useState<JobFilter | null>(null);
  const [dept, setDept] = useState("");

  useEffect(() => {
    api<WeakData>(`/api/fms/weak-spots?weeks=${weeks}`)
      .then((d) => { setData(d); setError(""); })
      .catch((e) => setError(errText(e)));
  }, [weeks]);

  const period = data ? `${day(data.start)} – ${day(data.end)}` : "";
  const range = data ? { week: data.start, weeks: data.weeks } : {};

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-[14px] text-ink-2">
          Where FMS work falls behind: the systems, stages and doers with the lowest score, lowest first. Same formula as
          the Score tab, with every job in the period counted together.
        </p>
        <div className="flex items-center gap-2">
          <div role="radiogroup" aria-label="Period" className="flex rounded-lg border border-line-strong bg-surface p-0.5">
            {PERIODS.map((w) => (
              <button key={w} role="radio" aria-checked={weeks === w} onClick={() => setWeeks(w)}
                className={`rounded-md px-2.5 py-1 text-[13px] font-medium ${weeks === w ? "bg-paper text-ink shadow-sm" : "text-ink-3 hover:text-ink"}`}>
                {periodName(w)}
              </button>
            ))}
          </div>
          {period && <span className="text-[13px] tabular-nums text-ink-3">{period}</span>}
        </div>
      </div>
      {error && <ErrorNote text={error} />}
      {data && (
        data.systems.length === 0 ? (
          <p className="text-[14px] text-ink-2">No FMS jobs were planned in this period{data.departments.length === 0 ? " in your departments" : ""}.
            Connect systems on the Systems tab, or pick a longer period.</p>
        ) : (
          <>
            <Systems rows={data.systems} range={range} onJobs={setJobs} />
            <DoersInSystems data={data} range={range} onJobs={setJobs} />
            <ByDepartment data={data} dept={dept} setDept={setDept} range={range} onJobs={setJobs} />
          </>
        )
      )}
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}

type Range = { week?: string; weeks?: number };

function useShowAll(n: number) {
  const [all, setAll] = useState(false);
  const more = n > SHOWN && (
    <button className="mt-2 text-[13px] font-medium text-ink-2 hover:text-ink hover:underline" onClick={() => setAll(!all)}>
      {all ? "Show fewer" : `Show all ${n}`}
    </button>
  );
  return { limit: all ? n : SHOWN, more };
}

function Counts({ s }: { s: Score }) {
  return (
    <>
      <td className={td}>{s.late}</td>
      <td className={td}>{s.pending}</td>
    </>
  );
}

function Systems({ rows, range, onJobs }: { rows: SystemRow[]; range: Range; onJobs: (f: JobFilter) => void }) {
  const { limit, more } = useShowAll(rows.length);
  return (
    <Section title="Weakest systems" note="Each system's score, how many jobs are late right now, and the stage that does worst.">
      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <table className="w-full min-w-[760px] text-[14px]">
          <thead className="border-b border-line text-[12.5px] text-ink-3">
            <tr><th className={th}>System</th><th className={th}>Score</th><th className={th}>Planned</th><th className={th}>Late</th>
              <th className={th}>Pending</th><th className={th}>Late now</th><th className={th}>Weakest stage</th></tr>
          </thead>
          <tbody>
            {rows.slice(0, limit).map((s) => (
              <tr key={s.system_id} className="border-b border-line last:border-0">
                <td className="px-3 py-2"><div className="font-medium">{s.system}</div><div className="text-[12.5px] text-ink-3">{s.department}</div></td>
                <td className="px-3 py-2"><span className="mr-2 font-semibold tabular-nums">{pct(s.score_pct)}</span><GradeChip grade={s.grade} /></td>
                <td className={td}><button className={link} onClick={() => onJobs({ title: `${s.system}: jobs in the period`, dept: s.department_id, system: s.system_id, ...range })}>{s.planned}</button></td>
                <Counts s={s} />
                <td className={td}>{s.late_now > 0
                  ? <button className={`${link} font-semibold text-bad`} onClick={() => onJobs({ title: `${s.system}: late now`, dept: s.department_id, system: s.system_id, late: true })}>{s.late_now}</button>
                  : 0}</td>
                <td className="px-3 py-2">{s.weakest_stage ? (
                  <button className="text-left hover:underline" onClick={() => onJobs({ title: `${s.system} · ${s.weakest_stage!.stage}`, dept: s.department_id, system: s.system_id, stage: s.weakest_stage!.stage, ...range })}>
                    {s.weakest_stage.stage} <span className="tabular-nums text-ink-3">({pct(s.weakest_stage.score_pct)})</span>
                  </button>
                ) : <span className="text-ink-3">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {more}
    </Section>
  );
}

function DoersInSystems({ data, range, onJobs }: { data: WeakData; range: Range; onJobs: (f: JobFilter) => void }) {
  const rows = data.system_doers;
  const { limit, more } = useShowAll(rows.length);
  const note = `Each doer in each system, lowest first. Doers with fewer than ${data.min_jobs} jobs in a system are left out`
    + (data.few ? ` (${data.few} left out).` : ".");
  return (
    <Section title="Weakest doers in each system" note={note}>
      {rows.length === 0 ? (
        <p className="text-[14px] text-ink-3">No doer had {data.min_jobs} or more jobs in one system. Try a longer period.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full min-w-[640px] text-[14px]">
            <thead className="border-b border-line text-[12.5px] text-ink-3">
              <tr><th className={th}>Doer</th><th className={th}>System</th><th className={th}>Score</th><th className={th}>Planned</th>
                <th className={th}>Late</th><th className={th}>Pending</th></tr>
            </thead>
            <tbody>
              {rows.slice(0, limit).map((r) => (
                <tr key={`${r.system_id}|${r.doer}`} className="border-b border-line last:border-0">
                  <td className="px-3 py-2 font-medium">{r.doer}</td>
                  <td className="px-3 py-2">{r.system}<div className="text-[12.5px] text-ink-3">{r.department}</div></td>
                  <td className="px-3 py-2"><span className="mr-2 font-semibold tabular-nums">{pct(r.score_pct)}</span><GradeChip grade={r.grade} /></td>
                  <td className={td}><button className={link} onClick={() => onJobs({ title: `${r.doer} in ${r.system}`, dept: r.department_id, system: r.system_id, doer: r.doer, ...range })}>{r.planned}</button></td>
                  <Counts s={r} />
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {more}
    </Section>
  );
}

function ByDepartment({ data, dept, setDept, range, onJobs }: {
  data: WeakData; dept: string; setDept: (d: string) => void; range: Range; onJobs: (f: JobFilter) => void;
}) {
  const withDoers = data.departments.filter((d) => data.doers.some((x) => x.department_id === d.id));
  if (withDoers.length === 0) return null;
  const shown = withDoers.some((d) => d.id === dept) ? dept : withDoers[0].id;
  const rows = data.doers.filter((x) => x.department_id === shown);
  return (
    <Section title="By department" note="A department's doers, lowest first, with their score in every system they work in.">
      <label className="mb-3 block text-[13px] text-ink-2">Department
        <select className={`${inputCls} ml-2 inline-block w-auto`} value={shown} onChange={(e) => setDept(e.target.value)}>
          {withDoers.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>
      <ul className="space-y-2">
        {rows.map((x) => (
          <li key={x.doer} className="rounded-xl border border-line bg-surface p-3">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-medium">{x.doer}</span>
              <span className="font-semibold tabular-nums">{pct(x.score_pct)}</span>
              <GradeChip grade={x.grade} />
              <button className="text-[13px] text-ink-3 hover:text-ink hover:underline"
                onClick={() => onJobs({ title: `${x.doer}: jobs in the period`, dept: x.department_id, doer: x.doer, ...range })}>
                {x.planned} planned · {x.late} late · {x.pending} pending
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {x.systems.map((s) => (
                <button key={s.system_id} className="rounded-lg border border-line px-2 py-1 text-[12.5px] hover:bg-paper"
                  onClick={() => onJobs({ title: `${x.doer} in ${s.system}`, dept: x.department_id, system: s.system_id, doer: x.doer, ...range })}>
                  {s.system} <span className="font-semibold tabular-nums">{pct(s.score_pct)}</span>
                  <span className="text-ink-3"> · {s.planned} jobs</span>
                </button>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </Section>
  );
}
