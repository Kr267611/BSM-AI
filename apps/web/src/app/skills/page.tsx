"use client";

import { useCallback, useEffect, useState } from "react";
import { api, del, post, put, timeAgo } from "@/lib/api";
import { useBots } from "@/lib/useBots";
import { Markdown } from "@/components/Markdown";
import { btnGhost, btnPrimary, ErrorNote, inputCls, Page } from "@/components/Page";

type Skill = {
  id: string;
  name: string;
  description: string;
  content: string;
  bots: string[] | null; // null = every bot
  builtin: boolean;
  edited: boolean;
  updated_at: number;
};
type Draft = Pick<Skill, "name" | "description" | "content" | "bots"> & { id?: string };

const EMPTY: Draft = { name: "", description: "", content: "", bots: null };
const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function SkillsPage() {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [editing, setEditing] = useState<Draft | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Skill[]>("/api/skills").then(setSkills).catch((e) => setError(msg(e)));
  }, []);
  useEffect(load, [load]);

  async function run(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      setEditing(null);
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  function save(d: Draft) {
    const body = { name: d.name, description: d.description, content: d.content, bots: d.bots };
    return run(() => (d.id ? put(`/api/skills/${d.id}`, body) : post("/api/skills", body)));
  }

  return (
    <Page
      title="Skills"
      intro="Skill matlab kisi kaam ka likha hua tareeka, jaise naye staff ko diya SOP. Agent ko har skill ka naam aur ek line dikhti hai; sawaal us kaam ka ho to wo poora tareeka padh ke usi hisaab se chalta hai. Claude, Grok ya Gemini, koi bhi model ho, sab ko ye milta hai."
      actions={
        !editing && (
          <button className={btnPrimary} onClick={() => setEditing({ ...EMPTY })}>
            Nayi skill
          </button>
        )
      }
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}
      {editing && !editing.id && <SkillForm draft={editing} onSave={save} onCancel={() => setEditing(null)} />}

      <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
        {skills.map((s) =>
          editing?.id === s.id ? (
            <li key={s.id} className="p-5">
              <SkillForm draft={editing} onSave={save} onCancel={() => setEditing(null)} />
            </li>
          ) : (
            <li key={s.id} className="px-5 py-4">
              <div className="flex flex-wrap items-start gap-4">
                <div className="min-w-[240px] flex-1">
                  <h2 className="text-[15px] font-semibold">
                    {s.name} <code className="ml-1 text-[12.5px] font-normal text-ink-3">{s.id}</code>
                  </h2>
                  <p className="mt-0.5 max-w-[70ch] text-[14px] text-ink-2">{s.description}</p>
                  <p className="mt-2 text-[12.5px] text-ink-3">
                    {s.bots === null ? "Sab bots" : `Bots: ${s.bots.join(", ")}`}. {s.builtin ? (s.edited ? "Built-in, app mein badli hui" : "Built-in") : "App mein bani"}
                    , {timeAgo(s.updated_at)} update.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <button className={btnGhost} onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}>
                    {open === s.id ? "Band karo" : "Padho"}
                  </button>
                  <button className={btnGhost} onClick={() => setEditing({ id: s.id, name: s.name, description: s.description, content: s.content, bots: s.bots })}>
                    Badlo
                  </button>
                  {s.builtin && s.edited && (
                    <button
                      className={btnGhost}
                      onClick={() => confirm("App mein kiye badlav hata ke original skill wapas laayein?") && run(() => post(`/api/skills/${s.id}/reset`))}
                    >
                      Original wapas
                    </button>
                  )}
                  {!s.builtin && (
                    <button className={btnGhost} onClick={() => confirm(`'${s.name}' skill hata dein?`) && run(() => del(`/api/skills/${s.id}`))}>
                      Hatao
                    </button>
                  )}
                </div>
              </div>
              {open === s.id && (
                <div className="mt-4 max-h-[60vh] overflow-y-auto rounded-lg border border-line bg-paper px-5 py-4 scroll-thin">
                  <Markdown text={s.content} />
                </div>
              )}
            </li>
          ),
        )}
        {skills.length === 0 && <li className="px-5 py-4 text-[14px] text-ink-3">Abhi koi skill nahi.</li>}
      </ul>
    </Page>
  );
}

function SkillForm({ draft, onSave, onCancel }: { draft: Draft; onSave: (d: Draft) => void; onCancel: () => void }) {
  const bots = useBots();
  const [d, setD] = useState<Draft>(draft);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const all = d.bots === null;

  function toggleBot(id: string, on: boolean) {
    const cur = d.bots ?? [];
    set("bots", on ? [...new Set([...cur, id])] : cur.filter((b) => b !== id));
  }

  return (
    <form
      className="mb-6 grid gap-4 rounded-xl border border-line bg-surface p-5"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(d);
      }}
    >
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Naam
        <input className={inputCls} value={d.name} onChange={(e) => set("name", e.target.value)} required maxLength={60} placeholder="jaise PO route check" />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Kab use karni hai (ek line, agent isi se tay karta hai)
        <input
          className={inputCls}
          value={d.description}
          onChange={(e) => set("description", e.target.value)}
          required
          maxLength={300}
          placeholder="jaise PO, quotation ya rate-list ka koi sawaal ho to pehle ye padho"
        />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Tareeka (steps, niyam, examples; Markdown chalega)
        <textarea className={`${inputCls} min-h-[320px] font-normal`} value={d.content} onChange={(e) => set("content", e.target.value)} required />
      </label>
      <fieldset className="text-[13px] font-medium text-ink-2">
        <legend className="mb-2">Kaunse bots use karein</legend>
        <label className="mb-2 flex items-center gap-2 font-normal text-ink">
          <input type="checkbox" checked={all} onChange={(e) => set("bots", e.target.checked ? null : [])} />
          Sab bots
        </label>
        {!all && (
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {bots.map((b) => (
              <label key={b.id} className="flex items-center gap-2 font-normal text-ink">
                <input type="checkbox" checked={d.bots?.includes(b.id) ?? false} onChange={(e) => toggleBot(b.id, e.target.checked)} />
                {b.name}
              </label>
            ))}
          </div>
        )}
      </fieldset>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className={btnPrimary}>
          Save karo
        </button>
        <button type="button" className={btnGhost} onClick={onCancel}>
          Rehne do
        </button>
      </div>
    </form>
  );
}
