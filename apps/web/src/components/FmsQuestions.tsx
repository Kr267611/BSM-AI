"use client";

import { useState } from "react";
import { Check, ChevronDown, Plus, X } from "lucide-react";
import { errText } from "@/components/DepartmentScore";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { Waiting } from "@/components/Waiting";
import { put } from "@/lib/api";
import { columnLabel, draftOf, halfFilled, openIn, parts, toSave, type Asked, type Column, type Draft, type Group, type Question, type Rule } from "@/lib/fmsQuestions";
import { useKept } from "@/lib/useKept";

type Saved = Asked & { refresh: { ok: boolean; error?: string } | null };
type Set = (change: Partial<Draft>) => void;

/** What BSM AI understood about one connected sheet, to correct, and the few things it has to ask: what the score needs and the sheet does not say. */
export default function FmsQuestions({ systemId, edit, onSaved, onNext }: { systemId: string; edit: boolean; onSaved: () => void; onNext?: () => void }) {
  const { data, error, load } = useKept<Asked>(`/api/fms/systems/${systemId}/questions`);
  const [saved, setSaved] = useState<Saved | null>(null);
  const asked = saved ?? data;
  const [shown, setShown] = useState(false);
  const { needed, known, more } = parts(asked ?? { questions: [] });
  const boxes = (list: Group[], start: boolean) => list.map((g) => (
    <GroupBox key={g.id} group={g} start={start} columns={asked!.columns} edit={edit} systemId={systemId} onSaved={(s) => { setSaved(s); onSaved(); }} />
  ));

  return (
    <Section title="What BSM AI understood"
      note="BSM AI works out by itself what each tab and stage is, and asks only what the score needs and the sheet does not say. The Google Sheet is not changed.">
      {!asked ? <Waiting what="questions" error={error} retry={load} /> : !asked.ready ? <p className="text-[14px] text-ink-2">{asked.note}</p> : (
        <>
          <p role="status" className="mb-3 flex flex-wrap items-center gap-3 text-[14px]">
            {asked.open ? <span><b>{asked.open}</b> {asked.open === 1 ? "question needs" : "questions need"} your answer</span>
              : <span className="inline-flex items-center gap-1.5 text-ok"><Check size={15} aria-hidden /> Nothing to answer</span>}
            {onNext && <button className={btnGhost} onClick={onNext}>Next system</button>}
          </p>
          {saved?.refresh && !saved.refresh.ok && <div className="mb-3"><ErrorNote text={`Your answers are saved, but the sheet could not be counted again: ${saved.refresh.error ?? ""}`} /></div>}
          <div className="space-y-3">
            {boxes(needed, true)}
            {known.length > 0 && (
              <div>
                <button aria-expanded={shown} className="flex w-full items-center gap-2 py-2 text-left text-[14px] font-medium text-accent" onClick={() => setShown(!shown)}>
                  <ChevronDown size={15} aria-hidden className={`flex-none transition-transform motion-reduce:transition-none ${shown ? "" : "-rotate-90"}`} />
                  What BSM AI goes by ({[asked.sure && `${asked.sure} understood by itself`, asked.answered && `${asked.answered} answered`].filter(Boolean).join(", ")})
                </button>
                {shown && <p className="mb-3 text-[13px] text-ink-3">Nothing to do here. Is something wrong? Open the stage, correct it and save. The score, the doers and the skill follow it.</p>}
                {shown && <div className="space-y-3">{boxes(known, false)}</div>}
              </div>
            )}
            {boxes(more, false)}
          </div>
        </>
      )}
    </Section>
  );
}

function GroupBox({ group, start, columns, edit, systemId, onSaved }: {
  group: Group; start: boolean; columns: Record<string, Column[]>; edit: boolean; systemId: string; onSaved: (s: Saved) => void;
}) {
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { questions } = group;
  const open = openIn(questions);
  const [shown, setShown] = useState(start);
  const send = toSave(questions, drafts);
  const half = halfFilled(questions, drafts);

  async function save() {
    setBusy(true);
    setError("");
    try {
      const s = await put<Saved>(`/api/fms/systems/${systemId}/answers`, { answers: send });
      setDrafts({});
      setShown(start);
      onSaved(s);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-line bg-surface">
      <button aria-expanded={shown} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left" onClick={() => setShown(!shown)}>
        <span className="min-w-0 text-[14.5px] font-semibold break-words">{group.title}{group.tab && <span className="font-normal text-ink-3"> · {group.tab}</span>}</span>
        <span className={`flex-none text-[12.5px] ${open ? "text-attn" : "text-ink-3"}`}>
          {open ? `${open} open` : questions.every((q) => q.optional && !q.answer) ? "Optional" : questions.every((q) => q.answer) ? "Answered" : ""}
        </span>
      </button>
      {shown && (
        <form className="border-t border-line px-4 pt-3 pb-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <fieldset disabled={!edit || busy} className="space-y-4">
            {questions.map((q) => (
              <Ask key={q.key} q={q} columns={columns[q.tab] ?? []} draft={drafts[q.key] ?? draftOf(q)}
                set={(change) => setDrafts((all) => ({ ...all, [q.key]: { ...(all[q.key] ?? draftOf(q)), ...change } }))} />
            ))}
          </fieldset>
          {error && <div className="mt-3"><ErrorNote text={error} /></div>}
          {edit && (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button className={btnPrimary} disabled={busy || !send.length || !!half}>{busy ? "Saving and counting again..." : open ? "Confirm and save" : "Save changes"}</button>
              <span className="text-[12.5px] text-ink-3">{half || (open > 0 ? "What you leave empty stays open." : "")}</span>
            </div>
          )}
        </form>
      )}
    </div>
  );
}

function Ask({ q, columns, draft, set }: { q: Question; columns: Column[]; draft: Draft; set: Set }) {
  return (
    <div role="group" aria-label={q.ask}>
      <p className="text-[14px] font-medium break-words">{q.ask}</p>
      {q.why && !q.answer && <p className={`text-[13px] break-words ${q.open ? "text-attn" : "text-ink-3"}`}>{q.why}</p>}
      <div className="mt-1.5"><Field q={q} columns={columns} draft={draft} set={set} /></div>
      {q.answer && <p className="mt-1 text-[12.5px] text-ink-3">Answered{q.by && ` by ${q.by}`}</p>}
    </div>
  );
}

function ColumnPick({ columns, value, onChange, label }: { columns: Column[]; value: number | null; onChange: (c: number | null) => void; label: string }) {
  return (
    <select aria-label={label} className={inputCls} value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}>
      <option value="">Pick a column</option>
      {columns.map((c) => <option key={c.col} value={c.col}>{columnLabel(c)}</option>)}
    </select>
  );
}

