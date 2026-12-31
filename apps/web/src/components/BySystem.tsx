"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { ErrorNote, Section, inputCls } from "@/components/Page";
import { GradeChip, JobsPanel, day, pct, type JobFilter } from "@/components/DepartmentScore";
import { PeriodPicker } from "@/components/PeriodPicker";
import { DepartmentSelect, Glance, SideTable, type SideLine, type Sort } from "@/components/SideTable";
import { Waiting } from "@/components/Waiting";
import { timeAgo } from "@/lib/api";
import { days, sortRows } from "@/lib/bySystem";
import { useKept } from "@/lib/useKept";

// ---- types (as GET /api/fms/by-system sends them) ---------------------------------------

type Worst = { stage: string; doer: string; row_no: number; row_key: string; plan: string; days: number };
type Named = { system: string; system_id: string; department: string; department_id: string };
type Row = SideLine & Named & { worst: Worst | null; last_read_at: number | null; last_error: string; unparsed: number };
type Total = SideLine & { worst: (Worst & { system: string; system_id: string; department_id: string }) | null };
type Data = {
  weeks: number; start: string; end: string; total: Total; departments: { id: string; name: string; total: Total }[];
  systems: Row[]; without: (Named & { why: string })[];
};

const SHOWN = 10;

/** The System-wise tab of the FMS panel: every connected system side by side, and those without numbers. */
export default function BySystem() {
  const [weeks, setWeeks] = useState<number>(0); // this month, as the dashboard: monthly tasks hardly show in one week
  const { data, fresh, error, load } = useKept<Data>(`/api/fms/by-system?weeks=${weeks}`);
  const [dept, setDept] = useState("");
  const [sort, setSort] = useState<Sort>({ key: "score_pct", down: false });
  const [jobs, setJobs] = useState<JobFilter | null>(null);

  const mine = <T extends Named>(rows: T[]) => rows.filter((r) => !dept || r.department_id === dept);
  const rows = data ? sortRows(mine(data.systems), sort.key, sort.down) : [];
  const total = data && (data.departments.find((d) => d.id === dept)?.total ?? data.total);

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <PeriodPicker weeks={weeks} onChange={setWeeks} month={{ on: weeks === 0, onPick: () => setWeeks(0) }} range={data ? `${day(data.start)} – ${day(data.end)}` : ""} updating={!fresh && !error} />
        {data && <DepartmentSelect departments={data.departments} value={dept} onChange={setDept} className={inputCls.replace("w-full", "w-auto")} />}
      </div>
      {!data ? <Waiting what="systems" error={error} retry={load} /> : error && <div className="mb-4"><ErrorNote text={`These are the last numbers. New ones did not come: ${error}`} /></div>}
      {data && total && (
        <>
          {rows.length > 0 ? (
            <>
              <Glance items={together(total, setJobs)} />
              <SideTable rows={rows} name={{ key: "system", label: "System" }} sort={sort} setSort={setSort} onJobs={setJobs}
                range={{ week: data.start, weeks: data.weeks }}
                what={(r) => ({ title: r.system, dept: r.department_id, system: r.system_id })}
                worst={(r) => `${r.worst!.stage}${r.worst!.doer && `, ${r.worst!.doer}`}`}
                total={{ name: `${rows.length} ${rows.length === 1 ? "system" : "systems"} together`, line: total }}
                cell={(r) => (
                  <>
                    <div className="font-medium">{r.system}</div>
                    <div className="text-[12.5px] text-ink-3">{r.department}</div>
                    {r.last_error && <div className="text-[12.5px] text-bad" title={r.last_error}>Sheet not read now{r.last_read_at ? `; numbers from ${timeAgo(r.last_read_at)}` : ""}</div>}
                    {r.unparsed > 0 && <div className="text-[12.5px] text-attn">{r.unparsed} {r.unparsed === 1 ? "date" : "dates"} not understood</div>}
                  </>
                )} />
            </>
          ) : (
            <p className="text-[14px] text-ink-2">No system is connected here yet. On the <SystemsLink /> tab press &quot;Connect all sheets&quot;.</p>
          )}
          <Without rows={mine(data.without)} />
        </>
      )}
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}

function SystemsLink() {
  return <Link className="text-accent hover:underline" href="/fms?tab=systems">Systems</Link>;
}

/** The numbers of all these systems together, above the table. */
function together(total: Total, onJobs: (f: JobFilter) => void): [string, ReactNode, ReactNode][] {
  const w = total.worst;
  return [
    ["Score", pct(total.score_pct), <GradeChip key="g" grade={total.grade} />],
    ["Actual (done)", <span key="d">{total.done} <span className="text-[14px] font-normal text-ink-3">of {total.planned} planned</span></span>,
      `${total.late} late, ${total.pending} pending`],
    ["Late now", <span key="l" className={total.late_now ? "text-bad" : ""}>{total.late_now}</span>,
      total.avg_delay === null ? "No delay in this period" : `${days(total.avg_delay)} average delay`],
    ["Most delayed", w ? (
      <button key="w" className="text-left text-bad hover:underline"
        onClick={() => onJobs({ title: `${w.system}: late now`, dept: w.department_id, system: w.system_id, late: true })}>{days(w.days)}</button>
    ) : "—", w ? `${w.system}: ${w.stage}${w.doer ? `, ${w.doer}` : ""}` : "Nothing is late"],
  ];
}

function Without({ rows }: { rows: (Named & { why: string })[] }) {
  const [all, setAll] = useState(false);
  if (rows.length === 0) return null;
  return (
    <Section title={`No numbers yet: ${rows.length} ${rows.length === 1 ? "system" : "systems"}`} note="Rolled out in the company list, but not in the table above.">
      <ul className="divide-y divide-line rounded-xl border border-line bg-surface text-[14px]">
        {rows.slice(0, all ? rows.length : SHOWN).map((r) => (
          <li key={r.system_id} className="grid gap-x-4 px-3 py-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
            <span><span className="font-medium">{r.system}</span> <span className="text-[12.5px] text-ink-3">{r.department}</span></span>
            <span className="text-ink-2">{r.why}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[13px] text-ink-2">
        {rows.length > SHOWN && <button className="mr-3 font-medium hover:text-ink hover:underline" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
        Connect or check them on the <SystemsLink /> tab.
      </p>
    </Section>
  );
}
