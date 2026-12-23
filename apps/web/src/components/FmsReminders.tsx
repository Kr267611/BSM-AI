"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, MessageCircle } from "lucide-react";
import { ErrorNote, Section, btnGhost, btnPrimary, inputCls } from "@/components/Page";
import { errText } from "@/components/DepartmentScore";
import { seesAllDepartments, useMe } from "@/lib/access";
import { api, post, put, timeAgo } from "@/lib/api";
import { phoneLabel, waLink } from "@/lib/followUp";

type Message = {
  kind: "doer" | "head"; name: string; phone: string; jobs: number; oldest_days: number; text: string;
  opened: { by: string; at: number } | null;
};
type Dept = { id: string; name: string; messages: Message[]; no_doer: number; unread: string[] };
type Data = { today: string; head_days: number; texts: { doer: string; head: string }; departments: Dept[] };

/** The Reminders tab: today's ready messages for doers with late jobs and for each HOD. A person sends each one. */
export default function FmsReminders({ onDoers }: { onDoers: () => void }) {
  const companyWide = seesAllDepartments(useMe());
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [dept, setDept] = useState("");

  const load = useCallback(() => {
    api<Data>("/api/fms/reminders").then((d) => { setData(d); setError(""); }).catch((e) => setError(errText(e)));
  }, []);
  useEffect(load, [load]);

  function open(d: Dept, m: Message) {
    window.open(waLink(m.phone, m.text), "_blank", "noopener");
    post("/api/fms/reminders/opened", { department_id: d.id, kind: m.kind, name: m.name }).then(load).catch((e) => setError(errText(e)));
  }

  const shown = data?.departments.filter((d) => (!dept || d.id === dept) && (d.messages.length > 0 || d.no_doer > 0)) ?? [];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-[14px] text-ink-2">
          Today&apos;s messages for doers with late jobs, and for the HOD when a job is {data?.head_days ?? 3} days late or more.
          &ldquo;Open in WhatsApp&rdquo; types the message for you; you press Send there. Nothing is sent by itself.
        </p>
        {data && data.departments.length > 1 && (
          <select aria-label="Department" className={`${inputCls} w-auto!`} value={dept} onChange={(e) => setDept(e.target.value)}>
            <option value="">All departments</option>
            {data.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        )}
      </div>
      {error && <ErrorNote text={error} />}
      {data && shown.length === 0 && <p className="text-[14px] text-ink-2">No jobs are late. There is nobody to remind today.</p>}
      {shown.map((d) => (
        <Section key={d.id} title={d.name}
          note={d.no_doer ? `${d.no_doer} late ${d.no_doer === 1 ? "job has" : "jobs have"} no doer name in the sheet, so nobody gets a reminder for ${d.no_doer === 1 ? "it" : "them"} except the HOD.` : undefined}>
          {d.unread.length > 0 && (
            <p className="mb-3 text-[13.5px] text-attn">
              Could not read {d.unread.join(", ")} the last time. Jobs from there may be done already: check the sheet before you send.
            </p>
          )}
          <ul className="space-y-2">
            {d.messages.map((m) => <MessageCard key={`${m.kind}|${m.name}`} m={m} onOpen={() => open(d, m)} onDoers={onDoers} />)}
          </ul>
        </Section>
      ))}
      {data && companyWide && <Wording texts={data.texts} onSaved={load} />}
    </div>
  );
}

function MessageCard({ m, onOpen, onDoers }: { m: Message; onOpen: () => void; onDoers: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <li className="rounded-xl border border-line bg-surface p-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium">
            {m.name || "HOD"}{m.kind === "head" && m.name && <span className="font-normal text-ink-3"> (HOD)</span>}
          </p>
          <p className="mt-0.5 text-[13px] text-ink-2">
            <span className="font-semibold text-bad">{m.jobs} late {m.jobs === 1 ? "job" : "jobs"}</span>, oldest {m.oldest_days} {m.oldest_days === 1 ? "day" : "days"}
            <span className="text-ink-3"> · {m.phone ? phoneLabel(m.phone) : "no WhatsApp number"}</span>
          </p>
          {m.opened && <p className="mt-0.5 text-[12.5px] text-ok">Opened in WhatsApp today by {m.opened.by || "admin"}, {timeAgo(m.opened.at)}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          <button className={`${btnGhost} inline-flex items-center gap-1.5`}
            onClick={() => navigator.clipboard.writeText(m.text).then(() => setCopied(true))}>
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}
          </button>
          {m.phone ? (
            <button className={`${m.opened ? btnGhost : btnPrimary} inline-flex items-center gap-1.5`} onClick={onOpen}>
              <MessageCircle size={15} /> {m.opened ? "Open again" : "Open in WhatsApp"}
            </button>
          ) : (
            <button className={btnGhost} onClick={onDoers}>Add number</button>
          )}
        </div>
      </div>
      <details className="mt-2">
        <summary className="cursor-pointer text-[13px] text-ink-3 hover:text-ink">Show message</summary>
        <p className="mt-2 rounded-lg bg-paper px-3 py-2 text-[13.5px] break-words whitespace-pre-wrap">{m.text}</p>
      </details>
    </li>
  );
}

function Wording({ texts, onSaved }: { texts: { doer: string; head: string }; onSaved: () => void }) {
  const [doer, setDoer] = useState(texts.doer);
  const [head, setHead] = useState(texts.head);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  async function save() {
    setNote("");
    try {
      const saved = await put<{ doer: string; head: string }>("/api/fms/reminders/text", { doer, head });
      setDoer(saved.doer);
      setHead(saved.head);
      setError("");
      setNote("Saved");
      onSaved();
    } catch (e) {
      setError(errText(e));
    }
  }

  return (
    <details className="mt-10 rounded-xl border border-line bg-surface p-4">
      <summary className="cursor-pointer text-[15px] font-semibold">Message wording</summary>
      <p className="mt-2 max-w-[70ch] text-[13.5px] text-ink-3">
        Write it in any language. {"{name}"}, {"{count}"}, {"{department}"} and {"{jobs}"} are filled in; {"{jobs}"} is needed. Leave a box
        empty to get the built-in wording back.
      </p>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <label className="text-[13px] text-ink-2">To a doer
          <textarea rows={6} className={`${inputCls} mt-1`} value={doer} onChange={(e) => setDoer(e.target.value)} />
        </label>
        <label className="text-[13px] text-ink-2">To the HOD
          <textarea rows={6} className={`${inputCls} mt-1`} value={head} onChange={(e) => setHead(e.target.value)} />
        </label>
      </div>
      {error && <div className="mt-3"><ErrorNote text={error} /></div>}
      <div className="mt-3 flex items-center gap-3">
        <button className={btnPrimary} onClick={save}>Save wording</button>
        {note && <span role="status" className="text-[13px] text-ok">{note}</span>}
      </div>
    </details>
  );
}
