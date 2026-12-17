"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ExternalLink, RefreshCw, Upload, X } from "lucide-react";
import { ErrorNote, Page, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { SheetPicker } from "@/components/SheetPicker";
import DepartmentScore, { JobsPanel, SystemForm, errText, sheetId, type JobFilter } from "@/components/DepartmentScore";
import { api, post, put, timeAgo, type AttachedSheet } from "@/lib/api";

type State = "juda" | "setup_baaki" | "sheet_nahi_khuli" | "layout_badla" | "sirf_link" | "band";
type LastCheck = { match: boolean; checked_at: number; doer: string; date_from: string; date_to: string };
type System = {
  id: string; name: string; format: string; status: string; state: State; kind: string; link: string; tab: string;
  source: string; spreadsheet_id: string; last_read_at: number | null; last_error: string; skill_id: string | null;
  check: LastCheck | null; pc: string; hod: string; owner: string; links: { kind: string; url: string }[];
  in_sheet: boolean; from_sheet: boolean; tabs: string[] | null;
  proposal: { error?: string; tab?: string; source?: string; jobs?: number; unparsed?: number; tabs?: string[];
    stages?: { name: string; doer: string; doer_col: number | null }[] } | null;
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

const TABS = [
  { id: "systems", label: "Systems" },
  { id: "score", label: "Score" },
  { id: "check", label: "Accuracy check" },
] as const;

const STATE_TEXT: Record<State, string> = {
  juda: "Juda", setup_baaki: "Setup baaki", sheet_nahi_khuli: "Sheet nahi khuli", layout_badla: "Layout badla",
  sirf_link: "Sirf link", band: "Roll out nahi",
};
const STATE_CLS: Record<State, string> = {
  juda: "bg-ok-soft text-ok", setup_baaki: "bg-attn-soft text-attn", sheet_nahi_khuli: "bg-bad-soft text-bad",
  layout_badla: "bg-bad-soft text-bad", sirf_link: "bg-paper text-ink-3", band: "bg-paper text-ink-3",
};
const COUNT_COLS: { key: keyof Counts; label: string }[] = [
  { key: "planned", label: "Planned" }, { key: "actual", label: "Actual" }, { key: "late", label: "Late" },
  { key: "on_time", label: "Time pe" }, { key: "pending", label: "Baaki" },
];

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

function FmsPanel() {
  const params = useSearchParams();
  const router = useRouter();
  const tab = TABS.some((t) => t.id === params.get("tab")) ? params.get("tab")! : "systems";
  const [admin, setAdmin] = useState<boolean | null>(null);

  useEffect(() => {
    api<{ admin?: boolean }>("/api/me").then((m) => setAdmin(Boolean(m.admin))).catch(() => setAdmin(false));
  }, []);

  return (
    <Page title="FMS"
      intro="Har department ke systems ek jagah: sheet jodo, har system ka kaam ka tareeka (skill) likho, aur BSM AI ke number company ki scoring sheet se milao.">
      {admin === false && <ErrorNote text="Ye page sirf admin ke liye hai." />}
      {admin && (
        <>
          <div role="tablist" className="mb-6 flex gap-1 border-b border-line">
            {TABS.map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id}
                onClick={() => router.replace(`/fms?tab=${t.id}`)}
                className={`-mb-px border-b-2 px-3 py-2 text-[14px] font-medium ${tab === t.id ? "border-indigo text-ink" : "border-transparent text-ink-3 hover:text-ink"}`}>
                {t.label}
              </button>
            ))}
          </div>
          {tab === "systems" && <SystemsTab />}
          {tab === "score" && <DepartmentScore />}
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
type Auto = { running: boolean; done: number; total: number; found: number; failed: number };
type Panel = { departments: Dept[]; summary: SummaryRow[]; master: Master | null; autodetect: Auto };

const GROUPS: { id: Group; label: string }[] = [
  { id: "roll_out", label: "Roll out" }, { id: "alignment", label: "Alignment / Creation / Planned" },
  { id: "hold", label: "Hold" }, { id: "closed", label: "Closed" }, { id: "none", label: "Status nahi" },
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

const filterCls = inputCls.replace("w-full", "w-auto");

function SystemsTab() {
  const [data, setData] = useState<Panel | null>(null);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState<{ dept: Dept; system: System } | null>(null);
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<Group | "">("roll_out");
  const [fmt, setFmt] = useState("");
  const [pc, setPc] = useState("");
  const [state, setState] = useState<State | "">("");
  const [onlyDept, setOnlyDept] = useState("");

  const load = useCallback(() => {
    api<Panel>("/api/fms").then((d) => { setData(d); setError(""); }).catch((e) => setError(errText(e)));
  }, []);
  useEffect(load, [load]);

  const running = data?.autodetect.running ?? false;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [running, load]);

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
  const ready = all.filter((s) => s.state === "setup_baaki" && s.proposal && !s.proposal.error).length;
  const needle = q.trim().toLowerCase();
  const shown = (s: System) =>
    (!needle || [s.name, s.pc, s.hod, s.owner].some((v) => v.toLowerCase().includes(needle))) &&
    (!group || groupOf(s.status) === group) && (!fmt || s.format === fmt) && (!pc || s.pc === pc) &&
    (!state || s.state === state);
  const depts = (data?.departments ?? [])
    .filter((d) => !onlyDept || d.name === onlyDept)
    .map((d) => ({ ...d, list: d.systems.filter(shown) }))
    .filter((d) => d.list.length > 0);

  return (
    <div>
      {data && <MasterCard master={data.master} busy={busy} onSaved={load} act={act} />}
      {error && <div className="mb-4"><ErrorNote text={error} /></div>}

      {data && data.summary.length > 0 && (
        <SummaryTable rows={data.summary} active={onlyDept} onPick={(d) => setOnlyDept(onlyDept === d ? "" : d)} />
      )}

      {data && all.length > 0 && (
        <div className="mb-5 rounded-xl border border-line bg-surface p-3 text-[13.5px]">
          {running ? (
            <p className="text-ink-2">
              <RefreshCw size={13} className="mr-1.5 inline animate-spin" />
              Sheets khol ke stages dhoondh raha hoon: {data.autodetect.done}/{data.autodetect.total}
              {" "}({data.autodetect.found} mile, {data.autodetect.failed} nahi mile)
            </p>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-ink-2">
                {needSetup} system ka setup baaki{ready > 0 && <>, jinme se <b className="text-ok">{ready} ke stages mil gaye</b>: bas &quot;Theek hai&quot; dabao</>}.
              </span>
              {needSetup > 0 && (
                <button className={btnGhost} disabled={!!busy} onClick={() => act("auto", () => post("/api/fms/autodetect"))}>
                  Sab FMS ke stages dhoondo
                </button>
              )}
              <button className={btnGhost} disabled={!!busy} onClick={() => act("refresh", () => post("/api/departments/refresh"))}>
                <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} className={busy === "refresh" ? "animate-spin" : ""} /> Score abhi update karo</span>
              </button>
            </div>
          )}
        </div>
      )}

      {data && all.length > 0 && (
        <div className="mb-5 flex flex-wrap items-center gap-2">
          <input className={`${filterCls} min-w-[200px]`} placeholder="System, PC, HOD dhoondo" value={q} onChange={(e) => setQ(e.target.value)} />
          <select className={filterCls} value={group} onChange={(e) => setGroup(e.target.value as Group | "")} aria-label="Status">
            <option value="">Har status</option>
            {GROUPS.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
          <select className={filterCls} value={fmt} onChange={(e) => setFmt(e.target.value)} aria-label="Format">
            <option value="">Har format</option>
            {formats.map((f) => <option key={f}>{f}</option>)}
          </select>
          <select className={filterCls} value={pc} onChange={(e) => setPc(e.target.value)} aria-label="PC">
            <option value="">Har PC</option>
            {pcs.map((p) => <option key={p}>{p}</option>)}
          </select>
          <select className={filterCls} value={state} onChange={(e) => setState(e.target.value as State | "")} aria-label="BSM AI halat">
            <option value="">BSM AI: sab</option>
            {(Object.keys(STATE_TEXT) as State[]).map((k) => <option key={k} value={k}>{STATE_TEXT[k]}</option>)}
          </select>
          {onlyDept && <button className={btnGhost} onClick={() => setOnlyDept("")}>{onlyDept} <X size={12} className="inline" /></button>}
          <button className="ml-auto text-[12.5px] text-ink-3 hover:text-ink" onClick={() => setImporting((v) => !v)}>
            <span className="inline-flex items-center gap-1"><Upload size={12} /> CSV se daalo</span>
          </button>
        </div>
      )}
      {importing && <ImportBox onDone={load} onClose={() => setImporting(false)} />}

      {data && all.length > 0 && depts.length === 0 && <p className="text-[14px] text-ink-2">Is filter mein koi system nahi.</p>}
      <div className="space-y-7">
        {depts.map((d) => (
          <section key={d.id}>
            <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2">
              <h2 className="text-[16px] font-semibold">{d.name} <span className="font-normal text-ink-3">({d.list.length}{d.list.length !== d.systems.length && ` / ${d.systems.length}`})</span></h2>
              <p className="text-[12.5px] text-ink-2">
                {(Object.keys(STATE_TEXT) as State[]).filter((k) => d.counts[k]).map((k) => `${d.counts[k]} ${STATE_TEXT[k].toLowerCase()}`).join(" · ")}
                {(d.match > 0 || d.mismatch > 0) && (
                  <span> · <span className="text-ok">✓ {d.match} match</span>{d.mismatch > 0 && <span className="text-bad"> · ✗ {d.mismatch} farak</span>}</span>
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
                  {d.list.map((s) => (
                    <tr key={s.id} className={`border-b border-line align-top last:border-0 ${groupOf(s.status) === "roll_out" ? "" : "text-ink-3"}`}>
                      <td className="px-2 py-1.5">
                        <button className="text-left font-medium hover:underline" onClick={() => setOpen({ dept: d, system: s })}>{s.name}</button>
                        {!s.in_sheet && <div className="text-[11.5px] text-attn">System list mein ab nahi hai</div>}
                      </td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.status || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.format || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.pc || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.hod || "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1.5">{s.owner || "—"}</td>
                      <td className="px-2 py-1.5"><Links system={s} /></td>
                      <td className="px-2 py-1.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[12px] font-medium ${STATE_CLS[s.state]}`}>{STATE_TEXT[s.state]}</span>
                          {s.state === "setup_baaki" && s.proposal && !s.proposal.error && (
                            <button className="whitespace-nowrap text-[12.5px] text-indigo hover:underline" onClick={() => setOpen({ dept: d, system: s })}>
                              {s.proposal.stages?.length} stage mile · dekho
                            </button>
                          )}
                          {s.state === "setup_baaki" && s.proposal?.error && <span className="text-[12px] text-bad">stages nahi mile</span>}
                          {s.check && (
                            <span className={`whitespace-nowrap text-[12px] ${s.check.match ? "text-ok" : "text-bad"}`}>
                              {s.check.match ? "✓ match" : "✗ farak"}
                            </span>
                          )}
                          {s.health && (s.health.check_status > 0 || s.health.duplicate > 0) && (
                            <span className="whitespace-nowrap text-[12px] text-attn" title="Sheet ki sehat">⚠ sheet</span>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        ))}
      </div>
      {open && <SystemDrawer dept={open.dept} system={open.system} onClose={() => setOpen(null)} onChanged={load} />}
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
          Company ki system list:{" "}
          <a className="text-indigo hover:underline" href={`https://docs.google.com/spreadsheets/d/${master.spreadsheet_id}/edit`} target="_blank" rel="noreferrer">
            sheet <ExternalLink size={11} className="inline" />
          </a>
          {" "}· tab {master.tab}
          {master.total != null && ` · ${master.total} system`}
          {master.last_sync_at && ` · padhi ${timeAgo(master.last_sync_at)}`} (har 15 minute mein khud)
        </span>
        <button className={btnGhost} disabled={!!busy} onClick={() => act("sync", () => post("/api/fms/master/sync"))}>
          <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} className={busy === "sync" ? "animate-spin" : ""} /> Sheet se abhi update karo</span>
        </button>
        <button className="text-[12.5px] text-ink-3 hover:text-ink" onClick={() => setEditing(true)}>Sheet badlo</button>
        {master.last_error && <div className="w-full"><ErrorNote text={master.last_error} /></div>}
        {master.skipped && master.skipped.length > 0 && (
          <p className="w-full text-[12.5px] text-attn">
            {master.skipped.length} row chhodi: {master.skipped.slice(0, 3).map((s) => `row ${s.row} (${s.name}): ${s.reason}`).join("; ")}
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="mb-6 rounded-xl border border-line-strong bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-[15px] font-semibold">Company ki system list jodo</h3>
          <p className="mt-1 max-w-2xl text-[13px] text-ink-2">
            Wo Google Sheet chuno jisme saare systems department-wise likhe hain (jaise &quot;System Creation FMS&quot;, tab
            &quot;System Details&quot;). BSM AI usse sirf padhega: har system ka Department, Status, Format, PC, HOD, Owner aur
            uske saare links yahan aa jayenge, aur har 15 minute mein khud update honge. Sheet mein kuch nahi likha jayega.
          </p>
        </div>
        {master && <button aria-label="Band karo" onClick={() => setEditing(false)} className="text-ink-3 hover:text-ink"><X size={16} /></button>}
      </div>
      <div className="mt-3 grid max-w-3xl gap-3 md:grid-cols-[1fr_200px]">
        <div className="text-[13px] text-ink-2">Sheet
          <div className="mt-1 flex items-center gap-2">
            <SheetPicker selected={sheet ? [sheet] : []} onAdd={(s) => { setSheet(s); setPasted(""); }} />
            <input className={inputCls} value={sheet ? sheet.name : pasted} placeholder="Chuno, ya sheet ka link paste karo"
              onChange={(e) => { setSheet(null); setPasted(e.target.value); }} />
          </div>
        </div>
        <label className="text-[13px] text-ink-2">Tab
          <input className={`${inputCls} mt-1`} value={tab} onChange={(e) => setTab(e.target.value)} />
        </label>
      </div>
      <button className={`${btnPrimary} mt-3`} disabled={!link || !!busy} onClick={() => act("master", save)}>
        {busy === "master" ? "Padh raha hoon..." : "Jodo aur padho"}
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
          <h3 className="text-[15px] font-semibold">System list import karo</h3>
          <p className="mt-1 text-[13px] text-ink-2">
            Excel ya Google Sheet se copy karke paste karo, ya .csv file chuno. Pehli line mein column ke naam:
            Department, System, Format, Link, Status. Dobara import karne se naye jud jaate hain aur purane update hote hain; kuch delete nahi hota.
          </p>
        </div>
        <button aria-label="Band karo" onClick={onClose} className="text-ink-3 hover:text-ink"><X size={16} /></button>
      </div>
      <textarea className={`${inputCls} mt-3 h-36 font-mono text-[13px]`} value={text} onChange={(e) => setText(e.target.value)}
        placeholder={"Department,System,Format,Link,Status\nProduction,Grey to Program FMS,FMS,https://docs.google.com/spreadsheets/d/.../edit,Roll out"} />
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label className={`${btnGhost} cursor-pointer`}>
          .csv file chuno
          <input type="file" accept=".csv,.tsv,.txt,text/csv" className="sr-only"
            onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText(await f.text()); }} />
        </label>
        <button className={btnPrimary} disabled={!text.trim() || busy} onClick={send}>{busy ? "Import ho raha hai..." : "Import karo"}</button>
      </div>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
      {result && (
        <div className="mt-3 text-[13.5px]">
          <p>{result.new} naye jude, {result.updated} update hue{result.skipped.length > 0 && `, ${result.skipped.length} chhode`}.</p>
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

function SystemDrawer({ dept, system, onClose, onChanged }: { dept: Dept; system: System; onClose: () => void; onChanged: () => void }) {
  const [setting, setSetting] = useState((system.state === "setup_baaki" && !system.proposal) || system.state === "layout_badla");
  const sheetBased = Boolean(system.spreadsheet_id);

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
              {dept.name}{system.format && ` · ${system.format}`} · {system.status || "status nahi"}
              {system.last_read_at && ` · padha ${timeAgo(system.last_read_at)}`}
            </p>
            {(system.pc || system.hod || system.owner) && (
              <p className="mt-0.5 text-[13px] text-ink-2">
                {[system.pc && `PC: ${system.pc}`, system.hod && `HOD: ${system.hod}`, system.owner && `Owner: ${system.owner}`].filter(Boolean).join(" · ")}
              </p>
            )}
            <div className="mt-2"><Links system={system} /></div>
          </div>
          <button aria-label="Band karo" onClick={onClose} className="text-ink-3 hover:text-ink"><X size={18} /></button>
        </div>
        {system.last_error && <div className="mt-3"><ErrorNote text={system.last_error} /></div>}
        {!system.in_sheet && <p className="mt-3 text-[13px] text-attn">Ye system company ki system list mein ab nahi hai. Yahan se hataya nahi gaya.</p>}

        <Section title="Setup" note={sheetBased ? "Kaunsa tab, kaunse stages, kaun doer. Ye pakka hote hi score aur skill bante hain." : "Ye system Google Sheet nahi hai, isliye sirf link rahega."}>
          {sheetBased && !setting && system.state === "setup_baaki" && system.proposal && (
            <Proposal system={system} onDone={() => { onChanged(); onClose(); }} onManual={() => setSetting(true)} />
          )}
          {sheetBased && !setting && !(system.state === "setup_baaki" && system.proposal) && (
            <div className="flex flex-wrap items-center gap-2 text-[14px]">
              <span className="text-ink-2">{system.state === "juda" ? `Juda hai${system.tab ? `, tab: ${system.tab}` : ""}.` : STATE_TEXT[system.state]}</span>
              <button className={btnGhost} onClick={() => setSetting(true)}>{system.state === "juda" ? "Dobara pakka karo" : "Setup karo"}</button>
            </div>
          )}
          {sheetBased && setting && (
            <SystemForm deptId={dept.id}
              setup={{ id: system.id, name: system.name, spreadsheet_id: system.spreadsheet_id, source: system.source, tab: system.tab }}
              onDone={() => { setSetting(false); onChanged(); onClose(); }} onCancel={() => setSetting(false)} />
          )}
          {!sheetBased && system.link && (
            <a className="text-[14px] text-indigo hover:underline" href={system.link} target="_blank" rel="noreferrer">Link kholo</a>
          )}
        </Section>

        {system.health && <Health system={system} />}

        {system.skill_id && <SkillBox id={system.skill_id} systemId={system.id} />}

        <Section title="Pichhla accuracy check">
          {system.check ? (
            <p className={`text-[14px] ${system.check.match ? "text-ok" : "text-bad"}`}>
              {system.check.match ? "✓ Sheet se match" : "✗ Sheet se farak"}: {system.check.doer}, {day(system.check.date_from)} se {day(system.check.date_to)},
              {" "}{timeAgo(system.check.checked_at)}.
            </p>
          ) : (
            <p className="text-[14px] text-ink-2">Abhi check nahi hua. <Link className="text-indigo hover:underline" href="/fms?tab=check">Accuracy check</Link> tab se karo.</p>
          )}
        </Section>
      </div>
    </div>
  );
}

function Proposal({ system, onDone, onManual }: { system: System; onDone: () => void; onManual: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const p = system.proposal!;

  async function run(path: string) {
    setBusy(true);
    setError("");
    try {
      await post(path);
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
        <p className="text-bad">BSM AI ko is sheet mein stages nahi mile: {p.error}</p>
        <div className="mt-2 flex gap-2">
          <button className={btnGhost} onClick={onManual}>Khud setup karo</button>
        </div>
      </div>
    );
  }
  return (
    <div className="text-[14px]">
      <p className="text-ink-2">
        BSM AI ne sheet kholi: tab <b>{p.tab}</b>{p.source === "mine" && " (aapki Drive se)"}, {p.stages?.length} stage, {p.jobs} kaam mile
        {p.unparsed ? `, ${p.unparsed} date samajh nahi aayi` : ""}.
      </p>
      <ol className="mt-2 list-decimal space-y-0.5 pl-5">
        {p.stages?.map((st, i) => (
          <li key={i}>{st.name} <span className="text-ink-3">— doer: {st.doer_col != null ? "sheet ke Doer column se" : st.doer || "?"}</span></li>
        ))}
      </ol>
      {p.tabs && <p className="mt-2 text-[12.5px] text-ink-3">Tabs: {p.tabs.join(", ")}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className={btnPrimary} disabled={busy} onClick={() => run(`/api/fms/systems/${system.id}/accept`)}>
          {busy ? "Jod raha hoon..." : "Theek hai, jodo"}
        </button>
        <button className={btnGhost} disabled={busy} onClick={onManual}>Khud badlo</button>
      </div>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
    </div>
  );
}

function Health({ system }: { system: System }) {
  const h = system.health!;
  const tabs = (system.tabs ?? []).map((t) => t.trim().toLowerCase());
  const items: [boolean, string][] = [
    [h.check_status === 0, h.check_status === 0 ? "Koi CHECK STATUS nahi" : `${h.check_status} jagah CHECK STATUS: Rules tab mein us Stage + Status ki row nahi hai`],
    [h.duplicate === 0, h.duplicate === 0 ? "Koi DUPLICATE row nahi" : `${h.duplicate} row DUPLICATE: source data dobara paste hua lagta hai`],
    [h.unparsed === 0, h.unparsed === 0 ? "Saari Plan/Actual dates samajh aayi" : `${h.unparsed} Plan/Actual cell date nahi lagi`],
  ];
  if (system.tabs) {
    items.push([tabs.includes("rules"), tabs.includes("rules") ? "Rules tab hai" : "Rules tab nahi mila"]);
    items.push([tabs.some((t) => t.startsWith("how to use")), tabs.some((t) => t.startsWith("how to use")) ? "How to use tab hai" : "How to use tab nahi mila"]);
  }
  return (
    <Section title="Sheet ki sehat" note={`${h.rows} row padhi. Playbook ke hisaab se jo galtiyan score bigaadti hain.`}>
      <ul className="space-y-1 text-[14px]">
        {items.map(([ok, text]) => <li key={text} className={ok ? "text-ok" : "text-attn"}>{ok ? "✓" : "⚠"} {text}</li>)}
      </ul>
    </Section>
  );
}

function SkillBox({ id, systemId }: { id: string; systemId: string }) {
  const [skill, setSkill] = useState<Skill | null>(null);
  const [text, setText] = useState("");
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
      setNote("Save ho gaya. Ab dobara setup karne pe bhi ye text nahi badlega.");
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function redraft() {
    if ((skill?.edited || text !== skill?.content) &&
        !window.confirm("Aapka likha hua text hat jayega aur sheet se naya draft aayega. Aage badhein?")) return;
    setBusy(true);
    setError("");
    try {
      const s = await post<Skill>(`/api/fms/systems/${systemId}/skill/redraft`);
      setSkill(s);
      setText(s.content);
      setNote("Sheet se naya draft likh diya.");
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Skill (kaam ka tareeka)" note="Chat mein is system ka sawaal aane pe BSM AI ye padhta hai. Galat ya adhoora ho to yahin theek karo.">
      {error && <ErrorNote text={error} />}
      {skill && (
        <>
          <textarea className={`${inputCls} h-72 font-mono text-[13px]`} value={text} onChange={(e) => { setText(e.target.value); setNote(""); }} />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button className={btnPrimary} disabled={busy || !text.trim() || text === skill.content} onClick={save}>Save karo</button>
            <button className={btnGhost} disabled={busy} onClick={redraft}>Sheet se dobara draft karo</button>
            {skill.edited && <span className="text-[12.5px] text-ink-3">Aapka edit kiya hua</span>}
            {note && <span className="text-[12.5px] text-ok">{note}</span>}
          </div>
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
        Kisi doer ki scoring sheet chuno (jaise uska Task Count tab). BSM AI usi From–To aur usi doer ke liye har system ke
        Planned, Actual, Late, Time pe aur Baaki khud ginega. Paanchon barabar hon tabhi ✓; score barabar ho par ginti alag ho to bhi ✗.
      </p>
      <div className="grid max-w-3xl gap-3 md:grid-cols-2">
        <div className="text-[13px] text-ink-2 md:col-span-2">Scoring sheet
          <div className="mt-1 flex items-center gap-2">
            <SheetPicker selected={sheet ? [sheet] : []} onAdd={(s) => { setSheet(s); setPasted(""); }} />
            <input className={inputCls} value={sheet ? sheet.name : pasted} placeholder="Chuno, ya sheet ka link paste karo"
              onChange={(e) => { setSheet(null); setPasted(e.target.value); }} />
          </div>
        </div>
        <label className="text-[13px] text-ink-2">Tab
          <input className={`${inputCls} mt-1`} value={tab} onChange={(e) => setTab(e.target.value)} />
        </label>
        <label className="text-[13px] text-ink-2">Doer (FMS sheets mein jaise likha hai)
          <input className={`${inputCls} mt-1`} value={doer} onChange={(e) => setDoer(e.target.value)} placeholder="Pehli baar ke baad yaad rahega" />
        </label>
      </div>
      <button className={`${btnPrimary} mt-4`} disabled={!id || busy} onClick={run}>{busy ? "Mila raha hoon..." : "Check karo"}</button>
      {error && <div className="mt-4"><ErrorNote text={error} /></div>}

      {result && (
        <div className="mt-6">
          <p className="text-[14px]">
            <b>{result.doer}</b>, {day(result.date_from)} se {day(result.date_to)}:{" "}
            <span className="text-ok">✓ {result.matched} match</span>
            {result.mismatched > 0 && <span className="text-bad"> · ✗ {result.mismatched} farak</span>}
          </p>
          <div className="mt-3 overflow-x-auto rounded-lg border border-line">
            <table className="w-full text-[13.5px] tabular-nums">
              <thead className="text-left text-[12px] text-ink-3">
                <tr className="border-b border-line">
                  <th className="px-2 py-1.5 font-medium">System</th>
                  {COUNT_COLS.map((c) => <th key={c.key} className="px-2 py-1.5 text-right font-medium">{c.label}</th>)}
                  <th className="px-2 py-1.5 text-right font-medium">Score</th>
                  <th className="px-2 py-1.5 font-medium">Nateeja</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.row} className="border-b border-line align-top last:border-0">
                    <td className="px-2 py-1.5">
                      <div className="font-medium">{r.name}</div>
                      <div className="text-[11.5px] text-ink-3">sheet row {r.row}{r.ours && " · upar sheet, neeche BSM AI"}</div>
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
                            title: `${r.name}: BSM AI ke kaam (${result.doer})`, dept: "",
                            url: `/api/fms/check/${r.system_id}/jobs?${new URLSearchParams({ doer: result.doer, date_from: result.date_from, date_to: result.date_to })}`,
                          })}>
                          ✗ farak · kaam dekho
                        </button>
                      )}
                      {r.match === null && (
                        <span className="text-attn">
                          {r.flag === "ref" ? "Sheet mein #REF! ya khaali" : r.flag === "twice" ? "Do baar aaya, nahi gina"
                            : r.flag === "setup" ? "BSM AI mein setup baaki" : "System nahi mila"}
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
