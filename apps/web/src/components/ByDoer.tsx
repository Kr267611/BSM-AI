"use client";

import { useState, type ReactNode } from "react";
import { ErrorNote, Section, inputCls } from "@/components/Page";
import { GradeChip, JobsPanel, day, pct, type JobFilter } from "@/components/DepartmentScore";
import { PeriodPicker } from "@/components/PeriodPicker";
import { DepartmentSelect, Glance, SideTable, type SideLine, type SideRow, type Sort } from "@/components/SideTable";
import { Waiting } from "@/components/Waiting";
import { sortRows } from "@/lib/bySystem";
import { useKept } from "@/lib/useKept";

// ---- types (as GET /api/fms/by-doer sends them) -----------------------------------------

type Doer = SideRow & {
  doer: string; worst: { stage: string; system: string; days: number } | null;
  systems: (SideLine & { system: string; system_id: string })[];
};
type Data = {
  weeks: number; start: string; end: string; min_jobs: number; departments: { id: string; name: string }[];
  doers: Doer[]; few: Doer[]; no_name: Record<string, number>;
};

const small = inputCls.replace("w-full", "w-auto");
const jobsOf = (r: Doer): JobFilter => ({ title: r.doer, dept: r.department_id, doer: r.doer });
const idOf = (r: Doer) => `${r.department_id}|${r.doer}`;

/** The Doer-wise tab of the FMS panel: every doer in one list, best score first. */
export default function ByDoer() {
  const [weeks, setWeeks] = useState<number>(4);
  const { data, fresh, error, load } = useKept<Data>(`/api/fms/by-doer?weeks=${weeks}`);
  const [dept, setDept] = useState("");
  const [find, setFind] = useState("");
  const [sort, setSort] = useState<Sort>({ key: "score_pct", down: true });
  const [open, setOpen] = useState<string[]>([]); // doers whose systems are shown
  const [jobs, setJobs] = useState<JobFilter | null>(null);

  const want = find.trim().toLowerCase();
  const inDept = (rows: Doer[]) => rows.filter((r) => !dept || r.department_id === dept);
  const named = (rows: Doer[]) => rows.filter((r) => r.doer.toLowerCase().includes(want));
  const all = data ? inDept(data.doers) : []; // best first, as the server sends them
  const rows = sortRows(named(all), sort.key, sort.down, "doer");
  const few = data ? named(inDept(data.few)) : [];
  const noName = data ? Object.entries(data.no_name).reduce((n, [d, jobs]) => n + (!dept || d === dept ? jobs : 0), 0) : 0;
  const range = data && { week: data.start, weeks: data.weeks };

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <PeriodPicker weeks={weeks} onChange={setWeeks} month={{ on: weeks === 0, onPick: () => setWeeks(0) }} range={data ? `${day(data.start)} – ${day(data.end)}` : ""} updating={!fresh && !error} />
        {data && (
          <div className="flex flex-wrap gap-2">
            <input className={small} type="search" placeholder="Search doer" aria-label="Search doer" value={find} onChange={(e) => setFind(e.target.value)} />
            <DepartmentSelect departments={data.departments} value={dept} onChange={setDept} className={small} />
          </div>
        )}
      </div>
      {!data ? <Waiting what="doers" error={error} retry={load} /> : error && <div className="mb-4"><ErrorNote text={`These are the last numbers. New ones did not come: ${error}`} /></div>}
      {data && range && (
        <>
          {all.length > 0 && <Glance items={ends(all, data.min_jobs, setJobs, range)} />}
          {rows.length > 0 ? (
            <SideTable rows={rows} name={{ key: "doer", label: "Doer" }} sort={sort} setSort={setSort} range={range} onJobs={setJobs}
              what={jobsOf} worst={(r) => `${r.worst!.system}: ${r.worst!.stage}`}
              cell={(r) => (
                <>
                  <div className="font-medium">{r.doer}</div>
                  <div className="text-[12.5px] text-ink-3">{r.department}</div>
                  <button className="text-[12.5px] text-accent hover:underline" aria-expanded={open.includes(idOf(r))}
                    onClick={() => setOpen(open.includes(idOf(r)) ? open.filter((x) => x !== idOf(r)) : [...open, idOf(r)])}>
                    {r.systems.length} {r.systems.length === 1 ? "system" : "systems"}
                  </button>
                </>
              )}
              under={(r) => open.includes(idOf(r)) && <Systems doer={r} range={range} onJobs={setJobs} />} />
          ) : (
            <p className="text-[14px] text-ink-2">
              {want ? `No ranked doer is called "${find.trim()}".` : `No doer had ${data.min_jobs} or more planned jobs in this period. Try a longer one.`}
            </p>
          )}
          {noName > 0 && (
            <p className="mt-2 text-[13px] text-ink-3">
              {noName} {noName === 1 ? "job" : "jobs"} in this period {noName === 1 ? "has" : "have"} no doer name in the sheet, so {noName === 1 ? "it counts" : "they count"} for the system only.
            </p>
          )}
          <Few rows={few} min={data.min_jobs} range={range} onJobs={setJobs} />
        </>
      )}
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}

