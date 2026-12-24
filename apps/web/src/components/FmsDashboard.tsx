"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import { ArrowDown, ArrowUp, RefreshCw, Send } from "lucide-react";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { GradeChip, JobsPanel, day, errText, pct, weekLabel, type Grade, type JobFilter, type Score } from "@/components/DepartmentScore";
import { PeriodPicker } from "@/components/PeriodPicker";
import { DepartmentSelect } from "@/components/SideTable";
import { Waiting } from "@/components/Waiting";
import { can, seesAllDepartments, useMe } from "@/lib/access";
import { post, timeAgo } from "@/lib/api";
import { days } from "@/lib/bySystem";
import { boardUrl, change, countJobsUrl, jobKey, trendShape, type Tone } from "@/lib/fmsDashboard";
import { STATE_CLS, STATE_TEXT, type State } from "@/lib/fmsStates";
import { useKept } from "@/lib/useKept";

// ---- types (as GET /api/fms/dashboard sends them) ----------------------------------------

type Line = Score & { grade: Grade; before: number | null; change: number | null; late_now: number; avg_delay: number | null };
type Named = { system: string; system_id: string; department: string; department_id: string };
type Stuck = { late_now: number; days: number };
type Oldest = Named & { stage: string; doer: string; row_no: number; row_key: string; tab: string; plan: string; days: number; link: string };
type Week = { week: string; planned: number; done: number; late: number; pending: number; score_pct: number | null };
type Age = "late_week" | "late_month" | "late_old";
type Doer = { doer: string; department: string; department_id: string; planned: number; done: number; score_pct: number; grade: Grade };
type Problem = Named & { state: State | "dates" | "tabs"; why: string };
type Data = {
  week: string; weeks: number; start: string; end: string; today: string; department: string; departments: { id: string; name: string }[];
  settings: { yellow: number; red: number }; total: Line; trend: Week[];
  now: { due_today: { planned: number; open: number }; done_today: number; this_week: { start: string; planned: number; done: number };
    late_now: number; ages: Record<Age, number> };
  stuck: { systems: (Named & Stuck)[]; stages: (Named & Stuck & { stage: string })[];
    doers: (Stuck & { doer: string; department: string; department_id: string })[]; no_doer: number; oldest: Oldest[] };
  rows: (Line & { name: string; department_id: string; system_id?: string; systems?: number })[];
  people: { low_systems: (Line & Named)[]; low_doers: Doer[]; best_doers: Doer[]; min_jobs: number };
  health: { total: number; states: Record<Exclude<State, "band">, number>; problems: Problem[];
    quiet: (Named & { last_done: string | null; late_now: number })[]; quiet_days: number; last_read_at: number | null };
};
type OnJobs = (f: JobFilter) => void;

const AGAIN = 5 * 60_000; // ms; sheets are read every 15 minutes
const card = "rounded-xl border border-line bg-surface";
const TONE: Record<Tone, string> = { ok: "text-ok", bad: "text-bad", muted: "text-ink-3" };
const share = (part: number, whole: number) => `${whole ? (part / whole) * 100 : 0}%`;
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** The Dashboard tab of the FMS panel: what is and is not happening in every system, on one page.
 *  onAsk: sends a question to Ask FMS; missing for people without Chat. */
