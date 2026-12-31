"use client";

import { useCallback, useEffect, useState } from "react";
import EmployeeList from "@/components/EmployeeList";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { errText } from "@/components/DepartmentScore";
import { api, post, put } from "@/lib/api";
import type { Employee } from "@/lib/fmsPeople";
import { phoneLabel } from "@/lib/followUp";

/** also: other ways the sheets write this person; sure: BSM AI found the employee by itself. */
type Doer = { doer: string; phone: string; email: string; emp_id: string; employee: Employee | null; also: string[]; sure: boolean; late_now: number; in_sheet: boolean };
type Dept = { id: string; name: string; head: { name: string; phone: string }; doers: Doer[] };
type Pasted = { saved: number; problems: { line: number; doer: string; reason: string }[] };

/** The Doers tab: which employee each doer is, their WhatsApp number (for reminders) and login email (for their own score), and each HOD. */
export default function FmsDoers({ companyWide }: { companyWide: boolean }) {
  const [data, setData] = useState<Dept[] | null>(null);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0); // raised when a doer was changed here: the employee list counts again

  const load = useCallback(() => {
    api<{ departments: Dept[] }>("/api/fms/doers").then((d) => { setData(d.departments); setError(""); }).catch((e) => setError(errText(e)));
  }, []);
  const changed = () => { load(); setVersion((v) => v + 1); };
  useEffect(() => load(), [load]);

  const all = data?.flatMap((d) => d.doers.filter((x) => x.in_sheet)) ?? [];
  const withNumber = all.filter((x) => x.phone).length;

  return (
    <div>
      <p className="mb-4 max-w-2xl text-[14px] text-ink-2">
        The names come from the FMS sheets, and the employee list says who each one is. Add also the email they sign in with so they can see their own score (they also
        need a login on the Access page), and a WhatsApp number for reminders where the list has none.
        {data && all.length > 0 && <b className="font-semibold"> {withNumber} of {all.length} have a number.</b>}
      </p>
      {error && <ErrorNote text={error} />}
      {data && data.length > 0 && <EmployeeList mayAdd={companyWide} version={version} onChanged={changed} />}
      {data && data.length > 0 && <PasteBox onDone={changed} />}
      {data?.map((d) => (
        <Section key={d.id} title={d.name}>
          <HeadRow dept={d} onSaved={load} />
          {d.doers.length === 0 ? (
            <p className="mt-3 text-[14px] text-ink-3">No doers yet. They appear once a system of this department is connected.</p>
          ) : (
            <div className="mt-3 overflow-x-auto rounded-xl border border-line bg-surface">
              <table className="w-full min-w-[860px] text-[14px]">
                <thead className="border-b border-line text-left text-[12.5px] text-ink-3">
                  <tr><th className="px-3 py-2 font-medium">Doer</th><th className="px-3 py-2 font-medium">Late now</th>
                    <th className="px-3 py-2 font-medium">Employee ID</th><th className="px-3 py-2 font-medium">WhatsApp number</th><th className="px-3 py-2 font-medium">Login email</th><th className="px-3 py-2" /></tr>
                </thead>
                <tbody>{d.doers.map((x) => <DoerRow key={[x.doer, x.emp_id, x.phone, x.email].join("|")} dept={d.id} row={x} onSaved={changed} />)}</tbody>
              </table>
            </div>
          )}
        </Section>
      ))}
    </div>
  );
}

function HeadRow({ dept, onSaved }: { dept: Dept; onSaved: () => void }) {
  const [name, setName] = useState(dept.head.name);
  const [phone, setPhone] = useState(phoneLabel(dept.head.phone));
  const [error, setError] = useState("");
  const changed = name !== dept.head.name || phone !== phoneLabel(dept.head.phone);

  async function save() {
    try {
      const saved = await put<{ name: string; phone: string }>("/api/fms/heads", { department_id: dept.id, name, phone });
      setName(saved.name);
      setPhone(phoneLabel(saved.phone));
      setError("");
      onSaved();
    } catch (e) {
      setError(errText(e));
    }
  }

  return (
    <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <label className="text-[13px] text-ink-2">HOD name
        <input className={`${inputCls} mt-1`} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="text-[13px] text-ink-2">HOD WhatsApp number
        <input className={`${inputCls} mt-1`} inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98765 43210" />
      </label>
      {changed && <button className={btnPrimary}>Save HOD</button>}
      {error && <p className="w-full text-[13px] text-bad">{error}</p>}
    </form>
  );
}

