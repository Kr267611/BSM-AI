"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ExternalLink, RefreshCw, Upload, X } from "lucide-react";
import { ErrorNote, Page, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { can, seesAllDepartments, useMe, type Me } from "@/lib/access";
import { SheetPicker } from "@/components/SheetPicker";
import DepartmentScore, { JobsPanel, SystemForm, errText, sheetId, type JobFilter } from "@/components/DepartmentScore";
import ByDoer from "@/components/ByDoer";
import BySystem from "@/components/BySystem";
import WeakSpots from "@/components/WeakSpots";
import FmsReminders from "@/components/FmsReminders";
import FmsDashboard from "@/components/FmsDashboard";
import FmsDoers from "@/components/FmsDoers";
import FmsReport from "@/components/FmsReport";
import FmsQuestions from "@/components/FmsQuestions";
import { Chat } from "@/components/Chat";
import { Waiting } from "@/components/Waiting";
import { isSheet, sheetNote } from "@/lib/bySystem";
import { TabTicks } from "@/components/TabTicks";
import { firstTicks, lookNote, notFound, signInNote, uncountedNote, unreadNote, type Part, type SignIn } from "@/lib/fmsSetup";
import { STATE_CLS, STATE_TEXT, type State } from "@/lib/fmsStates";
import { fmsTabs } from "@/lib/fmsTabs";
import { nextSystem, waitingNote, type Waiting as Questions } from "@/lib/fmsQuestions";
import { useKept } from "@/lib/useKept";
import { api, googleReloginUrl, post, put, timeAgo, type AttachedSheet } from "@/lib/api";

type LastCheck = { match: boolean; checked_at: number; doer: string; date_from: string; date_to: string };
type System = {
  id: string; name: string; format: string; status: string; state: State; kind: string; link: string; tab: string;
  source: string; spreadsheet_id: string; last_read_at: number | null; last_error: string; skill_id: string | null;
  check: LastCheck | null; pc: string; hod: string; owner: string; links: { kind: string; url: string }[];
  in_sheet: boolean; from_sheet: boolean; tabs: string[] | null;
  counted?: string[]; uncounted?: string[]; // the tabs that count, and those with stages nobody has decided about
  proposal: { error?: string; opened?: boolean; login?: boolean; to_check: string[]; tab?: string; source?: string; jobs?: number; unparsed?: number; unread?: { cell: string; text: string }[]; tabs?: string[];
    stages?: Part["stages"]; parts?: Part[] } | null;
  health: { check_status: number; duplicate: number; rows: number; unparsed: number } | null;
};
type Dept = { id: string; name: string; counts: Record<State, number>; match: number; mismatch: number; systems: System[] };
type Skill = { id: string; name: string; description: string; content: string; bots: string[] | null; edited: boolean };
type Counts = { planned: number | null; actual: number | null; late: number | null; on_time: number | null; pending: number | null };
type CheckRow = {
  row: number; name: string; system_id: string | null; system: string | null; flag: "" | "ref" | "twice" | "setup";
  sheet: Counts & { scoring: number | null }; ours: (Counts & { score_pct: number | null }) | null; match: boolean | null;
};
type CheckResult = { date_from: string; date_to: string; doer: string; rows: CheckRow[]; matched: number; mismatched: number };

const COUNT_COLS: { key: keyof Counts; label: string }[] = [
  { key: "planned", label: "Planned" }, { key: "actual", label: "Actual" }, { key: "late", label: "Late" },
  { key: "on_time", label: "On time" }, { key: "pending", label: "Pending" },
];

function stateText(s: System) {
  return s.state === "sirf_link" && s.links.some(isSheet) ? "Not scored" : STATE_TEXT[s.state];
}

function day(iso: string) {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y.slice(2)}`;
}

export default function FmsPage() {
  return (
    <Suspense>
      <FmsPanel />
    </Suspense>
  );
}

function mayRunCompanyWide(me: Me | null) {
  return can(me, "fms", "edit") && seesAllDepartments(me);
}

function FmsPanel() {
  const params = useSearchParams();
  const router = useRouter();
  const me = useMe();
  const tabs = fmsTabs({ chat: can(me, "chat"), edit: can(me, "fms", "edit"), companyWide: mayRunCompanyWide(me) });
  const tab = tabs.some((t) => t.id === params.get("tab")) ? params.get("tab")! : tabs[0].id;
  const [question, setQuestion] = useState(""); // asked on the dashboard, for Ask FMS to send

  return (
    <Page title="FMS"
      intro="Every department's systems in one place: what is done, what is stuck, who has it, and whether each sheet is read.">
      {me && (
        <>
          <div role="tablist" className="mb-6 flex gap-0.5 overflow-x-auto overflow-y-hidden [scrollbar-width:none] border-b border-line">
            {tabs.map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id}
                onClick={() => router.replace(`/fms?tab=${t.id}`)}
                className={`flex-none border-b-2 px-2.5 py-2 text-[14px] font-medium ${tab === t.id ? "border-accent text-ink" : "border-transparent text-ink-3 hover:text-ink"}`}>
                {t.label}
              </button>
            ))}
          </div>
          {tab === "dashboard" && (
            <FmsDashboard onAsk={can(me, "chat") ? (q) => { setQuestion(q); router.replace("/fms?tab=ask"); } : undefined} />
          )}
          {tab === "systems" && <SystemsTab />}
          {tab === "bysystem" && <BySystem />}
          {tab === "bydoer" && <ByDoer />}
          {tab === "score" && <DepartmentScore />}
          {tab === "weak" && <WeakSpots />}
          {tab === "reminders" && <FmsReminders onDoers={() => router.replace("/fms?tab=doers")} />}
          {tab === "doers" && <FmsDoers />}
          {tab === "report" && <FmsReport />}
          {tab === "ask" && <Chat bot="fms" first={question} onFirst={() => setQuestion("")} />}
          {tab === "check" && <CheckTab />}
        </>
      )}
    </Page>
  );
}

// ---- Systems -------------------------------------------------------------------------

type Group = "roll_out" | "alignment" | "hold" | "closed" | "none";
type SummaryRow = { department: string; total: number } & Record<Group, number>;
type Master = {
  spreadsheet_id: string; tab: string; source: string; last_sync_at: number | null; last_error: string; total?: number;
  skipped?: { row: number; name: string; reason: string }[];
};
type Auto = { running: boolean; step: "find" | "connect"; done: number; total: number; found: number; failed: number; connected: number };
type Panel = { departments: Dept[]; summary: SummaryRow[]; master: Master | null; sign_in: SignIn[]; autodetect: Auto };

const GROUPS: { id: Group; label: string }[] = [
  { id: "roll_out", label: "Roll out" }, { id: "alignment", label: "Alignment / Creation / Planned" },
  { id: "hold", label: "Hold" }, { id: "closed", label: "Closed" }, { id: "none", label: "No status" },
];

function groupOf(status: string): Group {
  const t = status.toLowerCase().replace(/[^a-z]/g, "");
  if (!t) return "none";
  if (t === "rollout" || t === "running" || t === "live") return "roll_out";
  if (/^(align|creat|plan)/.test(t)) return "alignment";
  if (t.startsWith("hold")) return "hold";
  if (/^(clos|archiv)/.test(t)) return "closed";
  return "none";
}

/** Connected, but the sheet can't be read just now: its questions are still there to answer. */
const CANT_READ = new Set<State>(["login_gaya", "sheet_nahi_khuli", "layout_badla"]);
const filterCls = inputCls.replace("w-full", "w-auto");

function SystemsTab() {
  const companyWide = mayRunCompanyWide(useMe());
  const { data, error: notLoaded, load } = useKept<Panel>("/api/fms");
  const { data: questions, load: loadQuestions } = useKept<Questions>("/api/fms/questions", data?.departments.reduce((n, d) => n + d.counts.juda, 0));
  const mayEdit = can(useMe(), "fms", "edit");
  const [error, setError] = useState(""); // of something done here
  const [importing, setImporting] = useState(false);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState<{ dept: Dept; system: System } | null>(null);
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<Group | "">("roll_out");
  const [fmt, setFmt] = useState("");
  const [pc, setPc] = useState("");
  const [state, setState] = useState<State | "">("");
  const [onlyDept, setOnlyDept] = useState("");

  const running = data?.autodetect.running ?? false;
  const changing = running || (data?.sign_in.some((x) => x.back) ?? false);
  useEffect(() => {
    if (!changing) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [changing, load]);

  async function act(label: string, fn: () => Promise<unknown>) {
    setBusy(label);
    setError("");
    try {
      await fn();
      load();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy("");
    }
  }

  const all = data?.departments.flatMap((d) => d.systems) ?? [];
  const formats = [...new Set(all.map((s) => s.format).filter(Boolean))].sort();
  const pcs = [...new Set(all.map((s) => s.pc).filter(Boolean))].sort();
  const needSetup = all.filter((s) => s.state === "setup_baaki").length;
  const found = all.filter((s) => s.state === "setup_baaki" && s.proposal && !s.proposal.error);
  const ready = found.filter((s) => s.proposal!.to_check.length === 0).length;
  const needle = q.trim().toLowerCase();
  const shown = (s: System) =>
    (!needle || [s.name, s.pc, s.hod, s.owner].some((v) => v.toLowerCase().includes(needle))) &&
    (!group || groupOf(s.status) === group) && (!fmt || s.format === fmt) && (!pc || s.pc === pc) &&
    (!state || s.state === state);
  const openOf = new Map(questions?.systems.map((x) => [x.system_id, x]));
  const next = nextSystem(questions, open?.system.id ?? "");
  function ask(id: string | null) {
    const dept = data?.departments.find((d) => d.systems.some((s) => s.id === id));
    if (dept) setOpen({ dept, system: dept.systems.find((s) => s.id === id)! });
  }
  const depts = (data?.departments ?? [])
    .filter((d) => !onlyDept || d.name === onlyDept)
    .map((d) => ({ ...d, list: d.systems.filter(shown) }))
    .filter((d) => d.list.length > 0);

  return (
    <div>
      {data && <MasterCard master={data.master} busy={busy} onSaved={load} act={act} />}
      {error && <div className="mb-4"><ErrorNote text={error} /></div>}
      {!data ? <Waiting what="systems" error={notLoaded} retry={load} />
        : notLoaded && <div className="mb-4"><ErrorNote text={`This is the last list. A new one did not come: ${notLoaded}`} /></div>}

      {data?.sign_in.map((x, i) => (
        <div key={i} role="status" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-attn/30 bg-attn-soft px-4 py-3 text-[14px]">
          <p>{x.back && <RefreshCw size={13} className="mr-1.5 inline animate-spin motion-reduce:animate-none" />}{signInNote(x)}</p>
          {x.me && !x.back && <a className={btnPrimary} href={googleReloginUrl()}>Sign in with Google</a>}
        </div>
      ))}

      {data && data.summary.length > 0 && (
        <SummaryTable rows={data.summary} active={onlyDept} onPick={(d) => setOnlyDept(onlyDept === d ? "" : d)} />
      )}

      {data && all.length > 0 && (companyWide || needSetup > 0) && (
        <div className="mb-5 rounded-xl border border-line bg-surface p-3 text-[13.5px]">
          {running ? (
            <p className="text-ink-2">
              <RefreshCw size={13} className="mr-1.5 inline animate-spin" />
              {data.autodetect.step === "connect"
                ? `Connecting the clear ones: ${data.autodetect.done}/${data.autodetect.total}`
                : `Opening sheets to find their stages: ${data.autodetect.done}/${data.autodetect.total} (${data.autodetect.found} found, ${data.autodetect.failed} not found)`}
            </p>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-ink-2">
                {data.autodetect.connected > 0 && <b className="text-ok">{data.autodetect.connected} connected now. </b>}
                {needSetup} {needSetup === 1 ? "system needs" : "systems need"} setup{found.length > 0 && <>: {ready} ready to connect, {found.length - ready} to look at first</>}.
              </span>
              {companyWide && needSetup > 0 && (
                <button className={btnPrimary} disabled={!!busy} onClick={() => act("connect", () => post("/api/fms/connect-all"))}>
                  Connect all sheets
                </button>
              )}
              {companyWide && <button className={btnGhost} disabled={!!busy} onClick={() => act("refresh", () => post("/api/departments/refresh"))}>
                <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} className={busy === "refresh" ? "animate-spin" : ""} /> Update scores now</span>
              </button>}
              {companyWide && needSetup > 0 && (
                <p className="w-full text-[12.5px] text-ink-3">
                  Connect all sheets opens each one and connects it if nothing is unclear: its dates can be read, it is
                  clear which tabs hold its work, and no job is counted twice. The others stay in this list with the reason.
                  Nothing is written to the sheets.
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {questions && questions.open > 0 && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-3 text-[13.5px]">
          <p className="max-w-[72ch] text-ink-2">{waitingNote(questions)}</p>
          {mayEdit && <button className={btnPrimary} onClick={() => ask(nextSystem(questions, ""))}>Answer them</button>}
        </div>
      )}

      {data && all.length > 0 && (
        <div className="mb-5 flex flex-wrap items-center gap-2">
          <input className={`${filterCls} min-w-[200px]`} placeholder="Search system, PC, HOD" value={q} onChange={(e) => setQ(e.target.value)} />
          <select className={filterCls} value={group} onChange={(e) => setGroup(e.target.value as Group | "")} aria-label="Status">
            <option value="">All statuses</option>
            {GROUPS.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
          <select className={filterCls} value={fmt} onChange={(e) => setFmt(e.target.value)} aria-label="Format">
            <option value="">All formats</option>
            {formats.map((f) => <option key={f}>{f}</option>)}
          </select>
          <select className={filterCls} value={pc} onChange={(e) => setPc(e.target.value)} aria-label="PC">
            <option value="">All PCs</option>
            {pcs.map((p) => <option key={p}>{p}</option>)}
          </select>
          <select className={filterCls} value={state} onChange={(e) => setState(e.target.value as State | "")} aria-label="BSM AI state">
            <option value="">BSM AI: all</option>
            {(Object.keys(STATE_TEXT) as State[]).map((k) => <option key={k} value={k}>{STATE_TEXT[k]}</option>)}
          </select>
          {onlyDept && <button className={btnGhost} onClick={() => setOnlyDept("")}>{onlyDept} <X size={12} className="inline" /></button>}
          {companyWide && <button className="ml-auto text-[12.5px] text-ink-3 hover:text-ink" onClick={() => setImporting((v) => !v)}>
            <span className="inline-flex items-center gap-1"><Upload size={12} /> Import CSV</span>
          </button>}
        </div>
      )}
      {importing && <ImportBox onDone={load} onClose={() => setImporting(false)} />}

      {data && all.length > 0 && depts.length === 0 && <p className="text-[14px] text-ink-2">No systems match this filter.</p>}
      <div className="space-y-7">
        {depts.map((d) => (
          <section key={d.id}>
            <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2">
              <h2 className="text-[16px] font-semibold">{d.name} <span className="font-normal text-ink-3">({d.list.length}{d.list.length !== d.systems.length && ` / ${d.systems.length}`})</span></h2>
              <p className="text-[12.5px] text-ink-2">
                {(Object.keys(STATE_TEXT) as State[]).filter((k) => d.counts[k]).map((k) => `${d.counts[k]} ${STATE_TEXT[k].toLowerCase()}`).join(" · ")}
                {(d.match > 0 || d.mismatch > 0) && (
                  <span> · <span className="text-ok">✓ {d.match} match</span>{d.mismatch > 0 && <span className="text-bad"> · ✗ {d.mismatch} differ</span>}</span>
                )}
              </p>
            </div>
            <div className="overflow-x-auto rounded-lg border border-line">
              <table className="w-full min-w-[860px] text-[13.5px]">
                <thead className="text-left text-[12px] text-ink-3">
                  <tr className="border-b border-line">
                    <th className="px-2 py-1.5 font-medium">System</th>
                    <th className="px-2 py-1.5 font-medium">Status</th>
                    <th className="px-2 py-1.5 font-medium">Format</th>
                    <th className="px-2 py-1.5 font-medium">PC</th>
                    <th className="px-2 py-1.5 font-medium">HOD</th>
                    <th className="px-2 py-1.5 font-medium">Owner</th>
                    <th className="px-2 py-1.5 font-medium">Links</th>
                    <th className="px-2 py-1.5 font-medium">BSM AI</th>
                  </tr>
                </thead>
                <tbody>
                  {d.list.map((s) => {
                    const look = s.state === "setup_baaki" && s.proposal && !s.proposal.error
                      ? lookNote(s.proposal.stages?.length ?? 0, s.proposal.to_check, s.proposal.parts?.filter((p) => p.pick).length) : null;
                    return (
                    <tr key={s.id} className={`border-b border-line align-top last:border-0 ${groupOf(s.status) === "roll_out" ? "" : "text-ink-3"}`}>
                      <td className="px-2 py-1.5">
                        <button className="text-left font-medium hover:underline" onClick={() => setOpen({ dept: d, system: s })}>{s.name}</button>
                        {!s.in_sheet && <div className="text-[11.5px] text-attn">No longer in the system list</div>}
                      </td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.status || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.format || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.pc || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.hod || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.owner || "—"}</td>
                      <td className="px-2 py-1.5"><Links system={s} /></td>
                      <td className="px-2 py-1.5">
                        <div className="flex flex-wrap items-start gap-1.5">
                          <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[12px] font-medium ${STATE_CLS[s.state]}`}>{stateText(s)}</span>
                          {look && (
                            <button className="group max-w-[260px] text-left text-[12.5px]" onClick={() => setOpen({ dept: d, system: s })}>
                              <span className="block text-accent group-hover:underline">{look.found}</span>
                              {look.why.map((x) => <span key={x} className="block break-words text-attn">{x}</span>)}
                            </button>
                          )}
                          {(s.uncounted?.length ?? 0) > 0 && (
                            <button className="max-w-[260px] text-left text-[12.5px] text-attn hover:underline" title={uncountedNote(s.uncounted!)}
                              onClick={() => setOpen({ dept: d, system: s })}>
                              {s.uncounted!.length} more {s.uncounted!.length === 1 ? "tab has" : "tabs have"} stages
                            </button>
                          )}
                          {s.state === "setup_baaki" && s.proposal?.error && (
                            <button className="whitespace-nowrap text-left text-[12px] text-bad hover:underline" title={s.proposal.error}
                              onClick={() => setOpen({ dept: d, system: s })}>
                              {notFound(s.proposal)?.short} · why
                            </button>
                          )}
                          {(openOf.get(s.id)?.open ?? 0) > 0 && (
                            <button className="whitespace-nowrap text-left text-[12.5px] text-attn hover:underline"
                              onClick={() => setOpen({ dept: d, system: s })}>
                              {openOf.get(s.id)!.open} {openOf.get(s.id)!.open === 1 ? "question" : "questions"}
                            </button>
                          )}
                          {s.check && (
                            <span className={`whitespace-nowrap text-[12px] ${s.check.match ? "text-ok" : "text-bad"}`}>
                              {s.check.match ? "✓ match" : "✗ differs"}
                            </span>
                          )}
                          {s.health && (s.health.check_status > 0 || s.health.duplicate > 0) && (
                            <span className="whitespace-nowrap text-[12px] text-attn" title="Sheet health">⚠ sheet</span>
                          )}
                        </div>
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        ))}
      </div>
      {open && <SystemDrawer key={open.system.id} dept={open.dept} system={open.system} onClose={() => setOpen(null)}
        onChanged={() => { load(); loadQuestions(); }} onNext={next ? () => ask(next) : undefined} />}
    </div>
  );
}

