"use client";

import { Fragment, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowDown, ArrowUp, ArrowUpRight, ChevronRight, RefreshCw, Send } from "lucide-react";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { GradeChip, JobsPanel, addDays, day, errText, pct, weekLabel, type Grade, type JobFilter, type Score } from "@/components/DepartmentScore";
import HowItWorks from "@/components/HowItWorks";
import { SheetsMatch, SystemMatch } from "@/components/OwnScore";
import { Num, card } from "@/components/Num";
import { PeriodPicker } from "@/components/PeriodPicker";
import { DepartmentSelect } from "@/components/SideTable";
import { Waiting } from "@/components/Waiting";
import { can, seesAllDepartments, useMe } from "@/lib/access";
import { post, timeAgo } from "@/lib/api";
import { days } from "@/lib/bySystem";
import { boardUrl, byName, change, countJobsUrl, crumbs, datesFault, jobKey, minusText, pageUrl, placeOf, plural, sortLines, trendShape, type Days, type Go, type How, type JobsOf, type Match, type Matches, type OnCount, type Period, type Place, type Tone } from "@/lib/fmsDashboard";
import { STATE_CLS, STATE_TEXT, type State } from "@/lib/fmsStates";
import { useKept } from "@/lib/useKept";

// ---- types (as GET /api/fms/dashboard sends them) ----------------------------------------

type Line = Score & { minus: number; minus_points?: number | null; grade: Grade; before?: number | null; change?: number | null; late_now: number; avg_delay: number | null };
type Named = { system: string; system_id: string; department: string; department_id: string };
type Row = Line & { name: string; department_id: string; department?: string; system_id?: string; system?: string; systems?: number; stage?: string; doer?: string;
  about?: string; how?: string; when?: string; no?: number; doers?: Row[] };
type Stuck = { late_now: number; days: number };
type Task = Named & { stage: string; doer: string; row_no: number; row_key: string; tab: string; plan: string; actual: string | null; days: number; link: string };
type Week = { week: string; planned: number; done: number; late: number; pending: number; score_pct: number | null };
type Age = "late_week" | "late_month" | "late_old";
type Doer = { doer: string; department: string; department_id: string; planned: number; done: number; score_pct: number; grade: Grade };
type Problem = Named & { state: State | "dates" | "tabs"; why: string };
type Level = "all" | "department" | "system" | "doer";
type Data = {
  week: string; weeks: number; start: string; end: string; today: string; departments: { id: string; name: string }[];
  level: Level; department: string; system: string; doer: string; names: { department: string; system: string; doer: string };
  settings: { yellow: number; red: number }; total: Line & { not_done_pct: number | null; not_on_time_pct: number | null }; trend: Week[];
  match: Match | Matches | null;
  sheet: { link: string; last_read_at: number | null; last_error: string } | null; how: How | null;
  tables: { departments?: Row[]; systems?: Row[]; doers?: Row[]; stages?: Row[] };
  now: { due_today: { planned: number; open: number }; done_today: number; this_week: { start: string; planned: number; done: number };
    late_now: number; ages: Record<Age, number> };
  stuck: { systems: (Named & Stuck)[]; stages: (Named & Stuck & { stage: string })[];
    doers: (Stuck & { doer: string; department: string; department_id: string })[]; no_doer: number };
  tasks: { stuck: Task[]; delayed: Task[] };
  people: { low_systems: (Line & Named)[]; low_doers: Doer[]; best_doers: Doer[]; min_jobs: number };
  health: { total: number; states: Record<Exclude<State, "band">, number>; problems: Problem[];
    quiet: (Named & { last_done: string | null; late_now: number })[]; quiet_days: number; last_read_at: number | null };
};

const AGAIN = 5 * 60_000; // ms; sheets are read every 15 minutes
const TONE: Record<Tone, string> = { ok: "text-ok", bad: "text-bad", muted: "text-ink-3" };
/** The period the numbers are of, as the server says it. */
const periodOf = (data: Data): Days => data.weeks || { start: data.start, end: data.end };
const share = (part: number, whole: number) => `${whole ? (part / whole) * 100 : 0}%`;

/** The Dashboard tab of the FMS panel. All departments are on top. A department opens a box below it with its systems, and a
 *  system one with its doers, stage by stage, so nobody has to leave the page. Each of them, and each doer, also has a page of
 *  its own with everything about it; every page has its own address, so Back works.
 *  onAsk: sends a question to Ask FMS; missing for people without Chat. */
