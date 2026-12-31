"use client";

import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { ErrorNote, Section, btnGhost } from "@/components/Page";
import { day, errText, pct } from "@/components/DepartmentScore";
import { card } from "@/components/Num";
import { post, timeAgo } from "@/lib/api";
import { matchSum, matchText, type Go, type Match, type Matches, type Side } from "@/lib/fmsDashboard";

const CHIP = { ok: "bg-ok-soft text-ok", warn: "bg-attn-soft text-attn", muted: "bg-paper text-ink-2" };
const COLS: { key: keyof Side; name: string }[] = [{ key: "planned", name: "Planned" }, { key: "done", name: "Actual" }, { key: "on_time", name: "On time" }, { key: "score_pct", name: "Score" }];

function Chip({ match }: { match: Match | null }) {
  const { tone, text } = matchText(match);
  return <span className={`rounded-full px-2 py-0.5 text-[12px] font-medium ${CHIP[tone]}`}>{text}</span>;
}

/** The two counts of the same days under each other; what is not equal is marked. */
function Both({ match: m }: { match: Match }) {
  if (!m.ours) return null;
  const { sheet, ours } = m;
  const cell = "px-3 py-1.5 max-sm:px-1.5";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[14px] max-sm:text-[13px] sm:w-auto">
        <thead className="text-left text-[12.5px] text-ink-3">
          <tr><th className={`${cell} pl-0 font-medium`}>{m.start && m.end ? `${day(m.start)} – ${day(m.end)}` : ""}</th>{COLS.map((c) => <th key={c.key} className={`${cell} font-medium`}>{c.name}</th>)}</tr>
        </thead>
        <tbody>
          {([["Its own score", sheet], ["BSM AI", ours]] as const).map(([name, side]) => (
            <tr key={name} className="border-t border-line">
              <th scope="row" className={`${cell} pl-0 text-left font-medium whitespace-nowrap`}>{name}</th>
              {COLS.map((c) => (
                <td key={c.key} className={`${cell} ${sheet && sheet[c.key] !== ours[c.key] ? "font-semibold text-attn" : ""}`}>
                  {side ? (c.key === "score_pct" ? pct(side.score_pct) : side[c.key]) : "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Reasons({ match }: { match: Match }) {
  if (!match.reasons?.length) return null;
  return (
    <>
      <h3 className="mt-3 text-[13px] font-semibold">Why{match.tab && <span className="font-normal text-ink-3">, in the tab {match.tab}</span>}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-[13.5px] break-words text-ink-2">{match.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
    </>
  );
}

/** One system: does its sheet's own score tab count what BSM AI counts? People who may edit can have it compared now. */
export function SystemMatch({ match, system, edit, onChecked }: { match: Match | null; system: string; edit: boolean; onChecked: () => void }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const [now, setNow] = useState<Match | null>(null); // the answer just given, until the page has it too
  const m = now && now.at > (match?.at ?? 0) ? now : match;

  async function check() {
    setBusy(true);
    setFailed("");
    try {
      const got = await post<Match>(`/api/fms/systems/${encodeURIComponent(system)}/match`);
      setNow({ ...got, at: Date.now() / 1000 });
      onChecked();
    } catch (e) {
      setFailed(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Checked against its own score" note="The score tab in the sheet itself, and BSM AI's counts for the same days. Compared once a day; nothing is changed in the sheet.">
      <div className={`${card} p-4`}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="flex flex-wrap items-center gap-2 text-[13px] text-ink-3"><Chip match={m} />{m && `Compared ${timeAgo(m.at)}`}</span>
          {edit && (
            <button className={btnGhost} onClick={check} disabled={busy}>
              <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} className={busy ? "animate-spin motion-reduce:animate-none" : ""} /> {busy ? "Comparing…" : "Check now"}</span>
            </button>
          )}
        </div>
        {failed && <div className="mt-3"><ErrorNote text={failed} /></div>}
        {m?.ours && (
          <div className="mt-3">
            <Both match={m} />
            {m.until_end === false && <p className="mt-2 text-[13px] text-ink-3">This sheet also counts work done after the last of these days, and both numbers here do so. BSM AI’s own scores count it as pending, so they can be a little lower.</p>}
          </div>
        )}
        {m && <Reasons match={m} />}
        {!!m?.together && m.together > 1 && <p className="mt-3 text-[13px] text-ink-3">The {m.together} systems in this sheet are counted together here, as its score tab does.</p>}
      </div>
    </Section>
  );
}

const FEW = 5;

/** All systems of the page: how many sheets agree with BSM AI, and those that do not, with the reason. */
export function SheetsMatch({ match, go }: { match: Matches | null; go: Go }) {
  const [all, setAll] = useState(false);
  if (!match || !matchSum(match)) return null;
  const rows = match.differs;
  return (
    <Section title="Do the sheets' own scores say the same" note={matchSum(match)}>
      {rows.length > 0 && (
        <ul className={`${card} divide-y divide-line`}>
          {rows.slice(0, all ? rows.length : FEW).map((r) => (
            <li key={r.system_id} className="px-4 py-3">
              <p className="text-[14px]">
                <button className="text-left font-medium text-accent hover:underline" onClick={() => go({ dept: r.department_id, system: r.system_id })}>{r.system}</button> <span className="text-[12.5px] text-ink-3">{r.department}</span>
              </p>
              {r.sheet && r.ours && <p className="text-[13px] text-ink-2">Its own score {pct(r.sheet.score_pct)} ({r.sheet.planned} planned), BSM AI {pct(r.ours.score_pct)} ({r.ours.planned} planned)</p>}
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px] break-words text-ink-2">{r.reasons?.map((x) => <li key={x}>{x}</li>)}</ul>
            </li>
          ))}
        </ul>
      )}
      {rows.length > FEW && <button className={`${btnGhost} mt-3`} onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
    </Section>
  );
}