function DoerRow({ dept, row, onSaved }: { dept: string; row: Doer; onSaved: () => void }) {
  const [phone, setPhone] = useState(phoneLabel(row.phone));
  const [email, setEmail] = useState(row.email);
  const [empId, setEmpId] = useState(row.emp_id);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const changed = phone !== phoneLabel(row.phone) || email !== row.email || empId !== row.emp_id;

  async function save() {
    setBusy(true);
    try {
      const saved = await put<{ phone: string; email: string; emp_id: string }>("/api/fms/doers", { department_id: dept, doer: row.doer, phone, email, emp_id: empId });
      setPhone(phoneLabel(saved.phone));
      setEmail(saved.email);
      setEmpId(saved.emp_id);
      setError("");
      onSaved();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }
  async function apart(name: string) {
    setBusy(true);
    try {
      await post("/api/fms/people", { doers: [{ department_id: dept, doer: name }], apart: true });
      onSaved();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }
  const key = (e: React.KeyboardEvent) => { if (e.key === "Enter" && changed) save(); };

  return (
    <tr className="border-b border-line last:border-0">
      <td className="max-w-[320px] px-3 py-2 font-medium">
        {row.doer}
        <div className="text-[12.5px] font-normal text-ink-3">
          {row.employee && <p className="text-ink-2">{[row.employee.name, row.employee.team, row.employee.designation].filter(Boolean).join(" · ")}</p>}
          {row.also.length > 0 && (
            <p>Also written {row.also.map((name, i) => (
              <span key={name}>{i > 0 && ", "}{name} <button disabled={busy} className="text-accent hover:underline" aria-label={`${name} is not ${row.doer}`} onClick={() => apart(name)}>not the same?</button></span>
            ))}</p>
          )}
          {!row.in_sheet && <p>not in any sheet now</p>}
        </div>
      </td>
      <td className={`px-3 py-2 tabular-nums ${row.late_now ? "font-semibold text-bad" : "text-ink-3"}`}>{row.late_now}</td>
      <td className="w-32 px-3 py-2">
        <input aria-label={`Employee ID of ${row.doer}`} className={inputCls} value={empId} onChange={(e) => setEmpId(e.target.value)} onKeyDown={key} />
      </td>
      <td className="px-3 py-2">
        <input aria-label={`WhatsApp number of ${row.doer}`} className={inputCls} inputMode="tel" value={phone} placeholder="98765 43210"
          onChange={(e) => setPhone(e.target.value)} onKeyDown={key} />
        {error && <p className="mt-1 text-[12.5px] text-bad">{error}</p>}
      </td>
      <td className="px-3 py-2">
        <input aria-label={`Login email of ${row.doer}`} className={inputCls} type="email" value={email} placeholder="name@company.in"
          onChange={(e) => setEmail(e.target.value)} onKeyDown={key} />
      </td>
      <td className="w-20 px-3 py-2">{changed && <button className={btnPrimary} disabled={busy} onClick={save}>Save</button>}</td>
    </tr>
  );
}

function PasteBox({ onDone }: { onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [out, setOut] = useState<Pasted | null>(null);
  const [error, setError] = useState("");

  async function save() {
    try {
      const r = await post<Pasted>("/api/fms/doers/import", { text });
      setOut(r);
      setError("");
      if (r.saved) onDone();
      if (!r.problems.length) setText("");
    } catch (e) {
      setError(errText(e));
    }
  }

  if (!open) return <button className={btnGhost} onClick={() => setOpen(true)}>Paste many at once</button>;
  return (
    <div className="rounded-xl border border-line-strong bg-surface p-4">
      <label className="text-[13px] text-ink-2">Copy these columns from a sheet and paste: Department, Doer, WhatsApp number, Email, Employee ID
        <textarea rows={6} className={`${inputCls} mt-1 font-mono`} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
      {out && (
        <div role="status" className="mt-3 text-[13.5px]">
          <p className="text-ok">{out.saved} saved.</p>
          {out.problems.length > 0 && (
            <ul className="mt-1 space-y-0.5 text-bad">
              {out.problems.map((p) => <li key={p.line}>Line {p.line}{p.doer && ` (${p.doer})`}: {p.reason}</li>)}
            </ul>
          )}
        </div>
      )}
      <div className="mt-3 flex gap-2">
        <button className={btnPrimary} disabled={!text.trim()} onClick={save}>Save list</button>
        <button className={btnGhost} onClick={() => { setOpen(false); setOut(null); }}>Close</button>
      </div>
    </div>
  );
}