export default function FmsDashboard({ onAsk }: { onAsk?: (question: string) => void }) {
  const place = placeOf(useSearchParams());
  const [period, setPeriod] = useState<Period>("month"); // the days the company scores
  const { data: now, fresh, error, load } = useKept<Data>(boardUrl(period, place));
  const [turn, setTurn] = useState(0); // the open boxes ask again when it changes
  const [shown, setShown] = useState<Data | null>(null); // stays, dimmed, while the numbers of the next place come
  if (now && now !== shown) setShown(now);
  const data = now ?? (error ? null : shown);
  const [jobs, setJobs] = useState<JobFilter | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const top = useRef<HTMLDivElement>(null);
  const me = useMe();
  const edit = can(me, "fms", "edit");

  useEffect(() => {
    const t = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      load();
      setTurn((n) => n + 1);
    }, AGAIN);
    return () => clearInterval(t);
  }, [load]);

  const go: Go = (to) => {
    window.history.pushState(null, "", pageUrl(to));
    top.current?.focus({ preventScroll: true }); // what was pressed is gone
    top.current?.scrollIntoView();
  };
  const count: OnCount = (what, title, total, where) => setJobs({ title, dept: where.dept ?? "", url: countJobsUrl(what, period, where), total });

  async function readSheets() {
    setBusy(true);
    setFailed("");
    try {
      await post("/api/departments/refresh");
      load();
      setTurn((n) => n + 1);
    } catch (e) {
      setFailed(errText(e));
    } finally {
      setBusy(false);
    }
  }

  if (!data) {
    return (
      <div ref={top} tabIndex={-1} className="outline-none">
        {place.dept && <button className={`${btnGhost} mb-4`} onClick={() => go({})}>All departments</button>}
        <Waiting what="the dashboard" error={error} retry={load} />
      </div>
    );
  }
  const { level, tables } = data;
  const here: Place = { dept: data.department || undefined, system: data.system || undefined, doer: data.doer || undefined };
  const connected = data.health.last_read_at !== null || data.total.planned > 0 || data.total.late_now > 0;
  const table = { data, count, go };
  const box = { period, turn, count, go };
  const doerSystemBox = (r: Row) => <DoerSystemBox {...box} place={{ dept: r.department_id, system: r.system_id, doer: data.doer }} />;
  const systemBox = (r: Row) => <SystemBox {...box} place={{ dept: r.department_id, system: r.system_id }} />;

  return (
    <div ref={top} tabIndex={-1} className="scroll-mt-4 [overflow-anchor:none] outline-none">
      <Path data={data} go={go} />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <PeriodPicker weeks={typeof period === "number" ? period : 0} onChange={setPeriod} month={{ on: period === "month", onPick: () => setPeriod("month") }} range="" />
          <Dates key={`${data.start}|${data.end}`} data={data} onChange={setPeriod} />
          <DepartmentSelect departments={data.departments} value={data.department} onChange={(dept) => go(dept ? { dept } : {})} className={inputCls.replace("w-full", "w-auto")} />
        </div>
        <div className="flex items-center gap-3 text-[13px] text-ink-3">
          {data.health.last_read_at !== null && <span>{level === "system" ? "Sheet" : "Sheets"} read {timeAgo(data.health.last_read_at)}{!fresh && !error && ", updating…"}</span>}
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
        {level === "system" && <SystemNotes data={data} />}
        {!connected ? (
          data.how ? <HowItWorks how={data.how} here={here} count={count} go={go} /> : <p className="mb-8 text-[14px] text-ink-2">No system is connected here yet, so there are no numbers. On the <SystemsLink /> tab press &quot;Connect all sheets&quot;.</p>
        ) : (
          <>
            {level === "all"
              ? <Numbers {...table} title="Departments" first="Department" rows={tables.departments ?? []} total words
                  inside={(r) => <DepartmentBox {...box} place={{ dept: r.department_id }} />}
                  note="Lowest score first. Press a department to open its systems below it, and a system to open its doers, stage by stage." />
              : <ScoreCard data={data} here={here} count={count} />}
            {level === "system" && <SystemMatch key={data.system} match={data.match as Match | null} system={data.system} edit={edit} onChecked={load} />}
            {data.how && <HowItWorks how={data.how} here={here} count={count} go={go} />}
            {level === "all" && <DoersTable {...table} box={box} />}
            {level !== "all" && tables.systems && (
              <Numbers {...table} title={level === "doer" ? "Systems they work in" : "Systems"} first="System" rows={tables.systems} words
                inside={level === "department" ? systemBox : doerSystemBox} minus={level === "doer"} points={level === "doer"}
                note={level === "doer" ? "Lowest score first. Press a system to open this doer's stages below it." : "Lowest score first. Press a system to open its doers below it, stage by stage."} />
            )}
            {level === "system" && <DoersTable {...table} box={box} />}
            <Tasks data={data} here={here} count={count} go={go} />
            {level === "department" && <DoersTable {...table} box={box} />}
            {tables.stages && <Numbers {...table} title="Stages" first="Stage" rows={tables.stages} few />}
            {level === "all" && <People data={data} go={go} />}
            {level === "all" && <div className="mt-10"><ScoreCard data={data} here={here} count={count} /></div>}
            <RightNow data={data} here={here} count={count} />
            {onAsk && <Ask onAsk={onAsk} />}
            {(level === "all" || level === "department") && <StuckPart data={data} count={count} edit={edit} />}
          </>
        )}
        {(level === "all" || level === "department") && <SheetsMatch match={data.match as Matches | null} go={go} />}
        {(level === "all" || level === "department") && <Running health={data.health} />}
      </div>
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}

