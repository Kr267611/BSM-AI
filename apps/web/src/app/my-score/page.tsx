"use client";

import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { ErrorNote, Page, Section } from "@/components/Page";
import { GradeChip, day, errText, pct, type Grade, type Score } from "@/components/DepartmentScore";
import { api } from "@/lib/api";
import { closeNote } from "@/lib/followUp";

type Period = { start: string; end: string; score: Score; grade: Grade; locked?: Score | null };
type Job = {
  system: string; stage: string; row_key: string; row_no: number; plan: string; delay_days: number; link: string; tab: string;
};
type Mine = { linked: false } | {
  linked: true; names: { doer: string; department: string }[]; last_week: Period; four_weeks: Period;
  systems: (Score & { system: string; grade: Grade })[]; late: Job[];
};

/** A person's own FMS score and late jobs. The server finds them by the login email; nobody else's data is here. */
export default function MyScorePage() {
  const [data, setData] = useState<Mine | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Mine>("/api/my-score").then(setData).catch((e) => setError(errText(e)));
  }, []);

  return (
    <Page title="My score" intro="Your own FMS jobs and score. 0 means every job was on time; the more negative, the worse. Only you and the people who run FMS see this.">
      {error && <ErrorNote text={error} />}
      {data && !data.linked && (
        <p className="text-[14px] text-ink-2">Your login is not on the FMS doer list yet. Ask the person who runs FMS to add your email on the Doers tab.</p>
      )}
      {data?.linked && (
        <>
          <p className="mb-4 text-[14px] text-ink-2">{data.names.map((n) => `${n.doer} (${n.department})`).join(", ")}</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <Box title="Last week" p={data.last_week} />
            <Box title="Last 4 weeks" p={data.four_weeks} />
          </div>
          <Section title={data.late.length ? `Late now: ${data.late.length}` : "Late now"} note="Finish these first and fill in the Actual date in the sheet.">
            {data.late.length === 0 ? <p className="text-[14px] text-ok">Nothing is late.</p> : (
              <ul className="space-y-2">
                {data.late.map((j, i) => (
                  <li key={i} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface p-3 text-[14px]">
                    <div className="min-w-0">
                      <p className="font-medium">{j.system}, {j.stage}</p>
                      <p className="text-[13px] text-ink-3">{j.row_key.split("|").filter(Boolean).join(", ")}{j.row_key && ", "}row {j.row_no}, planned {day(j.plan)}</p>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-semibold text-bad tabular-nums">{j.delay_days} {j.delay_days === 1 ? "day" : "days"} late</span>
                      {j.link && <a href={j.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-ink">Open sheet <ExternalLink size={13} /></a>}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Section>
          {data.systems.length > 0 && (
            <Section title="By system" note="The last 4 weeks, lowest score first.">
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface text-[14px]">
                {data.systems.map((s) => (
                  <li key={s.system} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <span><span className="font-medium">{s.system}</span> <span className="text-[12.5px] text-ink-3">{s.planned} jobs, {s.late} late, {s.pending} pending</span></span>
                    <span className="flex items-center gap-2 font-semibold tabular-nums">{pct(s.score_pct)} <GradeChip grade={s.grade} /></span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </>
      )}
    </Page>
  );
}

function Box({ title, p }: { title: string; p: Period }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-[13px] text-ink-2">{title}, {day(p.start)} – {day(p.end)}</p>
      <p className="mt-1 flex items-center gap-2 text-[28px] font-semibold tabular-nums">{pct(p.score.score_pct)} <GradeChip grade={p.grade} /></p>
      <p className="mt-1 text-[13px] text-ink-3">{p.score.planned} planned, {p.score.done_on_time} on time, {p.score.late} late, {p.score.pending} pending</p>
      {p.locked && <p className="mt-1 text-[12.5px] text-ink-2">{closeNote(p.locked, p.score.score_pct)}</p>}
    </div>
  );
}
