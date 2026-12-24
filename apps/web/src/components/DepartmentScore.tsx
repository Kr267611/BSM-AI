"use client";

import { useEffect, useState } from "react";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ChevronLeft, ChevronRight, ExternalLink, Link2, RefreshCw, Trash2, X } from "lucide-react";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { can, seesAllDepartments, useMe } from "@/lib/access";
import { SheetPicker } from "@/components/SheetPicker";
import { Waiting } from "@/components/Waiting";
import { api, del, patch, post, put, timeAgo, type AttachedSheet } from "@/lib/api";
import { closeNote } from "@/lib/followUp";
import { TabTicks } from "@/components/TabTicks";
import { firstTicks, foundNote, lostNote, unreadNote, type Part } from "@/lib/fmsSetup";
import { useKept } from "@/lib/useKept";
import { jobsUrl, type JobQuery } from "@/lib/weakSpots";

// ---- types (as the API sends them) ------------------------------------------------

export type Score = { planned: number; done: number; done_on_time: number; late: number; pending: number; score_pct: number | null };
export type Grade = [string, string];
/** A score saved when its week ended; `unread` = systems whose sheet could not be read at that moment. */
export type Locked = Score & { unread: number; locked_at: number; from: string };
type Card = {
  id: string; name: string; score: Score; locked: Locked | null; grade: Grade; trend: "up" | "down" | "flat"; prev: Score;
  history: { week: string; score: number | null }[]; late_now: number; systems: number; scored_systems: number; errors: number;
};
type Job = {
  department: string; system_id: string; system: string; row_no: number; row_key: string; stage: string; doer: string;
  plan: string; actual: string | null; delay_days: number; on_time: boolean; tab: string; link: string;
};
type Settings = { week_start: number; yellow: number; red: number };
type Overview = {
  week: string; current_week: string; today: string; live: boolean; settings: Settings; departments: Card[];
  summary: { worst: { id: string; name: string; score: number }[]; stuck: Job[]; biggest_drop: { id: string; name: string; points: number } | null };
};
type SystemRow = {
  id: string; name: string; kind: "fms" | "link"; source: string; link: string; tab: string; score: Score; locked: Locked | null; grade: Grade;
  late_now: number; last_read_at: number | null; last_error: string; unparsed: number; stages: number;
};
type Detail = {
  id: string; name: string; week: string; live: boolean; score: Score; locked: Locked | null; grade: Grade; late_now: number; systems: SystemRow[];
  doers: (Score & { doer: string; grade: Grade; locked: Locked | null })[];
};
type Stage = { name: string; doer: string; doer_col: number | null; plan_col: number; actual_col: number; status_col: number | null };
type Layout = { header_row: number; data_row: number; key_cols: number[]; stages: Stage[]; signature: Record<string, string>; left_out?: string[] };
type Preview = {
  layout: Layout; header: string[]; jobs: number; unparsed: number; unread?: { cell: string; text: string }[]; rows: number;
  tab: string; tabs: string[]; source: string; parts?: (Part & { layout: Layout; header: string[] })[];
};
/** One tab in the setup form: its stages as the person edits them. */
type FormPart = Omit<Part, "stages"> & { layout: Layout; header: string[]; stages: (Stage & { keep: boolean })[] };
/** `total`: how many there are, when the server sends only the first of them. */
export type JobFilter = JobQuery & { title: string; url?: string; total?: number };

// ---- small helpers ----------------------------------------------------------------------

const GRADE_CLS: Record<string, string> = {
  green: "bg-ok-soft text-ok", yellow: "bg-attn-soft text-attn", red: "bg-bad-soft text-bad", none: "bg-paper text-ink-3",
};
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function pct(v: number | null) {
  return v === null ? "—" : v.toFixed(2);
}