function SystemsLink() {
  return <Link className="text-accent hover:underline" href="/fms?tab=systems">Systems</Link>;
}

/** Where the page is, from all departments down; each step above can be pressed. */
function Path({ data, go }: { data: Data; go: Go }) {
  const path = crumbs(data);
  if (path.length === 0) return null;
  return (
    <nav aria-label="Path" className="mb-4">
      <ol className="flex flex-wrap items-center gap-x-1 text-[15px]">
        {path.map((c, i) => i < path.length - 1 ? (
          <li key={i} className="flex items-center gap-1">
            <button className="min-h-9 text-accent hover:underline" onClick={() => go(c.place)}>{c.name}</button><ChevronRight size={15} aria-hidden className="text-ink-3" />
          </li>
        ) : <li key={i} aria-current="page" className="font-semibold">{c.name}</li>)}
      </ol>
    </nav>
  );
}

/** The first and last day of the numbers, picked by hand. */
function Dates({ data, onChange }: { data: Data; onChange: (period: Period) => void }) {
  const [start, setStart] = useState(data.start);
  const [end, setEnd] = useState(data.end);
  const [fault, setFault] = useState("");
  const id = useId();
  function show(e: FormEvent) {
    e.preventDefault();
    const wrong = datesFault(start, end, data.today);
    setFault(wrong);
    if (!wrong) onChange({ start, end });
  }
  const field = (name: string, value: string, set: (v: string) => void) => (
    <label className="flex items-center gap-1.5 text-[13px] text-ink-3">{name}
      <input type="date" className={`${inputCls.replace("w-full", "w-auto")} py-1!`} value={value} min="2000-01-01" max={data.today} aria-describedby={fault ? id : undefined}
        onChange={(e) => { set(e.target.value); setFault(""); }} />
    </label>
  );
  return (
    <form noValidate onSubmit={show} aria-label="Pick dates" className="flex flex-wrap items-center gap-2">
      {field("From", start, setStart)}{field("To", end, setEnd)}
      <button className={btnGhost} disabled={start === data.start && end === data.end}>Show</button>
      {fault && <p id={id} role="alert" className="w-full text-[13px] text-bad">{fault}</p>}
    </form>
  );
}

/** What stands in the way of one system's numbers, and its sheet. */
function SystemNotes({ data }: { data: Data }) {
  const { problems, quiet, quiet_days } = data.health;
  return (
    <div className="mb-4 space-y-2 text-[13.5px]">
      {data.sheet?.link && <p><a className="text-accent hover:underline" href={data.sheet.link} target="_blank" rel="noreferrer">Open its sheet</a></p>}
      {problems.map((p) => <p key={p.state} className="rounded-lg bg-attn-soft px-4 py-2.5 text-attn">{p.why || STATE_TEXT[p.state as State]} Set it right on the <SystemsLink /> tab.</p>)}
      {quiet.map((q) => (
        <p key={q.system_id} className="rounded-lg bg-attn-soft px-4 py-2.5 text-attn">
          Nothing was marked done in this system for {quiet_days} days{q.last_done ? `, last on ${day(q.last_done)}` : ""}. Either nobody works in it, or nobody fills in the Actual date.
        </p>
      ))}
    </div>
  );
}

// ---- the numbers, line by line ---------------------------------------------------------------

/** The counts every line has, in the company's words, and what the server calls their jobs. */
const COUNTS: { key: "planned" | "done" | "done_on_time" | "late" | "pending" | "late_now" | "minus"; what: string; name: string; mark?: string; warn?: boolean }[] = [
  { key: "planned", what: "planned", name: "Planned" }, { key: "done", what: "done", name: "Actual" },
  { key: "done_on_time", what: "on_time", name: "On time", mark: "bg-ok" }, { key: "late", what: "delayed", name: "Delayed", mark: "bg-attn" },
  { key: "pending", what: "pending", name: "Pending", mark: "bg-bad" }, { key: "late_now", what: "late", name: "Overdue", warn: true },
];
/** The jobs that cost score: not done, or done late. */
const MINUS: (typeof COUNTS)[number] = { key: "minus", what: "minus", name: "Minus tasks", warn: true };
const FEW_LINES = 10;

type TableProps = { data: Data; count: OnCount; go: Go };
type BoxProps = { place: Place; period: Period; turn: number; count: OnCount; go: Go };

/** The box under a department: its systems. Each opens its own box. */
function DepartmentBox(props: BoxProps) {
  return (
    <Box {...props} what="its systems" page="Everything about this department">
      {(data) => <Lines data={data} count={props.count} go={props.go} first="System" rows={data.tables.systems ?? []} none="No system of this department is connected yet."
        inside={(r) => <SystemBox {...props} place={{ dept: r.department_id, system: r.system_id }} />} />}
    </Box>
  );
}

