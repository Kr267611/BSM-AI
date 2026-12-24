"use client";

import { useState, type ReactNode } from "react";
import { ArrowRight, Check, Minus, X } from "lucide-react";
import { Num, card } from "@/components/Num";
import { Section, btnGhost } from "@/components/Page";
import { days } from "@/lib/bySystem";
import { doersOf, fillText, leads, listed, planText, plural, type Go, type How, type OnCount, type Part, type Place, type Stage, type Word } from "@/lib/fmsDashboard";

const FEW_TASKS = 10;
const link = "text-left text-accent hover:underline";

type Props = { how: How; here: Place; count: OnCount; go: Go };

/** One system in the words of its own sheet: what it is for, who does which stage and how, what waits there now, where each
 *  status leads, and what the sheet lacks against the FMS playbook. */
export default function HowItWorks({ how, here, count, go }: Props) {
  const several = how.parts.length > 1;
  return (
    <Section title="How this system works" note="From the sheet's own What, Who, How and When rows.">
      <div className="space-y-3">
        <About how={how} />
        {!how.looked && <p className="text-[14px] text-ink-2">Its stages show here once the sheet is connected and was read. Sheets are read every 15 minutes.</p>}
        {how.parts.map((p) => (
          <div key={p.tab} className={several ? "pt-3" : ""}>
            {several && <h3 className="mb-2 text-[15px] font-semibold">{p.tab}</h3>}
            {several && <PartLines part={p} />}
            {p.tasks ? <Tasks tasks={p.tasks} go={(doer) => go({ dept: here.dept, doer })} /> : <Stages part={p} here={here} count={count} go={go} tab={several ? p.tab : ""} />}
            <Items part={p} />
          </div>
        ))}
        {how.checks.length > 0 && <Checks checks={how.checks} />}
        {how.notes.map((n) => (
          <details key={n.tab} className={`${card} px-4 py-2.5 text-[13.5px]`}>
            <summary className="cursor-pointer py-1 font-medium">What its tab &quot;{n.tab.trim()}&quot; says</summary>
            <ul className="mt-1 max-w-[90ch] space-y-1 pb-2 text-ink-2">{n.lines.map((l, i) => <li key={i} className="break-words">{l}</li>)}</ul>
          </details>
        ))}
      </div>
    </Section>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12.5px] text-ink-3">{name}</dt>
      <dd className="text-[14.5px] break-words">{children || <span className="text-ink-3">Not filled in</span>}</dd>
    </div>
  );
}

const LINES = [["What", "what"], ["Who", "who"], ["How", "how"], ["When", "when"]] as const;

function About({ how }: { how: How }) {
  const one = how.parts.length === 1 ? how.parts[0] : null;
  const { pc, hod, owner } = how.people;
  return (
    <div className={`${card} p-4`}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 md:grid-cols-4">
        {one && LINES.filter(([, k]) => !one.tasks || one.lines[k]).map(([name, k]) => <Fact key={k} name={name}>{one.lines[k]}</Fact>)}
        <Fact name="PC">{pc}</Fact>
        <Fact name="HOD">{hod}</Fact>
        <Fact name="Owner">{owner}</Fact>
        {one && one.row.length > 0 && <Fact name="One row is one">{listed(one.row)}</Fact>}
      </dl>
    </div>
  );
}

/** What / Who / How / When of one tab, when a system has several. */
function PartLines({ part }: { part: Part }) {
  const said = LINES.filter(([, k]) => part.lines[k]);
  if (said.length + part.row.length === 0) return null;
  return (
    <p className="mb-2 flex flex-wrap gap-x-4 text-[13.5px] text-ink-2">
      {said.map(([name, k]) => <span key={k}><span className="text-ink-3">{name}:</span> {part.lines[k]}</span>)}
      {part.row.length > 0 && <span><span className="text-ink-3">One row is one:</span> {listed(part.row)}</span>}
    </p>
  );
}

// ---- the stages, in order ------------------------------------------------------------------------