function Links({ system }: { system: System }) {
  const links = system.links.length ? system.links : system.link ? [{ kind: "Link", url: system.link }] : [];
  if (!links.length) return <span className="text-ink-3">—</span>;
  const n: Record<string, number> = {};
  const total: Record<string, number> = {};
  links.forEach((l) => { total[l.kind] = (total[l.kind] ?? 0) + 1; });
  return (
    <div className="flex flex-wrap gap-1">
      {links.map((l) => {
        n[l.kind] = (n[l.kind] ?? 0) + 1;
        return (
          <a key={l.url} href={l.url} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-0.5 whitespace-nowrap rounded border border-line px-1.5 py-0.5 text-[12px] text-ink-2 hover:bg-paper hover:text-ink">
            {l.kind}{total[l.kind] > 1 && ` ${n[l.kind]}`} <ExternalLink size={10} />
          </a>
        );
      })}
    </div>
  );
}

function SummaryTable({ rows, active, onPick }: { rows: SummaryRow[]; active: string; onPick: (d: string) => void }) {
  const sum = (k: "total" | Group) => rows.reduce((n, r) => n + r[k], 0);
  const cols: ("total" | Group)[] = ["total", "roll_out", "alignment", "hold", "closed"];
  const hasNone = rows.some((r) => r.none > 0);
  return (
    <div className="mb-5 overflow-x-auto rounded-lg border border-line">
      <table className="w-full text-[13.5px] tabular-nums">
        <thead className="text-left text-[12px] text-ink-3">
          <tr className="border-b border-line">
            <th className="px-2 py-1.5 font-medium">Department</th>
            <th className="px-2 py-1.5 text-right font-medium">Total</th>
            {GROUPS.filter((g) => g.id !== "none" || hasNone).map((g) => <th key={g.id} className="px-2 py-1.5 text-right font-medium">{g.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.department} onClick={() => onPick(r.department)}
              className={`cursor-pointer border-b border-line hover:bg-paper ${active === r.department ? "bg-paper font-medium" : ""}`}>
              <td className="px-2 py-1.5">{r.department}</td>
              {[...cols, ...(hasNone ? ["none" as Group] : [])].map((k) => (
                <td key={k} className={`px-2 py-1.5 text-right ${k === "roll_out" ? "text-ok" : ""}`}>{r[k] || "–"}</td>
              ))}
            </tr>
          ))}
          <tr className="font-semibold">
            <td className="px-2 py-1.5">Total</td>
            {[...cols, ...(hasNone ? ["none" as Group] : [])].map((k) => <td key={k} className="px-2 py-1.5 text-right">{sum(k)}</td>)}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function MasterCard({ master, busy, onSaved, act }: {
  master: Master | null; busy: string; onSaved: () => void; act: (label: string, fn: () => Promise<unknown>) => Promise<void>;
}) {
  const companyWide = mayRunCompanyWide(useMe());
  const [editing, setEditing] = useState(!master);
  const [sheet, setSheet] = useState<AttachedSheet | null>(null);
  const [pasted, setPasted] = useState("");
  const [tab, setTab] = useState(master?.tab || "System Details");
  const [result, setResult] = useState<{ ok: boolean; new?: number; updated?: number; total?: number; error?: string } | null>(null);
  const [error, setError] = useState("");
  const link = sheet ? sheet.id : pasted.trim();

  async function save() {
    setError("");
    try {
      const r = await put<{ ok: boolean; new?: number; updated?: number; total?: number; error?: string }>(
        "/api/fms/master", { link, tab, source: sheet?.source ?? "shared" });
      setResult(r);
      if (r.ok) setEditing(false);
      onSaved();
    } catch (e) {
      setError(errText(e));
    }
  }

  if (master && !editing) {
    return (
      <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-line bg-surface p-3 text-[13.5px]">
        <span className="text-ink-2">
          Company system list:{" "}
          <a className="text-accent hover:underline" href={`https://docs.google.com/spreadsheets/d/${master.spreadsheet_id}/edit`} target="_blank" rel="noreferrer">
            sheet <ExternalLink size={11} className="inline" />
          </a>
          {" "}· tab {master.tab}
          {master.total != null && ` · ${master.total} system`}
          {master.last_sync_at && ` · read ${timeAgo(master.last_sync_at)}`} (refreshes every 15 minutes)
        </span>
        {companyWide && <><button className={btnGhost} disabled={!!busy} onClick={() => act("sync", () => post("/api/fms/master/sync"))}>
          <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} className={busy === "sync" ? "animate-spin" : ""} /> Update from sheet now</span>
        </button>
        <button className="text-[12.5px] text-ink-3 hover:text-ink" onClick={() => setEditing(true)}>Change sheet</button></>}
        {master.last_error && <div className="w-full"><ErrorNote text={master.last_error} /></div>}
        {master.skipped && master.skipped.length > 0 && (
          <p className="w-full text-[12.5px] text-attn">
            {master.skipped.length} rows skipped: {master.skipped.slice(0, 3).map((s) => `row ${s.row} (${s.name}): ${s.reason}`).join("; ")}
          </p>
        )}
      </div>
    );
  }

  if (!companyWide) return null;
  return (
    <div className="mb-6 rounded-xl border border-line-strong bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-[15px] font-semibold">Connect the company system list</h3>
          <p className="mt-1 max-w-2xl text-[13px] text-ink-2">
            Pick the Google Sheet that lists every system by department (for example &quot;System Creation FMS&quot;, tab
            &quot;System Details&quot;). BSM AI only reads it: each system&apos;s Department, Status, Format, PC, HOD, Owner and
            links appear here and refresh every 15 minutes. Nothing is written to the sheet.
          </p>
        </div>
        {master && <button aria-label="Close" onClick={() => setEditing(false)} className="text-ink-3 hover:text-ink"><X size={16} /></button>}
      </div>
      <div className="mt-3 grid max-w-3xl gap-3 md:grid-cols-[1fr_200px]">
        <div className="text-[13px] text-ink-2">Sheet
          <div className="mt-1 flex items-center gap-2">
            <SheetPicker selected={sheet ? [sheet] : []} onAdd={(s) => { setSheet(s); setPasted(""); }} />
            <input className={inputCls} value={sheet ? sheet.name : pasted} placeholder="Pick one, or paste a sheet link"
              onChange={(e) => { setSheet(null); setPasted(e.target.value); }} />
          </div>
        </div>
        <label className="text-[13px] text-ink-2">Tab
          <input className={`${inputCls} mt-1`} value={tab} onChange={(e) => setTab(e.target.value)} />
        </label>
      </div>
      <button className={`${btnPrimary} mt-3`} disabled={!link || !!busy} onClick={() => act("master", save)}>
        {busy === "master" ? "Reading..." : "Connect and read"}
      </button>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
      {result && !result.ok && result.error && <div className="mt-3"><ErrorNote text={result.error} /></div>}
    </div>
  );
}