/** The box under a system: its stages in the order of the sheet, each with its doers. */
function SystemBox(props: BoxProps) {
  return (
    <Box {...props} what="its doers" page="Everything about this system">
      {(data) => <Lines data={data} count={props.count} go={props.go} first="Stage and doer" withDoers none="Nobody had work planned here in this period."
        rows={inOrder(data.tables.stages)} />}
    </Box>
  );
}

/** The box under a doer: the systems they have tasks in, and what each took from their score. */
function DoerBox(props: BoxProps) {
  return (
    <Box {...props} what="their systems" page="Everything about this doer">
      {(data) => (
        <>
          <p className="mb-3 max-w-[80ch] text-[13px] text-ink-2">{minusText(data.total)}</p>
          <Lines data={data} count={props.count} go={props.go} first="System" rows={data.tables.systems ?? []} minus points
            inside={(r) => <DoerSystemBox {...props} place={{ ...props.place, system: r.system_id }} />} />
        </>
      )}
    </Box>
  );
}

/** The box under one of a doer's systems: their stages in it. */
function DoerSystemBox(props: BoxProps) {
  return (
    <Box {...props} what="their stages">
      {(data) => <Lines data={data} count={props.count} go={props.go} first="Stage" rows={inOrder(data.tables.stages)} minus />}
    </Box>
  );
}

/** Stages as they follow each other in the sheet. */
const inOrder = (stages: Row[] = []) => [...stages].sort((a, b) => (a.no ?? 0) - (b.no ?? 0));

/** What a pressed line opens below itself: the same numbers one step down, asked for when it is opened. */
function Box({ place, period, turn, go, what, page, children }: BoxProps & { what: string; page?: string; children: (data: Data) => ReactNode }) {
  const { data: now, error, load } = useKept<Data>(boardUrl(period, place), turn);
  const [shown, setShown] = useState<Data | null>(null); // stays, dimmed, while another period's numbers come
  if (now && now !== shown) setShown(now);
  const data = now ?? (error ? null : shown);
  if (!data) return <Waiting what={what} error={error} retry={load} />;
  return (
    <div className={`transition-opacity ${now ? "" : "opacity-50"}`} aria-busy={!now}>
      {error && <div className="mb-3"><ErrorNote text={`These are the last numbers. New ones did not come: ${error}`} /></div>}
      {children(data)}
      {page && <button className="mt-2 inline-flex min-h-7 items-center gap-1 text-[13px] text-accent hover:underline" onClick={() => go(place)}>{page} <ArrowUpRight size={13} aria-hidden /></button>}
    </div>
  );
}

/** The doers of the place, each with one score; a pressed one opens their systems below. */
function DoersTable({ box, ...props }: TableProps & { box: Omit<BoxProps, "place"> }) {
  const [find, setFind] = useState("");
  const every = props.data.tables.doers ?? [];
  const rows = byName(every, find);
  return (
    <Numbers {...props} title="Doers" first="Doer" rows={rows} few words={props.data.level === "system"} none={find ? "No doer with this name." : undefined}
      note="The weakest first. Press a doer to open the systems they have tasks in, and how many tasks cost them score in each."
      tools={every.length > FEW_LINES && <input type="search" className={`${inputCls} mb-3 md:max-w-72`} aria-label="Find a doer" placeholder="Find a doer" value={find} onChange={(e) => setFind(e.target.value)} />}
      inside={(r) => (r.doer ? <DoerBox {...box} place={{ dept: r.department_id, doer: r.doer }} /> : null)} />
  );
}

type LinesProps = TableProps & { first: string; rows: Row[]; few?: boolean; total?: boolean; withDoers?: boolean; minus?: boolean; points?: boolean; inside?: (r: Row) => ReactNode; none?: string };

/** A part of the page with its lines of numbers. words: say below what the columns mean. */
function Numbers({ title, note, words, tools, ...lines }: LinesProps & { title: string; note?: string; words?: boolean; tools?: ReactNode }) {
  const n = lines.rows.length;
  return (
    <Section title={`${title}${lines.total || n === 0 ? "" : ` (${n})`}`} note={n || tools ? note : undefined}>
      {tools}
      <Lines {...lines} />
      {words && n > 0 && <Words />}
    </Section>
  );
}

/** One line per department, system, doer or stage with all its numbers. Each number opens its jobs. On a phone a line is a card.
 *  withDoers: each stage's doers are lines under it. few: show the first lines only until asked; total: a last line for all of
 *  them; minus: also how many jobs cost score, points: and how much of the doer's score; inside: what a pressed line opens
 *  below itself, instead of going to its page (a line without a doer's name opens nothing); none: said when there are no lines. */