export function addDays(iso: string, n: number) {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function day(iso: string) {
  return new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function weekLabel(iso: string) {
  return `${day(iso)} – ${day(addDays(iso, 6))}`;
}

export function sheetId(text: string) {
  const m = text.match(/\/d\/([A-Za-z0-9_-]{20,})/);
  return m ? m[1] : /^[A-Za-z0-9_-]{20,}$/.test(text.trim()) ? text.trim() : "";
}

/** Several key columns are stored joined with "|"; show them as a readable list. */
function keyText(k: string) {
  return k.split("|").filter(Boolean).join(", ");
}

export function errText(e: unknown) {
  return e instanceof Error ? e.message : String(e);
}

export function GradeChip({ grade }: { grade: Grade }) {
  return <span className={`rounded-full px-2 py-0.5 text-[12px] font-semibold ${GRADE_CLS[grade[0]] ?? GRADE_CLS.none}`}>{grade[1]}</span>;
}

/** The score saved at week close beside the live one. */
function CloseNote({ locked, now, live }: { locked: Locked | null; now: number | null; live: boolean }) {
  if (!locked) return null;
  return (
    <p className="mt-2 text-[12.5px] text-ink-2">
      {closeNote(locked, now, live)}
      {locked.unread > 0 && <span className="text-attn"> ({locked.unread} {locked.unread === 1 ? "sheet" : "sheets"} could not be read then)</span>}
    </p>
  );
}

function Trend({ trend }: { trend: Card["trend"] }) {
  if (trend === "up") return <span className="inline-flex items-center gap-0.5 text-[12.5px] text-ok"><ArrowUp size={13} /> improved</span>;
  if (trend === "down") return <span className="inline-flex items-center gap-0.5 text-[12.5px] text-bad"><ArrowDown size={13} /> worse</span>;
  return <span className="inline-flex items-center gap-0.5 text-[12.5px] text-ink-3"><ArrowRight size={13} /> unchanged</span>;
}

/** Last 4 weeks of the score; 0 at the top, more negative lower. */
function Spark({ points }: { points: { week: string; score: number | null }[] }) {
  const vals = points.map((p) => p.score);
  const low = Math.min(-10, ...vals.filter((v): v is number => v !== null));
  const xy = vals.map((v, i) => (v === null ? null : [4 + i * 20, 3 + (v / low) * 16] as const));
  const line = xy.filter((p) => p !== null).map((p) => p!.join(",")).join(" ");
  return (
    <svg width="72" height="22" viewBox="0 0 72 22" aria-label="Last 4 weeks" className="text-ink-2">
      <line x1="0" x2="72" y1="3" y2="3" className="stroke-line" strokeWidth="1" />
      {line && <polyline points={line} fill="none" stroke="currentColor" strokeWidth="1.5" />}
      {xy.map((p, i) => p && <circle key={i} cx={p[0]} cy={p[1]} r="2" fill="currentColor" />)}
    </svg>
  );
}

function ScoreBlock({ s }: { s: Score }) {
  return (
    <div>
      <div className="text-[28px] leading-none font-semibold tabular-nums">{pct(s.score_pct)}</div>
      <div className="mt-1.5 text-[12.5px] text-ink-3">
        {s.planned} planned · {s.done_on_time} on time · {s.late} late · {s.pending} pending
      </div>
    </div>
  );
}

// ---- page ---------------------------------------------------------------------------------

/** The Score tab of the FMS panel: weekly MIS score per department, doer and system (was the Departments page). */
export default function DepartmentScore() {
  const [week, setWeek] = useState("");
  const { data, error: notLoaded, load } = useKept<Overview>(`/api/departments${week ? `?week=${week}` : ""}`);
  const [error, setError] = useState(""); // of something done here
  const [open, setOpen] = useState<string | null>(null);
  const [jobs, setJobs] = useState<JobFilter | null>(null);
  const [busy, setBusy] = useState(false);
  const [newName, setNewName] = useState("");
  const me = useMe();
  const companyWide = can(me, "fms", "edit") && seesAllDepartments(me);

  async function refresh() {
    setBusy(true);
    setError("");
    try {
      await post("/api/departments/refresh");
      load();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function addDept() {
    if (!newName.trim()) return;
    setError("");
    try {
      await post("/api/departments", { name: newName.trim() });
      setNewName("");
      load();
    } catch (e) {
      setError(errText(e));
    }
  }

  const shownWeek = data?.week ?? week;
  const lastFull = data ? addDays(data.current_week, -7) : "";
  const actions = (
    <div className="flex flex-wrap items-center gap-2">
      {shownWeek && (
        <div className="flex items-center rounded-lg border border-line-strong bg-surface">
          <button className="p-1.5 hover:bg-paper" aria-label="Previous week" onClick={() => setWeek(addDays(shownWeek, -7))}>
            <ChevronLeft size={16} />
          </button>
          <span className="px-2 text-[13.5px] tabular-nums">{weekLabel(shownWeek)}</span>
          <button className="p-1.5 hover:bg-paper disabled:opacity-30" aria-label="Next week" disabled={!data || shownWeek >= data.current_week}
            onClick={() => setWeek(addDays(shownWeek, 7))}>
            <ChevronRight size={16} />
          </button>
        </div>
      )}
      {companyWide && <button className={btnGhost} onClick={refresh} disabled={busy}>
        <span className="inline-flex items-center gap-1.5"><RefreshCw size={14} className={busy ? "animate-spin" : ""} /> Update now</span>
      </button>}
    </div>
  );

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-[14px] text-ink-2">Each department&apos;s weekly MIS score from its FMS sheets, using the company formula: −(Pending + Late ÷ 2) ÷ Planned × 100. 0 means every job was on time; the more negative, the worse.</p>
        {actions}
      </div>
      {error && <div className="mb-4"><ErrorNote text={error} /></div>}
      {!data ? !open && <Waiting what="departments" error={notLoaded} retry={load} />
        : notLoaded && <div className="mb-4"><ErrorNote text={`These are the last numbers. New ones did not come: ${notLoaded}`} /></div>}
      {data && shownWeek === data.current_week && (
        <p className="mb-4 text-[13.5px] text-attn">This week is still in progress. The numbers will keep changing.</p>
      )}
      {open ? (
        <DepartmentView id={open} week={shownWeek} onBack={() => { setOpen(null); setError(""); load(); }} onJobs={setJobs} onError={setError} />
      ) : (
        data && (
          <>
            <Summary data={data} lastFull={lastFull} onOpen={setOpen} />
            <Section title="All departments" note="Open a card for each doer's score and each system.">
              {data.departments.length === 0 && (
                <p className="text-[14px] text-ink-2">No departments yet.{companyWide && " Type a name below to add the first one."}</p>
              )}
              <div className="grid gap-3 md:grid-cols-2">
                {data.departments.map((c) => (
                  <button key={c.id} onClick={() => setOpen(c.id)}
                    className="rounded-xl border border-line bg-surface p-4 text-left hover:border-line-strong focus-visible:outline-2 focus-visible:outline-accent">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-[16px] font-semibold">{c.name}</h3>
                      <GradeChip grade={c.grade} />
                    </div>
                    <div className="mt-3">
                      {c.scored_systems === 0 ? (
                        <p className="text-[13.5px] text-ink-3">No FMS connected</p>
                      ) : c.score.planned === 0 ? (
                        <p className="text-[13.5px] text-ink-3">No jobs planned this week</p>
                      ) : (
                        <ScoreBlock s={c.score} />
                      )}
                      <CloseNote locked={c.locked} now={c.score.score_pct} live={data.live} />
                    </div>
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-[12.5px] text-ink-2">
                      <span className="flex items-center gap-2 whitespace-nowrap"><Trend trend={c.trend} /><Spark points={c.history} /></span>
                      <span className={`whitespace-nowrap ${c.late_now ? "font-semibold text-bad" : ""}`}>{c.late_now} late now</span>
                    </div>
                    <div className="mt-1 text-[12px] text-ink-3">
                      {c.systems} {c.systems === 1 ? "system" : "systems"}{c.errors > 0 && <span className="text-bad"> · {c.errors} with problems</span>}
                    </div>
                  </button>
                ))}
              </div>
              {companyWide && <div className="mt-4 flex max-w-md gap-2">
                <input className={inputCls} placeholder="New department, e.g. Production" value={newName}
                  onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addDept()} />
                <button className={btnPrimary} onClick={addDept} disabled={!newName.trim()}>Add</button>
              </div>}
            </Section>
            {companyWide && <SettingsBox settings={data.settings} onSaved={load} onError={setError} />}
          </>
        )
      )}
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}

function Summary({ data, lastFull, onOpen }: { data: Overview; lastFull: string; onOpen: (id: string) => void }) {
  const s = data.summary;
  if (!data.departments.some((c) => c.scored_systems > 0)) return null;
  return (
    <section className="mb-8 rounded-xl border border-line bg-surface p-4 md:p-5">
      <h2 className="text-[17px] font-semibold">{data.week === lastFull ? "Last week at a glance" : `Week ${weekLabel(data.week)}`}</h2>
      <div className="mt-3 grid gap-5 md:grid-cols-3">
        <div>
          <h3 className="text-[13px] font-semibold text-ink-2">Lowest scores</h3>
          <ol className="mt-1.5 space-y-1 text-[14px]">
            {s.worst.length === 0 && <li className="text-ink-3">No scores this week</li>}
            {s.worst.map((w) => (
              <li key={w.id}><button className="hover:underline" onClick={() => onOpen(w.id)}>{w.name}</button>{" "}
                <span className="tabular-nums text-ink-3">{w.score.toFixed(2)}</span></li>
            ))}
          </ol>
        </div>
        <div className="md:col-span-2">
          <h3 className="text-[13px] font-semibold text-ink-2">Most overdue jobs</h3>
          <ul className="mt-1.5 space-y-1 text-[14px]">
            {s.stuck.length === 0 && <li className="text-ink-3">No jobs are late</li>}
            {s.stuck.map((j, i) => (
              <li key={i}><span className="font-semibold text-bad tabular-nums">{j.delay_days} {j.delay_days === 1 ? "day" : "days"}</span> · {j.department} · {j.system} · {j.stage}
                {j.row_key && <span className="text-ink-3"> ({keyText(j.row_key)})</span>} · {j.doer}</li>
            ))}
          </ul>
          {s.biggest_drop && (
            <p className="mt-3 text-[14px]">Biggest drop: <b>{s.biggest_drop.name}</b>, {s.biggest_drop.points.toFixed(1)} points</p>
          )}
        </div>
      </div>
    </section>
  );
}

function DepartmentView({ id, week, onBack, onJobs, onError }: {
  id: string; week: string; onBack: () => void; onJobs: (f: JobFilter) => void; onError: (t: string) => void;
}) {
  const { data: d, error, load } = useKept<Detail>(`/api/departments/${id}${week ? `?week=${week}` : ""}`);
  const [adding, setAdding] = useState(false);
  const me = useMe();
  const edit = can(me, "fms", "edit");

  if (!d) {
    return (
      <div className="space-y-4">
        <button className={btnGhost} onClick={onBack}>All departments</button>
        <Waiting what="this department" error={error} retry={load} />
      </div>
    );
  }

  async function rename() {
    const name = window.prompt("New name for the department", d!.name);
    if (!name?.trim()) return;
    try { await patch(`/api/departments/${id}`, { name }); load(); } catch (e) { onError(errText(e)); }
  }

  async function remove() {
    if (!window.confirm(`Remove ${d!.name} and all its systems? The sheets are not touched.`)) return;
    try { await del(`/api/departments/${id}`); onBack(); } catch (e) { onError(errText(e)); }
  }

  async function removeSystem(s: SystemRow) {
    if (!window.confirm(`Remove ${s.name} from this department? The sheet is not touched.`)) return;
    try { await del(`/api/departments/systems/${s.id}`); load(); } catch (e) { onError(errText(e)); }
  }

  return (
    <div>
      {error && <div className="mb-4"><ErrorNote text={`These are the last numbers. New ones did not come: ${error}`} /></div>}
      <button className="mb-4 inline-flex items-center gap-1 text-[14px] text-ink-2 hover:text-ink" onClick={onBack}>
        <ArrowLeft size={15} /> All departments
      </button>
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-line bg-surface p-4 md:p-5">
        <div>
          <div className="flex items-center gap-2"><h2 className="text-[20px] font-semibold">{d.name}</h2><GradeChip grade={d.grade} /></div>
          <p className="mt-1 text-[13.5px] text-ink-3">Week {weekLabel(d.week)}</p>
          <div className="mt-3 max-w-xs"><ScoreBlock s={d.score} /></div>
          <CloseNote locked={d.locked} now={d.score.score_pct} live={d.live} />
        </div>
        <div className="flex flex-wrap gap-2">
          {d.late_now > 0 && (
            <button className={btnGhost} onClick={() => onJobs({ title: `${d.name}: late jobs`, dept: id, late: true })}>See {d.late_now} late jobs</button>
          )}
          {edit && <button className={btnGhost} onClick={rename}>Rename</button>}
          {edit && seesAllDepartments(me) && <button className={btnGhost} onClick={remove}><Trash2 size={14} className="inline" /> Remove</button>}
        </div>
      </div>

      <Section title="By doer" note="Lowest first. Click a number to see the jobs behind it.">
        {d.doers.length === 0 ? (
          <p className="text-[14px] text-ink-3">No doer had jobs planned this week.</p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-line bg-surface">
            <table className="w-full text-[14px]">
              <thead className="text-left text-[12.5px] text-ink-3">
                <tr className="border-b border-line">
                  <th className="px-3 py-2 font-medium">Doer</th><th className="px-3 py-2 font-medium">Planned</th><th className="px-3 py-2 font-medium">Done</th>
                  <th className="px-3 py-2 font-medium">On time</th><th className="px-3 py-2 font-medium">Late</th>
                  <th className="px-3 py-2 font-medium">Pending</th><th className="px-3 py-2 font-medium">Score</th>
                  {d.locked && <th className="px-3 py-2 font-medium whitespace-nowrap">At week close</th>}<th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody>
                {d.doers.map((x) => (
                  <tr key={x.doer} className="border-b border-line last:border-0">
                    <td className="px-3 py-2 font-medium">{x.doer}</td>
                    <td className="px-3 py-2 tabular-nums">
                      <button className="underline decoration-line-strong underline-offset-2 hover:decoration-ink"
                        onClick={() => onJobs({ title: `${x.doer}: week ${weekLabel(d.week)}`, dept: id, doer: x.doer, week: d.week })}>{x.planned}</button>
                    </td>
                    <td className="px-3 py-2 tabular-nums">{x.done}</td>
                    <td className="px-3 py-2 tabular-nums">{x.done_on_time}</td>
                    <td className="px-3 py-2 tabular-nums">{x.late}</td>
                    <td className="px-3 py-2 tabular-nums">{x.pending}</td>
                    <td className="px-3 py-2 font-semibold tabular-nums">{pct(x.score_pct)}</td>
                    {d.locked && <td className="px-3 py-2 tabular-nums text-ink-2">{pct(x.locked?.score_pct ?? null)}</td>}
                    <td className="px-3 py-2"><GradeChip grade={x.grade} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title="Systems" note="This department's FMS sheets (the score comes from these) and other links.">
        <ul className="space-y-2">
          {d.systems.map((s) => (
            <li key={s.id} className="rounded-xl border border-line bg-surface p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{s.name}</span>
                    {s.kind === "link" ? <span className="text-[12px] text-ink-3">link only</span> : <GradeChip grade={s.grade} />}
                    {s.link && <a href={s.link} target="_blank" rel="noreferrer" className="text-ink-3 hover:text-ink" aria-label="Open"><ExternalLink size={14} /></a>}
                  </div>
                  {s.kind === "fms" && (
                    <div className="mt-0.5 text-[12.5px] text-ink-3">
                      {s.stages} {s.stages === 1 ? "stage" : "stages"} · {s.score.planned} jobs this week ·{" "}
                      <button className="hover:underline" onClick={() => onJobs({ title: `${s.name}: week ${weekLabel(d.week)}`, dept: id, system: s.id, week: d.week })}>see jobs</button>
                      {s.late_now > 0 && <> · <button className="font-semibold text-bad hover:underline"
                        onClick={() => onJobs({ title: `${s.name}: late now`, dept: id, system: s.id, late: true })}>{s.late_now} late now</button></>}
                      {s.last_read_at && <> · read {timeAgo(s.last_read_at)}</>}
                      {s.unparsed > 0 && <> · {s.unparsed} dates not understood</>}
                    </div>
                  )}
                </div>
                {edit && <button className="text-ink-3 hover:text-bad" aria-label={`Remove ${s.name}`} onClick={() => removeSystem(s)}><Trash2 size={15} /></button>}
              </div>
              {s.last_error && <p className="mt-2 rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">{s.last_error}</p>}
            </li>
          ))}
        </ul>
        {edit && (adding ? (
          <SystemForm deptId={id} onDone={() => { setAdding(false); load(); }} onCancel={() => setAdding(false)} />
        ) : (
          <button className={`${btnPrimary} mt-3`} onClick={() => setAdding(true)}>+ Add system</button>
        ))}
      </Section>
    </div>
  );
}

/** `counted`: the tabs that count for it until now. */
export type SetupTarget = { id: string; name: string; spreadsheet_id: string; source: string; counted: string[] };

/** The tabs with stages in a preview. An older server answers about one tab only. */
function formParts(p: Preview): FormPart[] {
  const one = { tab: p.tab, jobs: p.jobs, unparsed: p.unparsed, unread: p.unread ?? [], left_out: p.layout.left_out ?? [],
    from: null, to: null, pick: true, note: "", layout: p.layout, header: p.header };
  return (p.parts ?? [one]).map((x) => ({ ...x, stages: x.layout.stages.map((s) => ({ ...s, keep: true })) }));
}

/** Add a system to a department, or (with `setup`) confirm the sheet and stages of an imported one. */
export function SystemForm({ deptId, setup, onDone, onCancel }: {
  deptId: string; setup?: SetupTarget; onDone: () => void; onCancel: () => void;
}) {
  const [kind, setKind] = useState<"fms" | "link">("fms");
  const [sheet, setSheet] = useState<AttachedSheet | null>(null);
  const [pasted, setPasted] = useState(setup?.spreadsheet_id ? `https://docs.google.com/spreadsheets/d/${setup.spreadsheet_id}/edit` : "");
  const [tab, setTab] = useState("");
  const [name, setName] = useState(setup?.name ?? "");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [searched, setSearched] = useState(true);
  const [parts, setParts] = useState<FormPart[]>([]);
  const [ticks, setTicks] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const id = sheet?.id ?? sheetId(pasted);
  const source = sheet?.source ?? (setup?.source || "shared");
  const chosen = parts.filter((p) => ticks.includes(p.tab));
  const more = preview?.tabs.filter((t) => !parts.some((p) => p.tab === t)) ?? [];
  const lost = preview ? lostNote(setup?.counted ?? [], ticks) : "";

  function pick(s: AttachedSheet) {
    setSheet(s);
    setPasted("");
    setPreview(null);
    if (!name) setName(s.name);
  }

  /** Read the sheet: every tab that has stages, or only the named one (`add`: beside those found already). */
  async function check(want: string, add = false) {
    setBusy(true);
    setError("");
    try {
      const p = await post<Preview>("/api/departments/systems/preview", { spreadsheet_id: id, tab: want, source, system_id: setup?.id ?? "" });
      const found = formParts(p);
      if (add) {
        setParts([...parts, ...found]);
        setTicks([...ticks, p.tab]);
        return;
      }
      setPreview(p);
      setSearched(!want.trim());
      setParts(found);
      setTicks(want.trim() ? [p.tab] : firstTicks(found, setup?.counted));
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      const layoutOf = (p: FormPart) => ({ ...p.layout, stages: p.stages.filter((s) => s.keep).map((s) => ({
        name: s.name, doer: s.doer, doer_col: s.doer_col, plan_col: s.plan_col, actual_col: s.actual_col, status_col: s.status_col })) });
      const [first, ...rest] = chosen.map((p) => ({ tab: p.tab, layout: layoutOf(p) }));
      const body = kind === "link"
        ? { name, kind, link: pasted.trim() || (id ? `https://docs.google.com/spreadsheets/d/${id}/edit` : ""), spreadsheet_id: "" }
        : { name, kind, source: preview!.source, spreadsheet_id: id, ...first, more: rest };
      if (setup) {
        const r = await put<{ refresh: { ok: boolean; error?: string } }>(`/api/fms/systems/${setup.id}/setup`, { source: preview!.source, spreadsheet_id: id, ...first, more: rest });
        if (!r.refresh.ok) throw new Error(r.refresh.error || "Could not read the sheet");
      } else {
        await post(`/api/departments/${deptId}/systems`, body);
      }
      onDone();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  const setStage = (tab: string, i: number, change: Partial<Stage & { keep: boolean }>) =>
    setParts((all) => all.map((p) => (p.tab === tab ? { ...p, stages: p.stages.map((s, k) => (k === i ? { ...s, ...change } : s)) } : p)));

  return (
    <div className="mt-3 rounded-xl border border-line-strong bg-surface p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-[15px] font-semibold">{setup ? `${setup.name}: confirm the tabs and stages` : "Add system"}</h3>
        <button aria-label="Close" onClick={onCancel} className="text-ink-3 hover:text-ink"><X size={16} /></button>
      </div>
      {!setup && (
        <div className="mt-3 flex gap-2 text-[13.5px]">
          <button className={kind === "fms" ? btnPrimary : btnGhost} onClick={() => setKind("fms")}>FMS sheet (scored)</button>
          <button className={kind === "link" ? btnPrimary : btnGhost} onClick={() => setKind("link")}><Link2 size={14} className="inline" /> Link only</button>
        </div>
      )}

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {!setup && (
          <label className="text-[13px] text-ink-2">Name
            <input className={`${inputCls} mt-1`} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Grey to Program FMS" />
          </label>
        )}
        <div className="text-[13px] text-ink-2">
          {kind === "fms" ? "Sheet" : "Link (AppSheet, Looker, site or sheet)"}
          <div className="mt-1 flex items-center gap-2">
            {kind === "fms" && <SheetPicker selected={sheet ? [sheet] : []} onAdd={pick} />}
            <input className={inputCls} value={sheet ? sheet.name : pasted} placeholder={kind === "fms" ? "Pick one, or paste a sheet link" : "https://..."}
              onChange={(e) => { setSheet(null); setPasted(e.target.value); setPreview(null); }} />
          </div>
        </div>
        {kind === "fms" && (
          <label className="text-[13px] text-ink-2">{preview ? "Another tab with work" : "Tab (leave empty: BSM AI looks in every tab)"}
            {preview ? (
              <select className={`${inputCls} mt-1`} value="" disabled={busy || !more.length} onChange={(e) => check(e.target.value, true)}>
                <option value="">{more.length ? "Pick a tab to add" : "No other tab"}</option>
                {more.map((t) => <option key={t}>{t}</option>)}
              </select>
            ) : (
              <input className={`${inputCls} mt-1`} value={tab} onChange={(e) => setTab(e.target.value)} />
            )}
          </label>
        )}
      </div>

      {error && <div className="mt-3"><ErrorNote text={error} /></div>}

      {kind === "fms" && !preview && (
        <button className={`${btnPrimary} mt-4`} disabled={!id || busy} onClick={() => check(tab)}>{busy ? (tab.trim() ? "Reading..." : "Looking in every tab...") : "Read sheet"}</button>
      )}

      {kind === "fms" && preview && (
        <div className={`mt-4 ${busy ? "opacity-60" : ""}`}>
          <p className="text-[13.5px] text-ink">{foundNote(parts.map((p) => p.tab), preview.tabs.length, searched)}</p>
          {(parts.length > 1 || parts[0].note) && <TabTicks parts={parts} ticks={ticks} onChange={setTicks} disabled={busy} />}
          {lost && <p className="mt-2 break-words text-[13px] text-attn">{lost}</p>}
          <p className="mt-2 text-[13.5px] text-ink-2">
            {chosen.length ? "Fix any wrong doer; where each row of a stage has its own doer, pick the doer column." : "Tick at least one tab."}
          </p>
          {chosen.map((p) => (
            <div key={p.tab} className="mt-3">
              {parts.length > 1 && <h4 className="break-words text-[14px] font-semibold">{p.tab}</h4>}
              <p className="text-[13.5px] text-ink-2">
                {p.stages.length} stages found · header row {p.layout.header_row}{p.jobs !== null && ` · ${p.jobs} jobs with a Plan date`}
                {p.unparsed > 0 && <span className="text-attn"> · {p.unparsed} dates not understood</span>}
              </p>
              {p.left_out.length > 0 && <p className="mt-1 break-words text-[13px] text-attn">Left out, because it has no Actual column: {p.left_out.join(", ")}.</p>}
              {unreadNote(p.unread) && <p className="mt-1 break-words text-[13px] text-attn">{unreadNote(p.unread)}</p>}
              <div className="mt-2 overflow-x-auto rounded-lg border border-line">
                <table className="w-full text-[13.5px]">
                  <thead className="text-left text-[12px] text-ink-3">
                    <tr className="border-b border-line">
                      <th className="px-2 py-1.5 font-medium">Keep</th><th className="px-2 py-1.5 font-medium">Stage</th>
                      <th className="px-2 py-1.5 font-medium">Doer</th><th className="px-2 py-1.5 font-medium">Or doer column</th>
                      <th className="px-2 py-1.5 font-medium">Plan / Actual</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p.stages.map((s, i) => (
                      <tr key={i} className="border-b border-line last:border-0">
                        <td className="px-2 py-1.5"><input type="checkbox" checked={s.keep} aria-label={`Keep ${s.name}`} onChange={(e) => setStage(p.tab, i, { keep: e.target.checked })} /></td>
                        <td className="px-2 py-1.5"><input className={inputCls} value={s.name} onChange={(e) => setStage(p.tab, i, { name: e.target.value })} /></td>
                        <td className="px-2 py-1.5"><input className={inputCls} value={s.doer} onChange={(e) => setStage(p.tab, i, { doer: e.target.value })} /></td>
                        <td className="px-2 py-1.5">
                          <select className={inputCls} value={s.doer_col ?? ""} onChange={(e) => setStage(p.tab, i, { doer_col: e.target.value === "" ? null : Number(e.target.value) })}>
                            <option value="">—</option>
                            {p.header.map((h, c) => <option key={c} value={c}>{h || `Column ${c + 1}`}</option>)}
                          </select>
                        </td>
                        <td className="px-2 py-1.5 whitespace-nowrap text-ink-3">{p.header[s.plan_col]} / {p.header[s.actual_col]}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </div>
      )}

      {(kind === "link" || preview) && (
        <div className="mt-4 flex gap-2">
          <button className={btnPrimary} disabled={busy || !name.trim() || (kind === "fms" ? !chosen.length || chosen.some((p) => !p.stages.some((s) => s.keep)) : !(pasted.trim() || id))} onClick={save}>
            {busy ? "Saving..." : "Save"}
          </button>
          <button className={btnGhost} onClick={onCancel}>Cancel</button>
        </div>
      )}
    </div>
  );
}

export function JobsPanel({ filter, onClose }: { filter: JobFilter; onClose: () => void }) {
  const [rows, setRows] = useState<Job[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Job[]>(filter.url ?? jobsUrl(filter)).then(setRows).catch((e) => setError(errText(e)));
  }, [filter]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div role="dialog" aria-label={filter.title} className="scroll-thin h-full w-full max-w-[720px] overflow-y-auto bg-paper p-4 shadow-xl md:p-6"
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <h2 className="text-[17px] font-semibold">{filter.title}</h2>
          <button aria-label="Close" onClick={onClose} className="text-ink-3 hover:text-ink"><X size={18} /></button>
        </div>
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        {!rows && !error && <div className="mt-3"><Waiting what="jobs" /></div>}
        {rows && <p className="mt-1 text-[13.5px] text-ink-3">{(filter.total ?? 0) > rows.length && rows.length > 0 ? `The first ${rows.length} of ${filter.total} jobs.` : `${rows.length} ${rows.length === 1 ? "job" : "jobs"}.`} Most overdue first.</p>}
        <ul className="mt-3 space-y-2">
          {rows?.map((j, i) => (
            <li key={i} className="rounded-lg border border-line bg-surface p-3 text-[14px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{j.stage}{j.row_key && <span className="font-normal text-ink-3"> · {keyText(j.row_key)}</span>}</span>
                {j.actual === null ? (
                  <span className={`text-[12.5px] font-semibold ${j.delay_days > 0 ? "text-bad" : "text-ink-3"}`}>{j.delay_days > 0 ? `${j.delay_days} ${j.delay_days === 1 ? "day" : "days"} late, still pending` : "pending"}</span>
                ) : (
                  <span className={`text-[12.5px] font-semibold ${j.on_time ? "text-ok" : "text-attn"}`}>{j.on_time ? "done on time" : `done ${j.delay_days} ${j.delay_days === 1 ? "day" : "days"} late`}</span>
                )}
              </div>
              <div className="mt-1 text-[12.5px] text-ink-3">
                {j.system} · row {j.row_no}{j.tab && ` (${j.tab})`} · {j.doer} · Plan {day(j.plan)}{j.actual && ` · Actual ${day(j.actual)}`}
                {j.link && <> · <a className="hover:underline" href={j.link} target="_blank" rel="noreferrer">open sheet</a></>}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function SettingsBox({ settings, onSaved, onError }: { settings: Settings; onSaved: () => void; onError: (t: string) => void }) {
  const [s, setS] = useState(settings);
  const changed = s.week_start !== settings.week_start || s.yellow !== settings.yellow || s.red !== settings.red;

  async function save() {
    try { await put("/api/departments/settings", s); onSaved(); } catch (e) { onError(errText(e)); }
  }

  return (
    <Section title="Score settings" note="Colours come from the score.">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-[13px] text-ink-2">Week starts
          <select className={`${inputCls} mt-1`} value={s.week_start} onChange={(e) => setS({ ...s, week_start: Number(e.target.value) })}>
            {WEEKDAYS.map((w, i) => <option key={w} value={i}>{w}</option>)}
          </select>
        </label>
        <label className="text-[13px] text-ink-2">Yellow below
          <input type="number" className={`${inputCls} mt-1 w-28`} value={s.yellow} onChange={(e) => setS({ ...s, yellow: Number(e.target.value) })} />
        </label>
        <label className="text-[13px] text-ink-2">Red below
          <input type="number" className={`${inputCls} mt-1 w-28`} value={s.red} onChange={(e) => setS({ ...s, red: Number(e.target.value) })} />
        </label>
        <button className={btnPrimary} disabled={!changed} onClick={save}>Save</button>
      </div>
    </Section>
  );
}
