"use client";

import { useEffect, useState } from "react";
import { Check, Copy, MessageCircle } from "lucide-react";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { GradeChip, errText, pct, weekLabel, type Grade, type Score } from "@/components/DepartmentScore";
import { api, timeAgo } from "@/lib/api";
import { waLink } from "@/lib/followUp";

type Row = { department_id: string; department: string; score: Score; grade: Grade };
type Report = {
  start: string; end: string; created_at: number;
  departments: (Row & { id: string; name: string; prev: Score | null; late_now: number; unread: number })[];
  systems: (Row & { system: string })[]; doers: (Row & { doer: string })[];
  late: { department_id: string; department: string; system: string; stage: string; row_key: string; doer: string; delay_days: number }[];
};
type Data = { weeks: string[]; report: Report | null; text: string };

const SHOWN = 10;
const th = "px-3 py-2 text-left font-medium";

/** The Weekly report tab: one summary per week, saved by itself when the week is locked. */
export default function FmsReport() {
  const [week, setWeek] = useState("");
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");

  useEffect(() => {
    api<Data>(`/api/fms/reports${week ? `?week=${week}` : ""}`).then((d) => { setData(d); setError(""); }).catch((e) => setError(errText(e)));
  }, [week]);

  const r = data?.report;
  return (
    <div>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-[14px] text-ink-2">
          Saved by itself every week, soon after 10:00 on the first day of the next week. These scores never change later, even when late
          jobs get done.
        </p>
        {data && data.weeks.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <select aria-label="Week" className={`${inputCls} w-auto!`} value={r?.start ?? ""} onChange={(e) => setWeek(e.target.value)}>
              {data.weeks.map((w) => <option key={w} value={w}>{weekLabel(w)}</option>)}
            </select>
            {data.text && (
              <>
                <button className={`${btnGhost} inline-flex items-center gap-1.5`}
                  onClick={() => navigator.clipboard.writeText(data.text).then(() => setCopied(r!.start))}>
                  {copied === r?.start ? <Check size={14} /> : <Copy size={14} />} {copied === r?.start ? "Copied" : "Copy"}
                </button>
                <button className={`${btnPrimary} inline-flex items-center gap-1.5`} onClick={() => window.open(waLink("", data.text), "_blank", "noopener")}>
                  <MessageCircle size={15} /> Share on WhatsApp
                </button>
              </>
            )}
          </div>
        )}
      </div>
      {error && <ErrorNote text={error} />}
      {data && !r && <p className="text-[14px] text-ink-2">No report yet. The first one is saved after the current week ends, once a system is connected.</p>}
      {r && r.departments.length === 0 && <p className="text-[14px] text-ink-2">Your departments had no FMS jobs planned in this week.</p>}
      {r && r.departments.length > 0 && (
        <>
          <Section title="Departments" note={`Saved ${timeAgo(r.created_at)}. "Late then" is how many jobs were late when the report was saved.`}>
            <div className="overflow-x-auto rounded-xl border border-line bg-surface">
              <table className="w-full min-w-[640px] text-[14px]">
                <thead className="border-b border-line text-[12.5px] text-ink-3">
                  <tr><th className={th}>Department</th><th className={th}>Score</th><th className={th}>Week before</th><th className={th}>Planned</th>
                    <th className={th}>Late</th><th className={th}>Pending</th><th className={th}>Late then</th></tr>
                </thead>
                <tbody>
                  {r.departments.map((d) => (
                    <tr key={d.id} className="border-b border-line tabular-nums last:border-0">
                      <td className="px-3 py-2 font-medium">{d.name}
                        {d.unread > 0 && <div className="text-[12.5px] font-normal text-attn">{d.unread} {d.unread === 1 ? "sheet" : "sheets"} could not be read</div>}</td>
                      <td className="px-3 py-2"><span className="mr-2 font-semibold">{pct(d.score.score_pct)}</span><GradeChip grade={d.grade} /></td>
                      <td className="px-3 py-2 text-ink-2">{pct(d.prev?.score_pct ?? null)}</td>
                      <td className="px-3 py-2">{d.score.planned}</td><td className="px-3 py-2">{d.score.late}</td>
                      <td className="px-3 py-2">{d.score.pending}</td><td className="px-3 py-2">{d.late_now}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
          <div className="mt-10 grid gap-8 md:grid-cols-2">
            <Weakest title="Weakest systems" rows={r.systems.map((s) => ({ ...s, name: s.system }))} />
            <Weakest title="Weakest doers" rows={r.doers.map((s) => ({ ...s, name: s.doer }))} empty="No doer had 5 or more jobs in this week." />
          </div>
          <Section title="Late longest">
            <ul className="space-y-1 text-[14px]">
              {r.late.length === 0 && <li className="text-ink-3">No jobs were late.</li>}
              {r.late.slice(0, SHOWN).map((j, i) => (
                <li key={i}><span className="font-semibold text-bad tabular-nums">{j.delay_days} {j.delay_days === 1 ? "day" : "days"}</span>
                  {" "}{j.system}, {j.stage}, {j.doer || "no doer"} <span className="text-ink-3">({j.department})</span></li>
              ))}
            </ul>
          </Section>
        </>
      )}
    </div>
  );
}

function Weakest({ title, rows, empty = "None" }: { title: string; rows: (Row & { name: string })[]; empty?: string }) {
  return (
    <section>
      <h2 className="text-[17px] font-semibold">{title}</h2>
      <ul className="mt-3 divide-y divide-line rounded-xl border border-line bg-surface text-[14px]">
        {rows.length === 0 && <li className="px-3 py-2 text-ink-3">{empty}</li>}
        {rows.slice(0, SHOWN).map((x) => (
          <li key={`${x.department_id}|${x.name}`} className="flex items-center justify-between gap-3 px-3 py-2">
            <span className="min-w-0"><span className="font-medium">{x.name}</span> <span className="text-[12.5px] text-ink-3">{x.department}, {x.score.planned} jobs</span></span>
            <span className="flex flex-none items-center gap-2 font-semibold tabular-nums">{pct(x.score.score_pct)} <GradeChip grade={x.grade} /></span>
          </li>
        ))}
      </ul>
    </section>
  );
}