const GRID = "md:grid-cols-[28px_minmax(0,1.35fr)_minmax(0,1fr)_minmax(0,1.25fr)_56px_92px]";

function Stages({ part, here, count, go, tab }: { part: Part; here: Place; count: OnCount; go: Go; tab: string }) {
  return (
    <div className={card}>
      <div aria-hidden className={`hidden gap-x-4 border-b border-line px-4 py-2 text-[12.5px] font-medium text-ink-3 md:grid ${GRID}`}>
        <span /><span>What and who</span><span>How and by when</span><span>Status, and where it leads</span><span>Waiting</span><span>Overdue</span>
      </div>
      <ol className="divide-y divide-line">
        {part.stages.map((s, i) => <StageLine key={i} stage={s} here={here} count={count} go={go} tab={tab} />)}
      </ol>
    </div>
  );
}

function StageLine({ stage: s, here, count, go, tab }: { stage: Stage; here: Place; count: OnCount; go: Go; tab: string }) {
  const jobs = { ...here, stage: s.name, tab: tab || undefined };
  return (
    <li className={`grid grid-cols-[28px_minmax(0,1fr)] gap-x-4 gap-y-2 px-4 py-3 text-[14px] ${GRID}`}>
      <span className="grid size-7 place-items-center rounded-full bg-accent-soft text-[13px] font-semibold text-accent"><span className="sr-only">Stage </span>{s.no}</span>
      <div className="min-w-0">
        <p className="font-medium break-words">{s.what}</p>
        <Doers stage={s} go={(doer) => go({ dept: here.dept, doer })} />
      </div>
      <div className="min-w-0 max-md:col-start-2">
        <p className="break-words"><span className="text-ink-3 md:hidden">How: </span>{s.how || <span className="text-ink-3">How is not filled in</span>}</p>
        <p className="text-[13px] text-ink-2"><span className="text-ink-3 md:hidden">Time: </span>{s.when || <span className="text-ink-3">No time given</span>}</p>
      </div>
      <Statuses stage={s} />
      {([["Waiting", "open", s.open, ""], ["Overdue", "late", s.late, "font-semibold text-bad"]] as const).map(([name, what, n, cls]) => (
        <div key={what} className={`md:-mt-[3px] max-md:col-start-2 max-md:flex max-md:items-center max-md:gap-2 max-md:text-[13.5px] ${what === "late" ? "max-md:-mt-2" : ""}`}>
          <span aria-hidden className="text-ink-3 md:hidden">{name} now</span>
          <Num n={n} cls={cls} label={`${s.what}, ${name.toLowerCase()} now: ${n}`} onOpen={() => count(what, `${s.what}: ${name.toLowerCase()} now`, n, jobs)} />
          {what === "late" && n > 0 && <span className="block text-[12px] text-ink-3">up to {days(s.longest)}</span>}
        </div>
      ))}
      <p className="text-[12.5px] text-ink-3 max-md:col-start-2 md:col-[2/-1]">{fillText(s.fill)} {planText(s.plan)}</p>
    </li>
  );
}

function Doers({ stage, go }: { stage: Stage; go: (doer: string) => void }) {
  const { role, names, more } = doersOf(stage);
  if (!role && names.length === 0) return <p className="text-[13px] text-attn">No doer</p>;
  return (
    <p className="text-[13px] break-words text-ink-2">
      {role}{role && names.length > 0 && ": "}
      {names.map((n, i) => <span key={n}>{i > 0 && ", "}<button className={link} onClick={() => go(n)}>{n}</button></span>)}
      {more > 0 && ` and ${more} more`}
    </p>
  );
}

function Statuses({ stage: s }: { stage: Stage }) {
  const none = !s.fill.status ? "No Status column" : s.words.length === 0 ? (s.texts ? `${s.texts} different texts, no fixed words` : "Nothing picked yet") : "";
  return (
    <div className="min-w-0 max-md:col-start-2">
      {none ? <p className={s.fill.status && !s.texts ? "text-ink-3" : "text-attn"}>{none}</p> : (
        <ul className="space-y-0.5">{s.words.map((w) => <StatusWord key={w.text} word={w} />)}</ul>
      )}
    </div>
  );
}