type Range = { week: string; weeks: number };

/** How many are ranked, the best and the weakest one, and who has most jobs late now. */
function ends(rows: Doer[], min: number, onJobs: (f: JobFilter) => void, range: Range): [string, ReactNode, ReactNode][] {
  const [best, weakest] = [rows[0], rows[rows.length - 1]];
  const behind = rows.reduce((a, b) => (b.late_now > a.late_now ? b : a));
  const person = (r: Doer, more: Partial<JobFilter>) => (
    <button className="text-left hover:underline" onClick={() => onJobs({ ...jobsOf(r), title: `${r.doer}: jobs in the period`, ...range, ...more })}>{r.doer}</button>
  );
  const score = (r: Doer) => <><span className="mr-2 font-semibold tabular-nums">{pct(r.score_pct)}</span><GradeChip grade={r.grade} /> <span className="block">{r.department}</span></>;
  const items: [string, ReactNode, ReactNode][] = [["Doers ranked", rows.length, `with ${min} or more planned jobs`], ["Best", person(best, {}), score(best)]];
  if (rows.length > 1) items.push(["Weakest", person(weakest, {}), score(weakest)]);
  items.push(["Most late now", behind.late_now ? person(behind, { title: `${behind.doer}: late now`, late: true, week: undefined, weeks: undefined }) : "—",
    behind.late_now ? `${behind.late_now} open ${behind.late_now === 1 ? "job" : "jobs"} past the Plan date, ${behind.department}` : "Nothing is late"]);
  return items;
}

/** The doer's systems, weakest first; each opens its jobs. */
function Systems({ doer, range, onJobs }: { doer: Doer; range: Range; onJobs: (f: JobFilter) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {doer.systems.map((s) => (
        <button key={s.system_id} className="rounded-lg border border-line px-2 py-1 text-[12.5px] hover:bg-paper"
          onClick={() => onJobs({ ...jobsOf(doer), title: `${doer.doer} in ${s.system}`, system: s.system_id, ...(s.planned ? range : { late: true }) })}>
          {s.system} <span className="font-semibold tabular-nums">{pct(s.score_pct)}</span>
          <span className="text-ink-3">, {s.planned} planned{s.late_now > 0 && `, ${s.late_now} late now`}</span>
        </button>
      ))}
    </div>
  );
}

function Few({ rows, min, range, onJobs }: { rows: Doer[]; min: number; range: Range; onJobs: (f: JobFilter) => void }) {
  if (rows.length === 0) return null;
  return (
    <Section title={`Too few jobs to rank: ${rows.length} ${rows.length === 1 ? "doer" : "doers"}`}
      note={`Fewer than ${min} planned jobs in this period. One job on time would put them at the top, one late job at the bottom.`}>
      <ul className="divide-y divide-line rounded-xl border border-line bg-surface text-[14px]">
        {rows.map((r) => (
          <li key={idOf(r)} className="flex flex-wrap items-baseline justify-between gap-x-4 px-3 py-2">
            <span><span className="font-medium">{r.doer}</span> <span className="text-[12.5px] text-ink-3">{r.department}</span></span>
            <span className="text-[13px] tabular-nums text-ink-2">
              {r.planned > 0 && <button className="hover:underline" onClick={() => onJobs({ ...jobsOf(r), title: `${r.doer}: jobs in the period`, ...range })}>{r.planned} planned, {r.done} done</button>}
              {r.planned > 0 && r.late_now > 0 && ", "}
              {r.late_now > 0 && <button className="font-semibold text-bad hover:underline" onClick={() => onJobs({ ...jobsOf(r), title: `${r.doer}: late now`, late: true })}>{r.late_now} late now</button>}
            </span>
          </li>
        ))}
      </ul>
    </Section>
  );
}