function ImportBox({ onDone, onClose }: { onDone: () => void; onClose: () => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ new: number; updated: number; skipped: { row: number; reason: string }[] } | null>(null);
  const [busy, setBusy] = useState(false);

  async function send() {
    setBusy(true);
    setError("");
    try {
      setResult(await post("/api/fms/import", { text }));
      onDone();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mb-6 rounded-xl border border-line-strong bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-[15px] font-semibold">Import a system list</h3>
          <p className="mt-1 text-[13px] text-ink-2">
            Copy from Excel or Google Sheets and paste here, or choose a .csv file. The first line holds the column names:
            Department, System, Format, Link, Status. Importing again adds new systems and updates existing ones; nothing is deleted.
          </p>
        </div>
        <button aria-label="Close" onClick={onClose} className="text-ink-3 hover:text-ink"><X size={16} /></button>
      </div>
      <textarea className={`${inputCls} mt-3 h-36 font-mono text-[13px]`} value={text} onChange={(e) => setText(e.target.value)}
        placeholder={"Department,System,Format,Link,Status\nProduction,Grey to Program FMS,FMS,https://docs.google.com/spreadsheets/d/.../edit,Roll out"} />
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label className={`${btnGhost} cursor-pointer`}>
          Choose a .csv file
          <input type="file" accept=".csv,.tsv,.txt,text/csv" className="sr-only"
            onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText(await f.text()); }} />
        </label>
        <button className={btnPrimary} disabled={!text.trim() || busy} onClick={send}>{busy ? "Importing..." : "Import"}</button>
      </div>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
      {result && (
        <div className="mt-3 text-[13.5px]">
          <p>{result.new} added, {result.updated} updated{result.skipped.length > 0 && `, ${result.skipped.length} skipped`}.</p>
          {result.skipped.length > 0 && (
            <ul className="mt-1 text-[12.5px] text-attn">
              {result.skipped.map((s) => <li key={s.row}>Line {s.row}: {s.reason}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function SystemDrawer({ dept, system, onClose, onChanged, onNext }: { dept: Dept; system: System; onClose: () => void; onChanged: () => void; onNext?: () => void }) {
  const me = useMe();
  const edit = can(me, "fms", "edit");
  const [setting, setSetting] = useState((system.state === "setup_baaki" && !system.proposal) || system.state === "layout_badla");
  const [answers, setAnswers] = useState(0); // saved here so far: each one changes the skill's text
  const sheetBased = Boolean(system.spreadsheet_id);
  const linked = system.links.find(isSheet);
  const counted = system.counted ?? (system.tab ? [system.tab] : []);

  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div role="dialog" aria-label={system.name} className="scroll-thin h-full w-full max-w-[760px] overflow-y-auto bg-paper p-4 shadow-xl md:p-6"
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-[17px] font-semibold">{system.name}</h2>
            <p className="mt-0.5 text-[13px] text-ink-3">
              {dept.name}{system.format && ` · ${system.format}`} · {system.status || "no status"}
              {system.last_read_at && ` · read ${timeAgo(system.last_read_at)}`}
            </p>
            {(system.pc || system.hod || system.owner) && (
              <p className="mt-0.5 text-[13px] text-ink-2">
                {[system.pc && `PC: ${system.pc}`, system.hod && `HOD: ${system.hod}`, system.owner && `Owner: ${system.owner}`].filter(Boolean).join(" · ")}
              </p>
            )}
            <div className="mt-2"><Links system={system} /></div>
          </div>
          <button aria-label="Close" onClick={onClose} className="text-ink-3 hover:text-ink"><X size={18} /></button>
        </div>
        {system.last_error && <div className="mt-3"><ErrorNote text={system.last_error} /></div>}
        {!system.in_sheet && <p className="mt-3 text-[13px] text-attn">This system is no longer in the company system list. It has not been removed here.</p>}

        {(system.state === "juda" || CANT_READ.has(system.state)) && <div className="mt-6"><FmsQuestions systemId={system.id} edit={edit} onSaved={() => { setAnswers((n) => n + 1); onChanged(); }} onNext={onNext} /></div>}

        <Section title="Setup" note={sheetBased ? "Which tabs, which stages, which doer. Once confirmed, the score and the skill are built." : sheetNote(system.format, system.links)}>
          {edit && sheetBased && !setting && system.state === "setup_baaki" && system.proposal && (
            <Proposal system={system} onDone={() => { onChanged(); onClose(); }} onManual={() => setSetting(true)} />
          )}
          {sheetBased && (!edit || (!setting && !(system.state === "setup_baaki" && system.proposal))) && (
            <div className="text-[14px]">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-ink-2">{system.state === "juda" ? `Connected${counted.length ? `, ${counted.length === 1 ? "tab" : "tabs counted together"}: ${counted.join(", ")}` : ""}.` : STATE_TEXT[system.state]}</span>
                {edit && <button className={btnGhost} onClick={() => setSetting(true)}>{system.uncounted?.length ? "Choose tabs" : system.state === "juda" ? "Confirm again" : "Set up"}</button>}
              </div>
              {(system.uncounted?.length ?? 0) > 0 && <p className="mt-2 break-words text-[13px] text-attn">{uncountedNote(system.uncounted!)}</p>}
            </div>
          )}
          {edit && setting && (
            <SystemForm deptId={dept.id}
              setup={{ id: system.id, name: system.name, spreadsheet_id: system.spreadsheet_id || sheetId(linked?.url ?? ""), source: system.source, counted }}
              onDone={() => { setSetting(false); onChanged(); onClose(); }} onCancel={() => setSetting(false)} />
          )}
          {!sheetBased && !setting && (
            <div className="flex flex-wrap items-center gap-3">
              {edit && linked && system.state === "sirf_link" && <button className={btnGhost} onClick={() => setSetting(true)}>Score it too</button>}
              {system.link && <a className="text-[14px] text-accent hover:underline" href={system.link} target="_blank" rel="noreferrer">Open link</a>}
            </div>
          )}
        </Section>

        {system.health && <Health system={system} />}

        {system.skill_id && <SkillBox key={answers} id={system.skill_id} systemId={system.id} />}

        {(sheetBased || system.check) && <Section title="Last accuracy check">
          {system.check ? (
            <p className={`text-[14px] ${system.check.match ? "text-ok" : "text-bad"}`}>
              {system.check.match ? "✓ Matches the sheet" : "✗ Differs from the sheet"}: {system.check.doer}, {day(system.check.date_from)} to {day(system.check.date_to)},
              {" "}{timeAgo(system.check.checked_at)}.
            </p>
          ) : (
            <p className="text-[14px] text-ink-2">Not checked yet.{mayRunCompanyWide(me) && <> Run one from the <Link className="text-accent hover:underline" href="/fms?tab=check">Accuracy check</Link> tab.</>}</p>
          )}
        </Section>}
      </div>
    </div>
  );
}

function Proposal({ system, onDone, onManual }: { system: System; onDone: () => void; onManual: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const p = system.proposal!;
  const parts = p.parts ?? []; // none from an older look: it knew one tab only
  const [ticks, setTicks] = useState(() => firstTicks(parts));
  const shown = parts.length ? parts.filter((x) => ticks.includes(x.tab)) : [{ tab: p.tab ?? "", stages: p.stages ?? [] }];

  async function connect() {
    setBusy(true);
    setError("");
    try {
      await post(`/api/fms/systems/${system.id}/accept`, parts.length ? { tabs: ticks } : undefined);
      onDone();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  if (p.error) {
    return (
      <div className="text-[14px]">
        <p className="font-medium text-bad">{notFound(p)?.title}</p>
        <p className="mt-1 text-ink-2">{p.error}</p>
        <div className="mt-2 flex gap-2">
          <button className={btnGhost} onClick={onManual}>Set up manually</button>
        </div>
      </div>
    );
  }
  return (
    <div className="text-[14px]">
      <p className="text-ink-2">
        {parts.length > 1 ? (
          <>BSM AI opened the sheet{p.source === "mine" && " (from your Drive)"}: {parts.length} tabs have stages. The ticked ones count together as this system.</>
        ) : (
          <>BSM AI opened the sheet: tab <b>{p.tab}</b>{p.source === "mine" && " (from your Drive)"}, {p.stages?.length} stages, {p.jobs} jobs found
            {p.unparsed ? `, ${p.unparsed} dates not understood` : ""}.</>
        )}
      </p>
      {parts.length > 1 && <TabTicks parts={parts} ticks={ticks} onChange={setTicks} disabled={busy} />}
      {unreadNote(p.unread) && <p className="mt-1 break-words text-[13px] text-attn">{unreadNote(p.unread)}</p>}
      {shown.map((x) => (
        <div key={x.tab} className="mt-3">
          {parts.length > 1 && <p className="break-words font-medium">{x.tab}</p>}
          <ol className="mt-1 list-decimal space-y-0.5 pl-5">
            {x.stages.map((st, i) => (
              <li key={i}>{st.name} <span className="text-ink-3">— doer: {st.doer_col != null ? "from the sheet's Doer column" : st.doer || "?"}</span></li>
            ))}
          </ol>
        </div>
      ))}
      {p.to_check.length > 0 && (
        <p className="mt-2 text-[13px] text-attn">Look at this first: {p.to_check.join("; ")}. {parts.length > 1 ? "Change the ticks if they are wrong; to change the stages, press Edit manually." : "To change the tab or the stages, press Edit manually."}</p>
      )}
      {p.tabs && <p className="mt-2 text-[12.5px] text-ink-3">Tabs: {p.tabs.join(", ")}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className={btnPrimary} disabled={busy || !shown.length} onClick={connect}>
          {busy ? "Connecting..." : "Looks right, connect"}
        </button>
        <button className={btnGhost} disabled={busy} onClick={onManual}>Edit manually</button>
      </div>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
    </div>
  );
}

function Health({ system }: { system: System }) {
  const h = system.health!;
  const tabs = (system.tabs ?? []).map((t) => t.trim().toLowerCase());
  const items: [boolean, string][] = [
    [h.check_status === 0, h.check_status === 0 ? "No CHECK STATUS cells" : `${h.check_status} CHECK STATUS cells: the Rules tab has no row for that Stage + Status`],
    [h.duplicate === 0, h.duplicate === 0 ? "No DUPLICATE rows" : `${h.duplicate} DUPLICATE rows: the source data looks pasted twice`],
    [h.unparsed === 0, h.unparsed === 0 ? "All Plan/Actual dates understood" : `${h.unparsed} Plan/Actual cells are not dates`],
  ];
  if (system.tabs) {
    items.push([tabs.includes("rules"), tabs.includes("rules") ? "Rules tab present" : "Rules tab missing"]);
    items.push([tabs.some((t) => t.startsWith("how to use")), tabs.some((t) => t.startsWith("how to use")) ? "How to use tab present" : "How to use tab missing"]);
  }
  return (
    <Section title="Sheet health" note={`${h.rows} rows read. Checks for the mistakes that spoil the score, as listed in the playbook.`}>
      <ul className="space-y-1 text-[14px]">
        {items.map(([ok, text]) => <li key={text} className={ok ? "text-ok" : "text-attn"}>{ok ? "✓" : "⚠"} {text}</li>)}
      </ul>
    </Section>
  );
}

function SkillBox({ id, systemId }: { id: string; systemId: string }) {
  const [skill, setSkill] = useState<Skill | null>(null);
  const [text, setText] = useState("");
  const edit = can(useMe(), "fms", "edit");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Skill[]>("/api/skills").then((all) => {
      const s = all.find((x) => x.id === id) ?? null;
      setSkill(s);
      setText(s?.content ?? "");
    }).catch((e) => setError(errText(e)));
  }, [id]);

  async function save() {
    if (!skill) return;
    setBusy(true);
    setError("");
    try {
      const s = await put<Skill>(`/api/skills/${id}`, { name: skill.name, description: skill.description, content: text, bots: skill.bots });
      setSkill(s);
      setNote("Saved. Setting the system up again will no longer change this text.");
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function redraft() {
    if ((skill?.edited || text !== skill?.content) &&
        !window.confirm("Your text will be replaced by a new draft from the sheet. Continue?")) return;
    setBusy(true);
    setError("");
    try {
      const s = await post<Skill>(`/api/fms/systems/${systemId}/skill/redraft`);
      setSkill(s);
      setText(s.content);
      setNote("New draft written from the sheet.");
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Skill (how this system works)" note="BSM AI reads this when a chat question is about this system. If it is wrong or incomplete, fix it here.">
      {error && <ErrorNote text={error} />}
      {skill && (
        <>
          <textarea className={`${inputCls} h-72 font-mono text-[13px]`} aria-label="Skill text" readOnly={!edit} value={text} onChange={(e) => { setText(e.target.value); setNote(""); }} />
          {edit && <div className="mt-2 flex flex-wrap items-center gap-2">
            <button className={btnPrimary} disabled={busy || !text.trim() || text === skill.content} onClick={save}>Save</button>
            <button className={btnGhost} disabled={busy} onClick={redraft}>Redraft from sheet</button>
            {skill.edited && <span className="text-[12.5px] text-ink-3">Edited by you</span>}
            {note && <span className="text-[12.5px] text-ok">{note}</span>}
          </div>}
        </>
      )}
    </Section>
  );
}

// ---- Accuracy check ----------------------------------------------------------------------

function CheckTab() {
  const [sheet, setSheet] = useState<AttachedSheet | null>(null);
  const [pasted, setPasted] = useState("");
  const [tab, setTab] = useState("Task Count");
  const [doer, setDoer] = useState("");
  const [result, setResult] = useState<CheckResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [jobs, setJobs] = useState<JobFilter | null>(null);

  const id = sheet?.id ?? sheetId(pasted);

  async function run() {
    setBusy(true);
    setError("");
    try {
      const r = await post<CheckResult>("/api/fms/check", { sheet_id: id, source: sheet?.source ?? "shared", tab, doer });
      setResult(r);
      if (!doer) setDoer(r.doer);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <p className="mb-4 max-w-2xl text-[14px] text-ink-2">
        Pick a doer&apos;s scoring sheet (for example their Task Count tab). For the same From–To dates and the same doer, BSM AI
        counts Planned, Actual, Late, On time and Pending for each system itself. ✓ only when all five match; a matching score with different counts is still ✗.
      </p>
      <div className="grid max-w-3xl gap-3 md:grid-cols-2">
        <div className="text-[13px] text-ink-2 md:col-span-2">Scoring sheet
          <div className="mt-1 flex items-center gap-2">
            <SheetPicker selected={sheet ? [sheet] : []} onAdd={(s) => { setSheet(s); setPasted(""); }} />
            <input className={inputCls} value={sheet ? sheet.name : pasted} placeholder="Pick one, or paste a sheet link"
              onChange={(e) => { setSheet(null); setPasted(e.target.value); }} />
          </div>
        </div>
        <label className="text-[13px] text-ink-2">Tab
          <input className={`${inputCls} mt-1`} value={tab} onChange={(e) => setTab(e.target.value)} />
        </label>
        <label className="text-[13px] text-ink-2">Doer (as written in the FMS sheets)
          <input className={`${inputCls} mt-1`} value={doer} onChange={(e) => setDoer(e.target.value)} placeholder="Remembered after the first time" />
        </label>
      </div>
      <button className={`${btnPrimary} mt-4`} disabled={!id || busy} onClick={run}>{busy ? "Comparing..." : "Run check"}</button>
      {error && <div className="mt-4"><ErrorNote text={error} /></div>}

      {result && (
        <div className="mt-6">
          <p className="text-[14px]">
            <b>{result.doer}</b>, {day(result.date_from)} to {day(result.date_to)}:{" "}
            <span className="text-ok">✓ {result.matched} match</span>
            {result.mismatched > 0 && <span className="text-bad"> · ✗ {result.mismatched} differ</span>}
          </p>
          <div className="mt-3 overflow-x-auto rounded-lg border border-line">
            <table className="w-full text-[13.5px] tabular-nums">
              <thead className="text-left text-[12px] text-ink-3">
                <tr className="border-b border-line">
                  <th className="px-2 py-1.5 font-medium">System</th>
                  {COUNT_COLS.map((c) => <th key={c.key} className="px-2 py-1.5 text-right font-medium">{c.label}</th>)}
                  <th className="px-2 py-1.5 text-right font-medium">Score</th>
                  <th className="px-2 py-1.5 font-medium">Result</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.row} className="border-b border-line align-top last:border-0">
                    <td className="px-2 py-1.5">
                      <div className="font-medium">{r.name}</div>
                      <div className="text-[11.5px] text-ink-3">sheet row {r.row}{r.ours && " · top: sheet, bottom: BSM AI"}</div>
                    </td>
                    {COUNT_COLS.map((c) => {
                      const differs = r.ours && r.ours[c.key] !== r.sheet[c.key];
                      return (
                        <td key={c.key} className="px-2 py-1.5 text-right">
                          <div>{r.sheet[c.key] ?? "—"}</div>
                          {r.ours && <div className={differs ? "font-semibold text-bad" : "text-ink-3"}>{r.ours[c.key]}</div>}
                        </td>
                      );
                    })}
                    <td className="px-2 py-1.5 text-right">
                      <div>{r.sheet.scoring ?? "—"}</div>
                      {r.ours && <div className="text-ink-3">{r.ours.score_pct ?? "—"}</div>}
                    </td>
                    <td className="px-2 py-1.5">
                      {r.match === true && <span className="text-ok">✓ match</span>}
                      {r.match === false && (
                        <button className="text-left text-bad hover:underline"
                          onClick={() => setJobs({
                            title: `${r.name}: jobs BSM AI counted (${result.doer})`, dept: "",
                            url: `/api/fms/check/${r.system_id}/jobs?${new URLSearchParams({ doer: result.doer, date_from: result.date_from, date_to: result.date_to })}`,
                          })}>
                          ✗ differs · see jobs
                        </button>
                      )}
                      {r.match === null && (
                        <span className="text-attn">
                          {r.flag === "ref" ? "#REF! or empty in the sheet" : r.flag === "twice" ? "Listed twice, not counted"
                            : r.flag === "setup" ? "Setup pending in BSM AI" : "System not found"}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {jobs && <JobsPanel filter={jobs} onClose={() => setJobs(null)} />}
    </div>
  );
}
