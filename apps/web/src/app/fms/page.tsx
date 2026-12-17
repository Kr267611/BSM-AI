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
  check: LastCheck | null;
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

function SystemsTab() {
  const [data, setData] = useState<Dept[] | null>(null);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<{ dept: Dept; system: System } | null>(null);

  const load = useCallback(() => {
    api<{ departments: Dept[] }>("/api/fms").then((d) => { setData(d.departments); setError(""); }).catch((e) => setError(errText(e)));
  }, []);
  useEffect(load, [load]);

  async function refresh() {
    setBusy(true);
    try {
      await post("/api/departments/refresh");
      load();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  const total = data?.reduce((n, d) => n + d.systems.length, 0) ?? 0;

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <button className={btnPrimary} onClick={() => setImporting((v) => !v)}>
          <span className="inline-flex items-center gap-1.5"><Upload size={14} /> List import karo</span>
        </button>
        <button className={btnGhost} onClick={refresh} disabled={busy}>
          <span className="inline-flex items-center gap-1.5"><RefreshCw size={14} className={busy ? "animate-spin" : ""} /> Abhi update karo</span>
        </button>
        {data && <span className="text-[13px] text-ink-3">{data.length} department · {total} system</span>}
      </div>
      {importing && <ImportBox onDone={() => { load(); }} onClose={() => setImporting(false)} />}
      {error && <ErrorNote text={error} />}
      {data && data.length === 0 && (
        <p className="text-[14px] text-ink-2">Abhi koi system nahi hai. &quot;List import karo&quot; se department-wise list daalo.</p>
      )}
      <div className="space-y-6">
        {data?.map((d) => (
          <section key={d.id}>
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
              <h2 className="text-[16px] font-semibold">{d.name} <span className="font-normal text-ink-3">({d.systems.length})</span></h2>
              <p className="text-[12.5px] text-ink-2">
                {(Object.keys(STATE_TEXT) as State[]).filter((k) => d.counts[k]).map((k) => `${d.counts[k]} ${STATE_TEXT[k].toLowerCase()}`).join(" · ")}
                {(d.match > 0 || d.mismatch > 0) && (
                  <span> · <span className="text-ok">✓ {d.match} match</span>{d.mismatch > 0 && <span className="text-bad"> · ✗ {d.mismatch} farak</span>}</span>
                )}
              </p>
            </div>
            <ul>
              {d.systems.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line py-2 text-[14px] last:border-0">
                  <button className="min-w-0 flex-1 text-left font-medium hover:underline" onClick={() => setOpen({ dept: d, system: s })}>
                    {s.name}
                    {s.format && <span className="ml-2 text-[12px] font-normal text-ink-3">{s.format}</span>}
                  </button>
                  <span className={`rounded-full px-2 py-0.5 text-[12px] font-medium ${STATE_CLS[s.state]}`}>{STATE_TEXT[s.state]}</span>
                  {s.check && (
                    <span className={`text-[12.5px] ${s.check.match ? "text-ok" : "text-bad"}`}>
                      {s.check.match ? "✓ match" : "✗ farak"} {timeAgo(s.check.checked_at)}
                    </span>
                  )}
                  {s.link && (
                    <a href={s.link} target="_blank" rel="noreferrer" aria-label={`${s.name} kholo`} className="text-ink-3 hover:text-ink">
                      <ExternalLink size={14} />
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {open && <SystemDrawer dept={open.dept} system={open.system} onClose={() => setOpen(null)} onChanged={load} />}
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
  const [setting, setSetting] = useState(system.state === "setup_baaki" || system.state === "layout_badla");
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
              {dept.name}{system.format && ` · ${system.format}`} · {system.status}
              {system.last_read_at && ` · padha ${timeAgo(system.last_read_at)}`}
            </p>
          </div>
          <button aria-label="Band karo" onClick={onClose} className="text-ink-3 hover:text-ink"><X size={18} /></button>
        </div>
        {system.last_error && <div className="mt-3"><ErrorNote text={system.last_error} /></div>}

        <Section title="Setup" note={sheetBased ? "Kaunsa tab, kaunse stages, kaun doer. Ye pakka hote hi score aur skill bante hain." : "Ye system Google Sheet nahi hai, isliye sirf link rahega."}>
          {sheetBased && !setting && (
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