export default function FmsDashboard({ onAsk }: { onAsk?: (question: string) => void }) {
  const [weeks, setWeeks] = useState<number>(1);
  const [dept, setDept] = useState("");
  const { data: now, fresh, error, load } = useKept<Data>(boardUrl(weeks, dept));
  const [shown, setShown] = useState<Data | null>(null); // stays, dimmed, while the numbers for other filters come
  if (now && now !== shown) setShown(now);
  const data = now ?? shown;
  const [jobs, setJobs] = useState<JobFilter | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const me = useMe();
  const edit = can(me, "fms", "edit");

  useEffect(() => {
    const t = setInterval(() => document.visibilityState === "visible" && load(), AGAIN);
    return () => clearInterval(t);
  }, [load]);

  async function readSheets() {
    setBusy(true);
    setFailed("");
    try {
      await post("/api/departments/refresh");
      load();
    } catch (e) {
      setFailed(errText(e));
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <Waiting what="the dashboard" error={error} retry={load} />;
  const connected = data.health.last_read_at !== null || data.rows.some((r) => r.planned > 0 || r.late_now > 0);

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <PeriodPicker weeks={weeks} onChange={setWeeks} range={`${day(data.start)} – ${day(data.end)}`} updating={!fresh && !error} />
          <DepartmentSelect departments={data.departments} value={dept} onChange={setDept} className={inputCls.replace("w-full", "w-auto")} />
        </div>
        <div className="flex items-center gap-3 text-[13px] text-ink-3">
          {data.health.last_read_at !== null && <span>Sheets read {timeAgo(data.health.last_read_at)}</span>}
          {edit && seesAllDepartments(me) && (
            <button className={btnGhost} onClick={readSheets} disabled={busy}>
              <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} className={busy ? "animate-spin motion-reduce:animate-none" : ""} /> {busy ? "Reading sheets…" : "Read sheets now"}</span>
            </button>
          )}
        </div>
      </div>
      {failed && <div className="mb-4"><ErrorNote text={failed} /></div>}
      {error && <div className="mb-4"><ErrorNote text={`These are the last numbers. New ones did not come: ${error}`} /></div>}
      <div className={`transition-opacity ${now ? "" : "opacity-50"}`} aria-busy={!now}>
        {connected ? (
          <>
            <ScoreCard data={data} />
            <RightNow data={data} onJobs={setJobs} />
            {onAsk && <Ask onAsk={onAsk} />}
            <StuckPart data={data} onJobs={setJobs} edit={edit} />
            <Rows data={data} onJobs={setJobs} onPick={setDept} />
            <People data={data} onJobs={setJobs} />
          </>
        ) : (
          <p className="mb-8 text-[14px] text-ink-2">No system is connected here yet, so there are no numbers. On the <SystemsLink /> tab press &quot;Connect all sheets&quot;.</p>
        )}
        <Running health={data.health} />
      </div>
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}

function SystemsLink() {
  return <Link className="text-accent hover:underline" href="/fms?tab=systems">Systems</Link>;
}

// ---- the period's score ---------------------------------------------------------------------

function ScoreCard({ data }: { data: Data }) {
  const t = data.total;
  const moved = change(t.change, data.weeks);
  const parts = [
    { name: "On time", n: t.done_on_time, cls: "bg-ok" }, { name: "Done late", n: t.late, cls: "bg-attn" }, { name: "Pending", n: t.pending, cls: "bg-bad" },
  ];
  return (
    <section aria-label="Score" className={`${card} grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]`}>
      <div className="p-4 md:p-5">
        <h2 className="text-[13.5px] text-ink-2">{data.departments.find((d) => d.id === data.department)?.name ?? "All departments"}, score</h2>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="text-[52px] leading-none font-semibold tracking-[-0.02em]">{pct(t.score_pct)}</span>
          <GradeChip grade={t.score_pct === null ? ["none", "No jobs planned"] : t.grade} />
        </div>
        <p className={`mt-2 flex items-center gap-1 text-[13.5px] ${TONE[moved.tone]}`}>
          {moved.tone === "ok" && <ArrowUp size={14} aria-hidden />}{moved.tone === "bad" && <ArrowDown size={14} aria-hidden />}{moved.text}
        </p>
        <p className="mt-5 text-[14px]"><b className="font-semibold">{t.done}</b> of {plural(t.planned, "planned job")} done</p>
        <SplitBar parts={parts} className="mt-2" />
        <ul className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-[13.5px] text-ink-2">
          {parts.map((p) => (
            <li key={p.name} className="flex items-center gap-1.5">
              <span aria-hidden className={`size-2.5 rounded-[3px] ${p.cls}`} />{p.name} <b className="font-semibold text-ink tabular-nums">{p.n}</b>
            </li>
          ))}
        </ul>
        {t.avg_delay !== null && <p className="mt-2.5 text-[13px] text-ink-3">Jobs behind their plan: {days(t.avg_delay)} late on average.</p>}
      </div>
      <Trend data={data} />
    </section>
  );
}

/** One whole in parts, widths by their numbers. The numbers stand beside it as text. */
function SplitBar({ parts, className = "" }: { parts: { name: string; n: number; cls: string }[]; className?: string }) {
  const all = parts.reduce((sum, p) => sum + p.n, 0);
  return (
    <div role="img" aria-label={parts.map((p) => `${p.name} ${p.n}`).join(", ")} className={`flex h-2 gap-0.5 overflow-hidden rounded-full ${all ? "" : "bg-line"} ${className}`}>
      {parts.filter((p) => p.n > 0).map((p) => <span key={p.name} title={`${p.name}: ${p.n}`} className={`min-w-1 ${p.cls}`} style={{ width: share(p.n, all) }} />)}
    </div>
  );
}

function Trend({ data }: { data: Data }) {
  const [at, setAt] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const goodFrom = data.settings.yellow;
  const { ticks, points, lines, good } = trendShape(data.trend, goodFrom);
  const last = points.findLastIndex((p) => p.y !== null);
  const on = at === null ? null : points[at];
  // The last score is written on the side the line does not come from.
  const above = last > 0 && (points[last - 1].y ?? 0) >= (points[last].y ?? 0) && (points[last].y ?? 0) > 15;
  const inPeriod = points.filter((p) => p.week >= data.start);
  const half = 50 / (points.length - 1);
  return (
    <div className="flex min-w-0 flex-col border-t border-line p-4 md:p-5 lg:border-t-0 lg:border-l">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-[13.5px] text-ink-2">Score week by week <span className="text-ink-3">(0 is the best)</span></h2>
        <button className="text-[12.5px] text-ink-3 hover:text-ink hover:underline" onClick={() => setTable(!table)}>{table ? "Show line" : "Show table"}</button>
      </div>
      {table ? (
        <table className="mt-3 w-full text-[13px] tabular-nums">
          <thead className="text-left text-[12px] text-ink-3"><tr>{["Week", "Score", "Planned", "Done", "Late", "Pending"].map((h) => <th key={h} className="py-1 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {[...data.trend].reverse().map((w) => (
              <tr key={w.week} className="border-t border-line">
                <td className="py-1 whitespace-nowrap">{weekLabel(w.week)}</td><td className="font-semibold">{pct(w.score_pct)}</td>
                <td>{w.planned}</td><td>{w.done}</td><td>{w.late}</td><td>{w.pending}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : last < 0 ? <p className="mt-3 text-[13.5px] text-ink-3">No jobs were planned in these weeks.</p> : (
        <div className="mt-4 flex min-h-[170px] flex-1 flex-col">
          <div className="relative mr-3 ml-10 flex-1" onPointerLeave={() => setAt(null)}>
            {data.weeks < points.length && (
              <div aria-hidden className="absolute inset-y-0 rounded-sm bg-accent-soft/70"
                style={{ left: `${Math.max(0, inPeriod[0].x - half)}%`, right: 0 }} />
            )}
            {ticks.map((t, i) => (
              <div key={t} aria-hidden className="absolute inset-x-0 h-px bg-line" style={{ top: share(i, ticks.length - 1) }}>
                <span className="absolute right-full mr-2 -translate-y-1/2 text-[11.5px] text-ink-3 tabular-nums">{t}</span>
              </div>
            ))}
            <div aria-hidden className="absolute inset-x-0 border-t-[1.5px] border-dashed border-ink-3/70" style={{ top: `${good}%` }} />
            <svg aria-hidden viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
              {lines.map((l) => <polyline key={l} points={l} fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />)}
            </svg>
            {on && <div aria-hidden className="absolute inset-y-0 w-px bg-line-strong" style={{ left: `${on.x}%` }} />}
            {points.map((p, i) => p.y !== null && (
              <span key={p.week} aria-hidden style={{ left: `${p.x}%`, top: `${p.y}%` }}
                className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent ring-2 ring-surface ${i === at ? "size-3" : "size-2"}`} />
            ))}
            {at === null && (
              <span aria-hidden className="absolute text-[12.5px] font-semibold tabular-nums"
                style={{ right: `${100 - points[last].x}%`, top: `${points[last].y}%`, transform: `translateY(${above || points[last].y! > 85 ? "-150%" : "50%"})` }}>{pct(points[last].score_pct)}</span>
            )}
            {points.map((p, i) => (
              <button key={p.week} type="button" className="absolute inset-y-0 cursor-default" style={{ left: `${p.x - half}%`, width: `${2 * half}%` }}
                aria-label={`${weekLabel(p.week)}: ${p.score_pct === null ? "no jobs planned" : `score ${pct(p.score_pct)}, ${p.done} of ${p.planned} done, ${p.late} late, ${p.pending} pending`}`}
                onPointerEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)} />
            ))}
            {on && (
              <div aria-hidden className="pointer-events-none absolute top-0 z-10 w-max rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-[12.5px] shadow-md"
                style={on.x > 50 ? { right: `calc(${100 - on.x}% + 10px)` } : { left: `calc(${on.x}% + 10px)` }}>
                <div className="text-[14px] font-semibold">{on.score_pct === null ? "No jobs planned" : pct(on.score_pct)}</div>
                <div className="text-ink-2">{weekLabel(on.week)}</div>
                {on.planned > 0 && <div className="text-ink-3">{on.done} of {on.planned} done, {on.late} late, {on.pending} pending</div>}
              </div>
            )}
          </div>
          <div aria-hidden className="relative mt-1.5 mr-3 ml-10 h-4 text-[11.5px] text-ink-3">
            {points.map((p, i) => (
              <span key={p.week} className={`absolute -translate-x-1/2 whitespace-nowrap ${i % 2 === points.length % 2 ? "max-sm:hidden" : ""}`} style={{ left: `${p.x}%` }}>{day(p.week)}</span>
            ))}
          </div>
        </div>
      )}
      <p className="mt-3 text-[12.5px] text-ink-3">
        {!table && last >= 0 && <><span aria-hidden className="mr-1.5 inline-block w-5 border-t-[1.5px] border-dashed border-ink-3 align-middle" />{goodFrom} or better is Good. </>}
        Older weeks have had more time to finish their late jobs. Scores fixed at week close are in the Weekly report.
      </p>
    </div>
  );
}

// ---- right now --------------------------------------------------------------------------------

const AGES: { id: Age; name: string; cls: string }[] = [
  { id: "late_week", name: "1–7 days", cls: "bg-late-1" }, { id: "late_month", name: "8–30 days", cls: "bg-late-2" },
  { id: "late_old", name: "Over 30 days", cls: "bg-late-3" },
];

function RightNow({ data, onJobs }: { data: Data; onJobs: OnJobs }) {
  const n = data.now;
  const open = (what: string, title: string, total: number) => () => onJobs({ title, dept: data.department, url: countJobsUrl(what, data.department), total });
  return (
    <Section title="Right now" note={`${day(data.today)}, whatever period is chosen above.`}>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-[1fr_1fr_1fr_2.1fr]">
        <Tile label="Due today, still open" value={n.due_today.open} note={n.due_today.planned ? `of ${n.due_today.planned} planned for today` : "Nothing is planned for today"}
          onOpen={open("due_today", "Due today, still open", n.due_today.open)} />
        <Tile label="Marked done today" value={n.done_today} note="with today's date as Actual" onOpen={open("done_today", "Marked done today", n.done_today)} />
        <Tile label="Done this week so far" value={n.this_week.done} note={`of ${n.this_week.planned} planned since ${day(n.this_week.start)}`} className="max-lg:col-span-2" />
        <div className={`${card} p-4 max-lg:col-span-2`}>
          <div className="flex flex-wrap items-baseline gap-x-3">
            <span className="text-[13px] text-ink-2">Late now</span>
            <span className="text-[12.5px] text-ink-3">open, and the Plan date has passed</span>
          </div>
          <Count n={n.late_now} cls={n.late_now ? "text-bad" : ""} onOpen={open("late", "Late now", n.late_now)} />
          <SplitBar parts={AGES.map((a) => ({ ...a, n: n.ages[a.id] }))} className="mt-2" />
          <ul className="mt-1.5 flex flex-wrap gap-x-4 text-[13px] text-ink-2">
            {AGES.map((a) => (
              <li key={a.id}>
                <button className="flex min-h-9 items-center gap-1.5 enabled:hover:underline" disabled={!n.ages[a.id]} onClick={open(a.id, `Late now: ${a.name.toLowerCase()}`, n.ages[a.id])}>
                  <span aria-hidden className={`size-2.5 rounded-[3px] ${a.cls}`} />{a.name} <b className="font-semibold text-ink tabular-nums">{n.ages[a.id]}</b>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Section>
  );
}

function Count({ n, cls = "", onOpen }: { n: number; cls?: string; onOpen?: () => void }) {
  const size = `mt-1 block text-[28px] leading-tight font-semibold ${cls}`;
  return onOpen && n > 0 ? <button className={`${size} hover:underline`} onClick={onOpen}>{n}</button> : <span className={size}>{n}</span>;
}

function Tile({ label, value, note, onOpen, className = "" }: { label: string; value: number; note: string; onOpen?: () => void; className?: string }) {
  return (
    <div className={`${card} p-4 ${className}`}>
      <div className="text-[13px] text-ink-2">{label}</div>
      <Count n={value} onOpen={onOpen} />
      <div className="mt-1 text-[12.5px] text-ink-3">{note}</div>
    </div>
  );
}

function Ask({ onAsk }: { onAsk: (question: string) => void }) {
  const [q, setQ] = useState("");
  function send(e: FormEvent) {
    e.preventDefault();
    if (q.trim()) onAsk(q.trim());
  }
  return (
    <form onSubmit={send} className="mt-3 flex gap-2">
      <input className={inputCls} aria-label="Ask about your systems" placeholder="Ask anything else, e.g. which orders wait for dispatch?" value={q} onChange={(e) => setQ(e.target.value)} maxLength={1000} />
      <button className={`${btnPrimary} inline-flex flex-none items-center gap-1.5`} disabled={!q.trim()}><Send size={14} aria-hidden /> Ask FMS</button>
    </form>
  );
}

// ---- where work is stuck -------------------------------------------------------------------------

function StuckPart({ data, onJobs, edit }: { data: Data; onJobs: OnJobs; edit: boolean }) {
  const s = data.stuck;
  if (data.now.late_now === 0) return <Section title="Where work is stuck"><p className="text-[14px] text-ok">Nothing is late now.</p></Section>;
  const late = (title: string, f: Omit<JobFilter, "title">) => () => onJobs({ ...f, title: `${title}: late now`, late: true });
  return (
    <Section title="Where work is stuck" note="Late now, from any week. Press a line to see its jobs.">
      <div className="grid gap-3 lg:grid-cols-3">
        <StuckList title="Systems with the most late jobs" rows={s.systems.map((r) => ({
          key: r.system_id, name: r.system, sub: r.department, ...r, open: late(r.system, { dept: r.department_id, system: r.system_id }) }))} />
        <StuckList title="Stages with the most late jobs" rows={s.stages.map((r) => ({
          key: `${r.system_id}|${r.stage}`, name: r.stage, sub: r.system, ...r, open: late(`${r.system}, ${r.stage}`, { dept: r.department_id, system: r.system_id, stage: r.stage }) }))} />
        <StuckList title="Doers with the most late jobs" rows={s.doers.map((r) => ({
          key: `${r.department_id}|${r.doer}`, name: r.doer, sub: r.department, ...r, open: late(r.doer, { dept: r.department_id, doer: r.doer }) }))}
          foot={<>
            {s.no_doer > 0 && <p>{plural(s.no_doer, "late job has", "late jobs have")} no doer name in the sheet.</p>}
            {edit && <p><Link className="text-accent hover:underline" href="/fms?tab=reminders">Send them reminders</Link></p>}
          </>} />
      </div>
      <div className={`${card} mt-3`}>
        <h3 className="border-b border-line px-4 py-2.5 text-[13.5px] font-semibold">Waiting the longest</h3>
        <ul className="divide-y divide-line text-[14px]">
          {s.oldest.map((j) => (
            <li key={`${j.system_id}|${j.tab}|${j.row_no}|${j.stage}`} className="grid gap-x-4 px-4 py-2.5 md:grid-cols-[80px_minmax(0,1.2fr)_minmax(0,1fr)_170px]">
              <span className="font-semibold text-bad tabular-nums">{days(j.days)}</span>
              <span className="min-w-0"><span className="font-medium">{j.system}</span>, {j.stage}</span>
              <span className="min-w-0 break-words text-ink-2">{jobKey(j)} · {j.doer || "no doer name"}</span>
              <span className="text-[13px] text-ink-3 md:text-right">Plan {day(j.plan)}{j.link && <> · <a className="text-accent hover:underline" href={j.link} target="_blank" rel="noreferrer">Open sheet</a></>}</span>
            </li>
          ))}
        </ul>
      </div>
    </Section>
  );
}

type StuckRow = Stuck & { key: string; name: string; sub: string; open: () => void };

function StuckList({ title, rows, foot }: { title: string; rows: StuckRow[]; foot?: ReactNode }) {
  const most = Math.max(1, ...rows.map((r) => r.late_now));
  return (
    <div className={`${card} flex min-w-0 flex-col p-4`}>
      <h3 className="text-[13.5px] font-semibold">{title}</h3>
      <ul className="mt-2 space-y-1">
        {rows.map((r) => (
          <li key={r.key}>
            <button className="group w-full rounded-md py-1 text-left" onClick={r.open} title={`Longest wait: ${days(r.days)}`}>
              <span className="flex items-baseline justify-between gap-3 text-[14px]">
                <span className="truncate font-medium group-hover:underline">{r.name}</span><span className="font-semibold tabular-nums">{r.late_now}</span>
              </span>
              <span aria-hidden className="mt-1 block h-1.5 rounded-r bg-late-2" style={{ width: share(r.late_now, most) }} />
              <span className="mt-1 flex justify-between gap-3 text-[12.5px] text-ink-3"><span className="truncate">{r.sub}</span><span className="flex-none">up to {days(r.days)}</span></span>
            </button>
          </li>
        ))}
        {rows.length === 0 && <li className="text-[13.5px] text-ink-3">None</li>}
      </ul>
      {foot && <div className="mt-auto space-y-1 pt-3 text-[13px] text-ink-2">{foot}</div>}
    </div>
  );
}

// ---- side by side ----------------------------------------------------------------------------------

function Moved({ points }: { points: number | null }) {
  if (points === null || Math.abs(points) < 0.05) return <span className="text-ink-3">{points === null ? "—" : "same"}</span>;
  const Icon = points > 0 ? ArrowUp : ArrowDown;
  return (
    <span className={`inline-flex items-center gap-0.5 tabular-nums ${points > 0 ? "text-ok" : "text-bad"}`}>
      <Icon size={13} aria-hidden />{Math.abs(points).toFixed(1)}<span className="sr-only">{points > 0 ? " better" : " worse"}</span>
    </span>
  );
}

/** The departments; for one department its systems. */
function Rows({ data, onJobs, onPick }: { data: Data; onJobs: OnJobs; onPick: (dept: string) => void }) {
  const one = Boolean(data.department);
  if (data.rows.length === 0) return null;
  const td = "px-3 py-2 tabular-nums";
  const heads = [one ? "System" : "Department", "Score", "Change", "Planned", "Done", "Late", "Pending", "Late now"];
  return (
    <Section title={one ? "Its systems" : "Departments"}
      note={one ? "Lowest score first." : "Lowest score first. Press a department to see this whole page for it."}>
      <div className={`${card} overflow-x-auto`}>
        <table className="w-full min-w-[720px] text-[14px]">
          <thead className="border-b border-line text-left text-[12.5px] text-ink-3"><tr>{heads.map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {data.rows.map((r) => {
              const who = { dept: r.department_id, system: r.system_id };
              return (
                <tr key={r.system_id ?? r.department_id} className="border-b border-line last:border-0">
                  <td className="px-3 py-2">
                    {one ? <span className="font-medium">{r.name}</span>
                      : <button className="text-left font-medium hover:underline" onClick={() => onPick(r.department_id)}>{r.name}</button>}
                    {!one && <span className="ml-1.5 text-[12.5px] text-ink-3">{plural(r.systems ?? 0, "system")}</span>}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{r.score_pct === null ? <span className="text-ink-3">Nothing planned</span>
                    : <><span className="mr-2 inline-block min-w-14 font-semibold tabular-nums">{pct(r.score_pct)}</span><GradeChip grade={r.grade} /></>}</td>
                  <td className="px-3 py-2"><Moved points={r.change} /></td>
                  <td className={td}>{r.planned > 0
                    ? <button className="hover:underline" onClick={() => onJobs({ ...who, title: `${r.name}: jobs in the period`, week: data.start, weeks: data.weeks })}>{r.planned}</button> : 0}</td>
                  <td className={td}>{r.done}</td><td className={td}>{r.late}</td><td className={td}>{r.pending}</td>
                  <td className={td}>{r.late_now > 0
                    ? <button className="font-semibold text-bad hover:underline" onClick={() => onJobs({ ...who, title: `${r.name}: late now`, late: true })}>{r.late_now}</button> : 0}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function People({ data, onJobs }: { data: Data; onJobs: OnJobs }) {
  const p = data.people;
  if (p.low_systems.length + p.low_doers.length + p.best_doers.length === 0) return null;
  const range = { week: data.start, weeks: data.weeks };
  const doer = (r: Doer) => ({ key: `${r.department_id}|${r.doer}`, name: r.doer, sub: r.department, ...r,
    open: () => onJobs({ ...range, title: `${r.doer}: jobs in the period`, dept: r.department_id, doer: r.doer }) });
  return (
    <Section title="Who is doing well, and who is not" note={`Score of the period, for those with at least ${p.min_jobs} planned jobs.`}>
      <div className="grid gap-3 lg:grid-cols-3">
        <ScoreList title="Lowest systems" tab="bysystem" all="All systems" rows={p.low_systems.map((r) => ({ key: r.system_id, name: r.system, sub: r.department, ...r,
          open: () => onJobs({ ...range, title: `${r.system}: jobs in the period`, dept: r.department_id, system: r.system_id }) }))} />
        <ScoreList title="Lowest doers" tab="bydoer" all="All doers" rows={p.low_doers.map(doer)} />
        <ScoreList title="Best doers" tab="bydoer" all="All doers" rows={p.best_doers.map(doer)} />
      </div>
    </Section>
  );
}

function ScoreList({ title, rows, tab, all }: {
  title: string; tab: string; all: string;
  rows: { key: string; name: string; sub: string; planned: number; done: number; score_pct: number | null; grade: Grade; open: () => void }[];
}) {
  return (
    <div className={`${card} flex min-w-0 flex-col p-4`}>
      <h3 className="text-[13.5px] font-semibold">{title}</h3>
      <ul className="mt-1 divide-y divide-line">
        {rows.map((r) => (
          <li key={r.key}>
            <button className="group flex w-full items-center justify-between gap-3 py-2 text-left" onClick={r.open}>
              <span className="min-w-0"><span className="block truncate text-[14px] font-medium group-hover:underline">{r.name}</span>
                <span className="block truncate text-[12.5px] text-ink-3">{r.sub}, {r.done} of {r.planned} done</span></span>
              <span className="flex flex-none items-center gap-2 text-[14px] font-semibold tabular-nums">{pct(r.score_pct)} <GradeChip grade={r.grade} /></span>
            </button>
          </li>
        ))}
        {rows.length === 0 && <li className="py-2 text-[13.5px] text-ink-3">Nobody in this period</li>}
      </ul>
      <p className="mt-auto pt-3 text-[13px]"><Link className="text-accent hover:underline" href={`/fms?tab=${tab}`}>{all}</Link></p>
    </div>
  );
}

// ---- are the systems running ---------------------------------------------------------------------------

const PROBLEM: Record<string, [string, string]> = {
  dates: ["Dates to fix", "bg-attn-soft text-attn"], tabs: ["Tabs to decide", "bg-attn-soft text-attn"],
};
const BARS: { states: Exclude<State, "band">[]; name: string; cls: string }[] = [
  { states: ["juda"], name: "Connected and read", cls: "bg-ok" }, { states: ["setup_baaki"], name: "Setup pending", cls: "bg-attn" },
  { states: ["login_gaya", "sheet_nahi_khuli", "layout_badla"], name: "Can't be read", cls: "bg-bad" }, { states: ["sirf_link"], name: "Not scored, link only", cls: "bg-line-strong" },
];

function Running({ health: h }: { health: Data["health"] }) {
  if (h.total === 0) return null;
  const parts = BARS.map((b) => ({ ...b, n: b.states.reduce((sum, s) => sum + h.states[s], 0) }));
  return (
    <Section title="Are the systems running" note={`${plural(h.total, "system")} rolled out in the company list.`}>
      <div className={`${card} p-4`}>
        <SplitBar parts={parts} />
        <ul className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-[13.5px] text-ink-2">
          {parts.map((p) => <li key={p.name} className="flex items-center gap-1.5"><span aria-hidden className={`size-2.5 rounded-[3px] ${p.cls}`} />{p.name} <b className="font-semibold text-ink tabular-nums">{p.n}</b></li>)}
        </ul>
      </div>
      <div className="mt-3 grid items-start gap-3 lg:grid-cols-2">
        <Listed title="Need a person" none="Every connected sheet is read, and nothing waits for setup." rows={h.problems.map((p) => {
          const [text, cls] = PROBLEM[p.state] ?? [STATE_TEXT[p.state as State], STATE_CLS[p.state as State]];
          return { key: p.system_id, name: p.system, sub: p.department, side: <span className={`rounded-full px-2 py-0.5 text-[12px] font-medium whitespace-nowrap ${cls}`}>{text}</span>, note: p.why };
        })} foot={<>Set them right on the <SystemsLink /> tab.</>} />
        <Listed title={`Nothing marked done for ${h.quiet_days} days`} none={`Work was marked done in every connected system in the last ${h.quiet_days} days.`} rows={h.quiet.map((q) => ({
          key: q.system_id, name: q.system, sub: q.department, note: q.late_now ? `${plural(q.late_now, "late job")} waiting in it.` : "No late jobs in it.",
          side: <span className="text-[13px] whitespace-nowrap text-ink-2">{q.last_done ? `Last on ${day(q.last_done)}` : "Never"}</span> }))}
          foot="Either nobody works in these systems, or nobody fills in the Actual date." />
      </div>
    </Section>
  );
}

const FEW = 6;

function Listed({ title, none, rows, foot }: { title: string; none: string; rows: { key: string; name: string; sub: string; side: ReactNode; note: string }[]; foot: ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <div className={`${card} p-4`}>
      <h3 className="text-[13.5px] font-semibold">{title}{rows.length > 0 && <span className="font-normal text-ink-3"> ({rows.length})</span>}</h3>
      {rows.length === 0 ? <p className="mt-2 text-[13.5px] text-ok">{none}</p> : (
        <>
          <ul className="mt-1 divide-y divide-line">
            {rows.slice(0, all ? rows.length : FEW).map((r) => (
              <li key={r.key} className="py-2.5">
                <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                  <span className="min-w-0 text-[14px]"><span className="font-medium">{r.name}</span> <span className="text-[12.5px] text-ink-3">{r.sub}</span></span>{r.side}
                </div>
                <p className="mt-0.5 text-[13px] break-words text-ink-2">{r.note}</p>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[13px] text-ink-2">
            {rows.length > FEW && <button className="mr-3 font-medium hover:text-ink hover:underline" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
            {foot}
          </p>
        </>
      )}
    </div>
  );
}