function Lines({ data, count, go, first, rows, few, total, withDoers, minus, points, inside, none = "Nobody had work planned here in this period." }: LinesProps) {
  const [open, setOpen] = useState<string[]>([]); // the lines with an open box
  const id = useId();
  const [sort, setSort] = useState<{ key: keyof Row; down: boolean } | null>(null); // null: as the server sends them
  const [all, setAll] = useState(false);
  if (rows.length === 0) return <p className="text-[14px] text-ink-2">{none}</p>;
  const moved = rows[0].change !== undefined && !minus;
  const counts = minus ? [...COUNTS, MINUS] : COUNTS;
  const period = periodOf(data);
  const sorted = sort ? sortLines(rows, sort.key, sort.down) : rows;
  const visible = few && !all ? sorted.slice(0, FEW_LINES) : sorted;
  const heads: { key: keyof Row; name: string }[] = [{ key: "name", name: first }, { key: "score_pct", name: "Score" }, ...(moved ? [{ key: "change" as const, name: "Change" }] : []), ...counts, ...(points ? [{ key: "minus_points" as const, name: "Minus points" }] : [])];
  const press = (key: keyof Row) => setSort(sort?.key === key ? { key, down: !sort.down } : { key, down: key !== "name" && key !== "score_pct" && key !== "change" && key !== "minus_points" });

  /** The place a line opens, and the place whose jobs its numbers are. */
  function placesOf(r: Row): { open?: Place; jobs?: JobsOf } {
    const dept = r.department_id;
    if (r.stage !== undefined) return { jobs: { dept, system: r.system_id, stage: r.stage, doer: data.doer || undefined } };
    if (r.doer !== undefined) return r.doer ? { open: { dept, doer: r.doer }, jobs: { dept, system: data.system || undefined, doer: r.doer } } : {}; // jobs without a name are nobody's
    if (r.system_id) return { open: { dept, system: r.system_id }, jobs: { dept, system: r.system_id, doer: data.doer || undefined } };
    return { open: { dept }, jobs: { dept } };
  }

  const toggle = (key: string) => setOpen(open.includes(key) ? open.filter((k) => k !== key) : [...open, key]);
  const nameCls = "min-h-7 text-left text-accent hover:underline max-md:text-[15px]";

  /** strong: a line for others together (all departments, a stage with its doers); under: one of those others; box: what it opens below. */
  const line = (r: Line & { name: string }, sub: string, { open: page, jobs }: ReturnType<typeof placesOf>, key: string, { strong, under, box }: { strong?: boolean; under?: boolean; box?: boolean } = {}) => (
    <tr key={key} className={`border-b border-line max-md:grid max-md:grid-cols-3 max-md:gap-y-2.5 max-md:px-4 max-md:py-3 ${box && open.includes(key) ? "" : "last:border-0"} ${strong ? "bg-paper font-semibold" : ""}`}>
      <th scope="row" className={`text-left font-medium max-md:col-span-2 md:min-w-44 md:px-3 md:py-2 ${under ? "pl-3 md:pl-7" : ""}`}>
        {box ? (
          <button className={`${nameCls} inline-flex items-center gap-1`} aria-expanded={open.includes(key)} aria-controls={open.includes(key) ? `${id}${key}` : undefined} onClick={() => toggle(key)}>
            <ChevronRight size={15} aria-hidden className={`flex-none transition-transform motion-reduce:transition-none ${open.includes(key) ? "rotate-90" : ""}`} />{r.name}
          </button>
        ) : page ? <button className={nameCls} onClick={() => go(page)}>{r.name}</button> : r.name}
        {sub && <span className="block text-[12.5px] font-normal text-ink-3">{sub}</span>}
      </th>
      <td className="whitespace-nowrap max-md:text-right md:px-3 md:py-2">
        {r.score_pct === null ? <span className="text-[13px] font-normal text-ink-3">None planned</span>
          : <span className="inline-flex items-center gap-2 max-md:flex-col max-md:items-end max-md:gap-1"><b className="font-semibold md:min-w-14">{pct(r.score_pct)}</b><GradeChip grade={r.grade} /></span>}
      </td>
      {moved && <td className="max-md:col-span-3 max-md:-mt-1.5 max-md:text-[13px] md:px-3 md:py-2"><span className="max-md:hidden"><Moved points={r.change ?? null} /></span><span className={`font-normal md:hidden ${TONE[change(r.change ?? null, period).tone]}`}>{change(r.change ?? null, period).text}</span></td>}
      {counts.map((c) => (
        <td key={c.key} className="md:px-3 md:py-2">
          <span aria-hidden className="block text-[12px] font-normal text-ink-3 md:hidden">{c.name}</span>
          <Num n={r[c.key]} cls={c.warn && r[c.key] > 0 ? "font-semibold text-bad" : ""} label={`${r.name}, ${c.name}: ${r[c.key]}`}
            onOpen={jobs && (() => count(c.what, `${r.name}: ${c.name.toLowerCase()}`, r[c.key], jobs))} />
        </td>
      ))}
      {points && (
        <td className="md:px-3 md:py-2">
          <span aria-hidden className="block text-[12px] font-normal text-ink-3 md:hidden">Minus points</span>
          <span className={`inline-flex min-h-7 items-center ${r.minus_points ? "font-semibold text-bad" : "text-ink-3"}`}>{pct(r.minus_points ?? null)}</span>
        </td>
      )}
    </tr>
  );

  return (
    <>
      <div className={`${card} overflow-x-auto`}>
        <table className="w-full text-[14px] max-md:block">
          <thead className="border-b border-line text-left text-[12.5px] text-ink-3 max-md:hidden">
            <tr>{heads.map((h) => (
              <th key={h.key} className="px-3 py-1 font-medium" aria-sort={sort?.key === h.key ? (sort.down ? "descending" : "ascending") : undefined}>
                <button className="inline-flex min-h-7 items-center gap-0.5 whitespace-nowrap hover:text-ink" onClick={() => press(h.key)} title={`Sort by ${h.name.toLowerCase()}`}>
                  {h.name}{sort?.key === h.key && (sort.down ? <ArrowDown size={12} aria-hidden /> : <ArrowUp size={12} aria-hidden />)}
                </button>
              </th>
            ))}</tr>
          </thead>
          <tbody className="max-md:block">
            {visible.map((r) => {
              const key = [r.department_id, r.system_id, r.stage, r.doer].join("|");
              const doers = (withDoers && r.doers) || [];
              return (
                <Fragment key={key}>
                  {line(r, underName(r, data), placesOf(r), key, { strong: doers.length > 0, box: !!inside && r.doer !== "" })}
                  {doers.map((d) => line(d, "", { jobs: d.doer ? { dept: r.department_id, system: r.system_id, stage: r.stage, doer: d.doer } : undefined }, `${key}|${d.doer}`, { under: true }))}
                  {inside && open.includes(key) && (
                    <tr id={`${id}${key}`} className="border-b border-line last:border-0 max-md:block">
                      <td colSpan={heads.length} className="bg-paper p-3 max-md:block max-md:p-2 md:pl-6">{inside(r)}</td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
            {total && rows.length > 1 && line({ ...data.total, name: "All departments" }, "", { jobs: {} }, "total", { strong: true })}
          </tbody>
        </table>
      </div>
      {few && rows.length > FEW_LINES && <button className={`${btnGhost} mt-3`} onClick={() => setAll(!all)}>{all ? `Show the first ${FEW_LINES}` : `Show all ${rows.length}`}</button>}
    </>
  );
}

/** The small text under a line's name: what a system is for, how and by when a doer's stage is done. */
function underName(r: Row, { level, system }: Data) {
  if (r.systems !== undefined) return plural(r.systems, "system");
  if (r.stage === undefined) return r.about || (level === "all" && r.doer !== undefined ? r.department : "") || "";
  return level === "doer" ? [system ? "" : r.system, r.how, r.when].filter(Boolean).join(" · ") : "";
}

/** What the columns mean. */
function Words() {
  return (
    <details className="mt-2 text-[13px] text-ink-3">
      <summary className="inline-block cursor-pointer py-1 hover:text-ink">What the numbers mean</summary>
      <p className="mt-1 max-w-[80ch]">
        <b className="font-medium text-ink-2">Planned</b>: jobs with a Plan date in the period. <b className="font-medium text-ink-2">Actual</b>: those that are done, either <b className="font-medium text-ink-2">On time</b> or <b className="font-medium text-ink-2">Delayed</b> (done after the Plan date). <b className="font-medium text-ink-2">Pending</b>: those not done yet. <b className="font-medium text-ink-2">Overdue</b>: every open job whose Plan date has passed, also from older weeks; the other tabs call it Late now. The score is 0 at best: a pending job costs full, a delayed one half.
      </p>
    </details>
  );
}

// ---- the ten tasks that need a look ----------------------------------------------------------------

function Tasks({ data, here, count, go }: TableProps & { here: Place }) {
  const { stuck, delayed } = data.tasks;
  return (
    <Section title="Tasks to look at first">
      <div className="grid items-start gap-3 lg:grid-cols-2">
        <TaskList title="Stuck the longest" note="Still open after the Plan date, from any week" none="Nothing is overdue." rows={stuck} all={data.now.late_now} level={data.level} go={go} cls="text-bad"
          onAll={() => count("late", "Overdue", data.now.late_now, here)} />
        <TaskList title="Most delayed" note="Done in this period, but days after the Plan date" none="Nothing was done late in this period." rows={delayed} all={data.total.late} level={data.level} go={go} cls="text-attn"
          onAll={() => count("delayed", "Delayed", data.total.late, here)} />
      </div>
    </Section>
  );
}

function TaskList({ title, note, none, rows, all, onAll, level, go, cls }: {
  title: string; note: string; none: string; rows: Task[]; all: number; onAll: () => void; level: Level; go: Go; cls: string;
}) {
  const step = "text-left hover:underline";
  return (
    <div className={`${card} min-w-0`}>
      <div className="border-b border-line px-4 py-2.5">
        <h3 className="text-[14px] font-semibold">{title}</h3>
        <p className="text-[12.5px] text-ink-3">{note}</p>
      </div>
      {rows.length === 0 ? <p className="px-4 py-3 text-[13.5px] text-ok">{none}</p> : (
        <ol className="divide-y divide-line text-[14px]">
          {rows.map((j) => (
            <li key={`${j.system_id}|${j.tab}|${j.row_no}|${j.stage}`} className="grid grid-cols-[72px_minmax(0,1fr)_auto] gap-x-3 px-4 py-2">
              <span className={`font-semibold ${cls}`}>{days(j.days)}</span>
              <span className="min-w-0">
                <span className="block break-words">
                  {level === "system" ? null : <><button className={`${step} font-medium`} onClick={() => go({ dept: j.department_id, system: j.system_id })}>{j.system}</button>, </>}{j.stage}
                </span>
                <span className="block text-[13px] break-words text-ink-2">
                  {level !== "doer" && <>{j.doer ? <button className={step} onClick={() => go({ dept: j.department_id, doer: j.doer })}>{j.doer}</button> : "No doer name"} · </>}{jobKey(j)}
                </span>
              </span>
              <span className="text-right text-[12.5px] whitespace-nowrap text-ink-3">
                <span className="block leading-[21px]">Plan {day(j.plan)}</span>
                {j.link && <a className="text-accent hover:underline" href={j.link} target="_blank" rel="noreferrer">Open sheet</a>}
              </span>
            </li>
          ))}
        </ol>
      )}
      {all > rows.length && <p className="border-t border-line px-4 py-2"><button className="min-h-7 text-[13px] text-accent hover:underline" onClick={onAll}>Show all {all}</button></p>}
    </div>
  );
}

// ---- the period's score ---------------------------------------------------------------------

function ScoreCard({ data, here, count }: { data: Data; here: Place; count: OnCount }) {
  const t = data.total;
  const moved = change(t.change ?? null, periodOf(data));
  const name = data.names[data.level === "all" ? "department" : data.level] || "All departments";
  return (
    <section aria-label="Score" className={`${card} grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]`}>
      <div className="p-4 md:p-5">
        <h2 className="text-[13.5px] text-ink-2">{name}, score</h2>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="text-[52px] leading-none font-semibold tracking-[-0.02em]">{pct(t.score_pct)}</span>
          <GradeChip grade={t.score_pct === null ? ["none", "No jobs planned"] : t.grade} />
        </div>
        <p className={`mt-2 flex items-center gap-1 text-[13.5px] ${TONE[moved.tone]}`}>
          {moved.tone === "ok" && <ArrowUp size={14} aria-hidden />}{moved.tone === "bad" && <ArrowDown size={14} aria-hidden />}{moved.text}
        </p>
        <SplitBar parts={COUNTS.filter((c) => c.mark).map((c) => ({ name: c.name, n: t[c.key], cls: c.mark! }))} className="mt-5" />
        <dl className="mt-3 grid grid-cols-3 gap-x-4 gap-y-3">
          {COUNTS.map((c) => (
            <div key={c.key}>
              <dt className="flex items-center gap-1.5 text-[13px] text-ink-2">{c.mark && <span aria-hidden className={`size-2.5 rounded-[3px] ${c.mark}`} />}{c.name}</dt>
              <dd className="text-[22px] leading-tight font-semibold"><Num n={t[c.key]} cls={c.warn ? "text-bad" : ""} label={`${name}, ${c.name}: ${t[c.key]}`}
                onOpen={() => count(c.what, `${name}: ${c.name.toLowerCase()}`, t[c.key], here)} /></dd>
            </div>
          ))}
        </dl>
        {t.not_done_pct !== null && (
          <p className="mt-3 text-[13px] text-ink-3">As the sheets&apos; own score tabs say it: work not done <b className="font-semibold text-ink-2">{pct(t.not_done_pct)}</b>, not done on time <b className="font-semibold text-ink-2">{pct(t.not_on_time_pct)}</b>.</p>
        )}
        {t.avg_delay !== null && <p className="mt-3 text-[13px] text-ink-3">Jobs behind their plan: {days(t.avg_delay)} late on average.</p>}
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
  const inPeriod = points.filter((p) => p.week >= data.start && addDays(p.week, 6) <= data.end);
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
          <div className="relative mr-14 ml-10 flex-1" onPointerLeave={() => setAt(null)}>
            {inPeriod.length > 0 && inPeriod.length < points.length && (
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
              <span aria-hidden className="absolute -translate-y-1/2 text-[12.5px] font-semibold" style={{ left: `calc(${points[last].x}% + 9px)`, top: `${points[last].y}%` }}>{pct(points[last].score_pct)}</span>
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
          <div aria-hidden className="relative mt-1.5 mr-14 ml-10 h-4 text-[11.5px] text-ink-3">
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

function RightNow({ data, here, count }: { data: Data; here: Place; count: OnCount }) {
  const n = data.now;
  const open = (what: string, title: string, total: number) => () => count(what, title, total, here);
  return (
    <Section title="Right now" note={`${day(data.today)}, whatever period is chosen above.`}>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-[1fr_1fr_1fr_2.1fr]">
        <Tile label="Due today, still open" value={n.due_today.open} note={n.due_today.planned ? `of ${n.due_today.planned} planned for today` : "Nothing is planned for today"}
          onOpen={open("due_today", "Due today, still open", n.due_today.open)} />
        <Tile label="Marked done today" value={n.done_today} note="with today's date as Actual" onOpen={open("done_today", "Marked done today", n.done_today)} />
        <Tile label="Done this week so far" value={n.this_week.done} note={`of ${n.this_week.planned} planned since ${day(n.this_week.start)}`} className="max-lg:col-span-2" />
        <div className={`${card} p-4 max-lg:col-span-2`}>
          <div className="flex flex-wrap items-baseline gap-x-3">
            <span className="text-[13px] text-ink-2">Overdue</span>
            <span className="text-[12.5px] text-ink-3">open, and the Plan date has passed</span>
          </div>
          <Count n={n.late_now} cls={n.late_now ? "text-bad" : ""} onOpen={open("late", "Overdue", n.late_now)} />
          <SplitBar parts={AGES.map((a) => ({ ...a, n: n.ages[a.id] }))} className="mt-2" />
          <ul className="mt-1.5 flex flex-wrap gap-x-4 text-[13px] text-ink-2">
            {AGES.map((a) => (
              <li key={a.id}>
                <button className="flex min-h-9 items-center gap-1.5 enabled:hover:underline" disabled={!n.ages[a.id]} onClick={open(a.id, `Overdue: ${a.name.toLowerCase()}`, n.ages[a.id])}>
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

function StuckPart({ data, count, edit }: { data: Data; count: OnCount; edit: boolean }) {
  const s = data.stuck;
  if (data.now.late_now === 0) return null;
  const overdue = (title: string, n: number, where: JobsOf) => () => count("late", `${title}: overdue`, n, where);
  return (
    <Section title="Where work is stuck" note="Overdue jobs, from any week. Press a line to see them.">
      <div className="grid gap-3 lg:grid-cols-3">
        <StuckList title="Systems with the most" rows={s.systems.map((r) => ({
          key: r.system_id, name: r.system, sub: r.department, ...r, open: overdue(r.system, r.late_now, { dept: r.department_id, system: r.system_id }) }))} />
        <StuckList title="Stages with the most" rows={s.stages.map((r) => ({
          key: `${r.system_id}|${r.stage}`, name: r.stage, sub: r.system, ...r, open: overdue(`${r.system}, ${r.stage}`, r.late_now, { dept: r.department_id, system: r.system_id, stage: r.stage }) }))} />
        <StuckList title="Doers with the most" rows={s.doers.map((r) => ({
          key: `${r.department_id}|${r.doer}`, name: r.doer, sub: r.department, ...r, open: overdue(r.doer, r.late_now, { dept: r.department_id, doer: r.doer }) }))}
          foot={<>
            {s.no_doer > 0 && <p>{plural(s.no_doer, "overdue job has", "overdue jobs have")} no doer name in the sheet.</p>}
            {edit && <p><Link className="text-accent hover:underline" href="/fms?tab=reminders">Send them reminders</Link></p>}
          </>} />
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

// ---- who does well ----------------------------------------------------------------------------------

function Moved({ points }: { points: number | null }) {
  if (points === null || Math.abs(points) < 0.05) return <span className="text-ink-3">{points === null ? "—" : "same"}</span>;
  const Icon = points > 0 ? ArrowUp : ArrowDown;
  return (
    <span className={`inline-flex items-center gap-0.5 ${points > 0 ? "text-ok" : "text-bad"}`}>
      <Icon size={13} aria-hidden />{Math.abs(points).toFixed(1)}<span className="sr-only">{points > 0 ? " better" : " worse"}</span>
    </span>
  );
}

function People({ data, go }: { data: Data; go: Go }) {
  const p = data.people;
  if (p.low_systems.length + p.low_doers.length + p.best_doers.length === 0) return null;
  const doer = (r: Doer) => ({ key: `${r.department_id}|${r.doer}`, name: r.doer, sub: r.department, ...r, open: () => go({ dept: r.department_id, doer: r.doer }) });
  return (
    <Section title="Weak and strong performers" note={`Score of the period, for those with at least ${p.min_jobs} planned jobs. Press a name to see everything about it.`}>
      <div className="grid items-start gap-3 lg:grid-cols-3">
        <ScoreList title="Weakest doers" tab="bydoer" all="All doers" rows={p.low_doers.map(doer)} />
        <ScoreList title="Weakest systems" tab="bysystem" all="All systems" rows={p.low_systems.map((r) => ({ key: r.system_id, name: r.system, sub: r.department, ...r,
          open: () => go({ dept: r.department_id, system: r.system_id }) }))} />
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
              <span className="flex flex-none items-center gap-2 text-[14px] font-semibold">{pct(r.score_pct)} <GradeChip grade={r.grade} /></span>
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
          key: q.system_id, name: q.system, sub: q.department, note: q.late_now ? `${plural(q.late_now, "overdue job")} in it.` : "No overdue jobs in it.",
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