function StatusWord({ word: w }: { word: Word }) {
  const to = leads(w);
  return (
    <li className="break-words">
      {w.text}{w.n > 0 && <span className="text-[12.5px] text-ink-3"> ({w.n})</span>}
      {to && <span className={`whitespace-nowrap ${to.missing ? "text-attn" : "text-ink-2"}`}> <ArrowRight size={12} aria-label="leads to" className="inline align-[-1px]" /> {to.text}</span>}
    </li>
  );
}

// ---- its items, its tasks --------------------------------------------------------------------------

function Items({ part: { items, final } }: { part: Part }) {
  if (!items) return null;
  return (
    <p className="mt-2 text-[13.5px] text-ink-2">
      {items.all === 0 ? "No row has a Plan date yet." : `${plural(items.all, "row")} with a Plan date, ${items.running ? `${items.running} of them with a stage still open` : "no stage still open"}.`}
      {final && final.words.length > 0 && <> {final.name} in the sheet: {final.words.map((w) => `${w.text} (${w.n})`).join(", ")}{final.texts > final.words.length && ` and ${final.texts - final.words.length} other texts`}.</>}
    </p>
  );
}

function Tasks({ tasks, go }: { tasks: NonNullable<Part["tasks"]>; go: (doer: string) => void }) {
  const [all, setAll] = useState(false);
  const rows = all ? tasks.rows : tasks.rows.slice(0, FEW_TASKS);
  return (
    <>
      <div className={`${card} overflow-x-auto`}>
        <table className="w-full text-[14px]">
          <caption className="border-b border-line px-4 py-2 text-left text-[13.5px] text-ink-2">A checklist with {plural(tasks.total, "task")}{tasks.total > tasks.rows.length && `, the first ${tasks.rows.length} of them here`}.</caption>
          <thead className="border-b border-line text-left text-[12.5px] text-ink-3"><tr>{["Task", "Who", "How often"].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {rows.map((t, i) => (
              <tr key={i} className="border-b border-line last:border-0">
                <td className="px-4 py-2 break-words">{t.task}</td><td className="px-4 py-2">{t.who ? <button className={link} onClick={() => go(t.who)}>{t.who}</button> : <span className="text-ink-3">No name</span>}</td>
                <td className="px-4 py-2">{t.often || <span className="text-ink-3">Not said</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {tasks.rows.length > FEW_TASKS && <button className={`${btnGhost} mt-3`} onClick={() => setAll(!all)}>{all ? `Show the first ${FEW_TASKS}` : `Show all ${tasks.rows.length}`}</button>}
    </>
  );
}

// ---- against the playbook ----------------------------------------------------------------------------

const MARK = { true: [Check, "text-ok", "Yes"], false: [X, "text-bad", "No"], null: [Minus, "text-ink-3", "Not known yet"] } as const;

function Checks({ checks }: { checks: How["checks"] }) {
  const good = checks.filter((c) => c.ok).length;
  return (
    <div className={`${card} p-4`}>
      <h3 className="text-[14px] font-semibold">Checked against the FMS playbook: {good} of {checks.length} points are right</h3>
      <ul className="mt-2 grid gap-x-8 gap-y-2 text-[13.5px] lg:grid-cols-2">
        {checks.map((c) => {
          const [Icon, cls, word] = MARK[`${c.ok}`];
          return (
            <li key={c.key} className="flex gap-2">
              <Icon size={16} aria-label={word} className={`mt-0.5 flex-none ${cls}`} />
              <span className="min-w-0 break-words">{c.text}{(c.why || c.ok === null) && <span className="block text-[13px] text-ink-2">{c.why || "Looked at with one of the next readings."}</span>}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