function Field({ q, columns, draft, set }: { q: Question; columns: Column[]; draft: Draft; set: Set }) {
  if (q.kind === "column") return <ColumnPick label={q.ask} columns={columns} value={draft.col} onChange={(col) => set({ col })} />;
  if (q.kind === "choice") {
    return (
      <select aria-label={q.ask} className={inputCls} value={draft.choice} onChange={(e) => set({ choice: e.target.value })}>
        <option value="">Pick one</option>
        {q.choices?.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
      </select>
    );
  }
  if (q.kind === "person") {
    return (
      <div className="grid gap-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <input aria-label={`Name of ${q.word}`} className={inputCls} value={draft.name} placeholder="Person's name" onChange={(e) => set({ name: e.target.value })} />
        <input aria-label={`Employee ID of ${q.word}`} className={inputCls} value={draft.emp_id} placeholder="Employee ID, if you know it" onChange={(e) => set({ emp_id: e.target.value })} />
      </div>
    );
  }
  if (q.kind === "doer") {
    return (
      <div className="grid gap-2 sm:grid-cols-2">
        <select aria-label="How the doer is given" className={inputCls} value={draft.mode} onChange={(e) => set({ mode: e.target.value as Draft["mode"] })}>
          <option value="name">The same doer in every row</option>
          <option value="col">Each row names its doer in a column</option>
        </select>
        {draft.mode === "name"
          ? <input aria-label="Doer" className={inputCls} value={draft.name} placeholder="Doer's name" onChange={(e) => set({ name: e.target.value })} />
          : <ColumnPick label="Doer column" columns={columns} value={draft.col} onChange={(col) => set({ col })} />}
      </div>
    );
  }
  if (q.kind === "rule") return <Rules id={q.key} rules={draft.rules} columns={columns} set={(rules) => set({ rules })} />;
  return <input aria-label={q.ask} className={inputCls} value={draft.text} placeholder="Write it in your own words" onChange={(e) => set({ text: e.target.value })} />;
}

function Rules({ id, rules, columns, set }: { id: string; rules: Rule[]; columns: Column[]; set: (rules: Rule[]) => void }) {
  const change = (i: number, part: Partial<Rule>) => set(rules.map((r, k) => (k === i ? { ...r, ...part } : r)));
  return (
    <div className="space-y-2">
      {rules.length === 0 && <p className="text-[13.5px] text-ink-2">No, the doer above does it in every row.</p>}
      {rules.map((r, i) => {
        const known = columns.find((c) => c.col === r.col);
        return (
          <div key={i} className="grid items-center gap-2 sm:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)_auto]">
            <ColumnPick label="When this column" columns={columns} value={r.col} onChange={(col) => change(i, { col })} />
            <input aria-label="says" className={inputCls} value={r.is} placeholder="says, e.g. Export" list={`${id}-${i}`} onChange={(e) => change(i, { is: e.target.value })} />
            <datalist id={`${id}-${i}`}>{known?.few && known.values.map((v) => <option key={v} value={v} />)}</datalist>
            <input aria-label="the doer is" className={inputCls} value={r.doer} placeholder="then the doer is" onChange={(e) => change(i, { doer: e.target.value })} />
            <button type="button" aria-label="Remove this condition" className="justify-self-start p-2 text-ink-3 hover:text-ink" onClick={() => set(rules.filter((_, k) => k !== i))}><X size={15} /></button>
          </div>
        );
      })}
      <button type="button" className={btnGhost} onClick={() => set([...rules, { col: null, is: "", doer: "" }])}><Plus size={13} className="inline" /> Add a condition</button>
    </div>
  );
}
