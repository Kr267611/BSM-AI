"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, Upload } from "lucide-react";
import { errText } from "@/components/DepartmentScore";
import { ErrorNote, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { api, post, postForm, timeAgo } from "@/lib/api";
import { employeeLabel, inTwo, listNote, places, why, type Employee, type Open, type People } from "@/lib/fmsPeople";

type Taken = { employees: number; problems: { line: number; name: string; reason: string }[] };
const FIRST = 8;

/** The company's employee list, and the doers of the sheets BSM AI can't tie to one employee by itself. `version` rises when the doers were changed elsewhere. */
export default function EmployeeList({ mayAdd, version, onChanged }: { mayAdd: boolean; version: number; onChanged: () => void }) {
  const [people, setPeople] = useState<People | null>(null);
  const [taken, setTaken] = useState<Taken | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [every, setEvery] = useState(false);
  const [shown, setShown] = useState(false);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api<People>("/api/fms/people").then(setPeople).catch((e) => setError(errText(e)));
  }, [version]);

  async function add(picked: File | undefined) {
    if (!picked) return;
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", picked, picked.name);
      setTaken(await postForm<Taken>("/api/fms/employees", form));
      onChanged();
    } catch (e) {
      setTaken(null);
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  if (!people) return error ? <div className="mb-6"><ErrorNote text={error} /></div> : null;
  const { ask, rest } = inTwo(people.open);
  const row = (o: Open) => <OpenName key={o.places.map((p) => `${p.department_id}|${p.doer}`).join("|")} open={o} onSaved={(p) => { setPeople(p); onChanged(); }} />;

  return (
    <div className="mb-8">
      <div className="rounded-xl border border-line bg-surface px-4 py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 text-[14px]">
            <h2 className="text-[15px] font-semibold">Employee list</h2>
            {people.list ? (
              <p className="mt-0.5 text-ink-2">
                {people.list.count.toLocaleString("en-IN")} employees, added {timeAgo(people.list.at)}. <b className="font-semibold">{listNote(people)}</b>
              </p>
            ) : (
              <p className="mt-0.5 max-w-[64ch] text-ink-2">
                Not added yet. With the company&apos;s employee list BSM AI knows which employee each doer is, so one person has one score, however the sheets write the name.
              </p>
            )}
          </div>
          {mayAdd && (
            <button className={people.list ? btnGhost : btnPrimary} disabled={busy} onClick={() => file.current?.click()}>
              <Upload size={14} className="mr-1.5 inline" aria-hidden />{busy ? "Reading the list..." : people.list ? "Add a newer list" : "Add the Excel file"}
            </button>
          )}
          <input ref={file} type="file" accept=".xlsx,.csv" className="hidden" aria-label="Employee list file"
            onChange={(e) => { add(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
        {!people.list && !mayAdd && <p className="mt-2 text-[13px] text-ink-3">Someone with FMS access to all departments can add it.</p>}
        {error && <div className="mt-3"><ErrorNote text={error} /></div>}
        {taken && (
          <div role="status" className="mt-3 text-[13.5px]">
            <p className="text-ok">{taken.employees.toLocaleString("en-IN")} employees taken from the file.</p>
            {taken.problems.length > 0 && (
              <ul className="mt-1 space-y-0.5 text-attn">
                {taken.problems.map((p) => <li key={p.line}>Line {p.line}{p.name && ` (${p.name})`}: {p.reason}</li>)}
              </ul>
            )}
          </div>
        )}
      </div>

      {people.list && ask.length > 0 && (
        <section className="mt-6">
          <h2 className="text-[17px] font-semibold">Who is this? ({ask.length})</h2>
          <p className="mt-1 max-w-[70ch] text-[13.5px] text-ink-3">
            BSM AI is not sure about these names and does not guess. Pick the employee once; it holds for every sheet. The names with the most work come first.
          </p>
          <ul className="mt-3 divide-y divide-line rounded-xl border border-line bg-surface">{(every ? ask : ask.slice(0, FIRST)).map(row)}</ul>
          {ask.length > FIRST && <button className={`${btnGhost} mt-3`} onClick={() => setEvery(!every)}>{every ? "Show fewer" : `Show all ${ask.length}`}</button>}
        </section>
      )}

      {people.list && rest.length > 0 && (
        <section className="mt-4">
          <button aria-expanded={shown} className="flex w-full items-center gap-2 py-2 text-left text-[14px] font-medium text-accent" onClick={() => setShown(!shown)}>
            <ChevronDown size={15} aria-hidden className={`flex-none transition-transform motion-reduce:transition-none ${shown ? "" : "-rotate-90"}`} />
            Not one person&apos;s name ({rest.length})
          </button>
          {shown && (
            <>
              <p className="mb-3 max-w-[70ch] text-[13px] text-ink-3">These have a score of their own, but nobody answers for it. Best write one person&apos;s name in the sheet. If it is always the same person, pick that person here.</p>
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface">{rest.map(row)}</ul>
            </>
          )}
        </section>
      )}
    </div>
  );
}

const NOBODY = "nobody", OTHER = "other";

function OpenName({ open, onSaved }: { open: Open; onSaved: (p: People) => void }) {
  const [other, setOther] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const name = open.names[0];

  async function save(code: string) {
    setBusy(true);
    setError("");
    try {
      onSaved(await post<People>("/api/fms/people", { doers: open.places.map((p) => ({ department_id: p.department_id, doer: p.doer })), code }));
    } catch (e) {
      setError(errText(e));
      setBusy(false);
    }
  }

  return (
    <li className="grid items-start gap-x-5 gap-y-2 px-4 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <div className="min-w-0">
        <p className="text-[14.5px] font-medium break-words">{name}{open.names.length > 1 && <span className="font-normal text-ink-3"> (also {open.names.slice(1).join(", ")})</span>}</p>
        <p className="text-[12.5px] text-ink-3">{places(open)}</p>
        {why(open) && <p className="text-[12.5px] text-attn">{why(open)}</p>}
      </div>
      <div className="min-w-0">
        <select aria-label={`Which employee is ${name}?`} className={inputCls} disabled={busy} value={other ? OTHER : ""}
          onChange={(e) => { const v = e.target.value; setOther(v === OTHER); if (v === NOBODY) save(""); else if (v && v !== OTHER) save(v); }}>
          <option value="">{busy ? "Saving and scoring again..." : "Pick the employee"}</option>
          {open.options.map((o) => <option key={o.code} value={o.code}>{employeeLabel(o)}</option>)}
          <option value={OTHER}>Someone else in the list</option>
          <option value={NOBODY}>Not in the list</option>
        </select>
        {other && <Search name={name} busy={busy} onPick={save} />}
        {error && <p className="mt-1 text-[12.5px] text-bad">{error}</p>}
      </div>
    </li>
  );
}

function Search({ name, busy, onPick }: { name: string; busy: boolean; onPick: (code: string) => void }) {
  const [text, setText] = useState("");
  const [got, setGot] = useState<{ q: string; employees: Employee[] } | null>(null);
  const [error, setError] = useState("");
  const q = text.trim();

  useEffect(() => {
    if (!q) return;
    let live = true;
    const t = setTimeout(() => {
      api<{ employees: Employee[] }>(`/api/fms/employees?q=${encodeURIComponent(q)}`)
        .then((r) => { if (live) { setGot({ q, employees: r.employees }); setError(""); } }).catch((e) => { if (live) setError(errText(e)); });
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [q]);

  return (
    <div className="mt-2">
      <input autoFocus aria-label={`Search the employee list for ${name}`} className={inputCls} value={text} placeholder="Name or employee code" onChange={(e) => setText(e.target.value)} />
      {error && <p className="mt-1 text-[12.5px] text-bad">{error}</p>}
      {q && got && (got.employees.length === 0 ? got.q === q && <p className="mt-1.5 text-[13px] text-ink-3">Nobody found.</p> : (
        <ul className="scroll-thin mt-1.5 max-h-56 overflow-y-auto rounded-lg border border-line">
          {got.employees.map((e) => (
            <li key={e.code}><button disabled={busy} className="w-full px-3 py-2 text-left text-[13.5px] hover:bg-paper disabled:opacity-50" onClick={() => onPick(e.code)}>{employeeLabel(e)}</button></li>
          ))}
        </ul>
      ))}
    </div>
  );
}
