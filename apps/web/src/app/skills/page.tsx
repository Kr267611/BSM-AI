"use client";

import { useCallback, useEffect, useState } from "react";
import { can, useMe } from "@/lib/access";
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
  const me = useMe();
  // An FMS system's own skill ("sys-...") follows the FMS module, every other skill the Skills module.
  const mayEdit = (s: Skill) => can(me, s.id.startsWith("sys-") ? "fms" : "skills", "edit");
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
      intro="A skill is a written way of doing a job, like an SOP for new staff. The AI sees each skill's name and one line; when a question matches, it reads the full method and follows it. Every model gets the skills, whether Claude, Grok or Gemini."
      actions={
        !editing && can(me, "skills", "edit") && (
          <button className={btnPrimary} onClick={() => setEditing({ ...EMPTY })}>
            New skill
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
                    {s.bots === null ? "All bots" : `Bots: ${s.bots.join(", ")}`}. {s.builtin ? (s.edited ? "Built-in, edited in the app" : "Built-in") : "Made in the app"}
                    , {timeAgo(s.updated_at)} update.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <button className={btnGhost} onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}>
                    {open === s.id ? "Close" : "Read"}
                  </button>
                  {mayEdit(s) && <button className={btnGhost} onClick={() => setEditing({ id: s.id, name: s.name, description: s.description, content: s.content, bots: s.bots })}>
                    Edit
                  </button>}
                  {mayEdit(s) && s.builtin && s.edited && (
                    <button
                      className={btnGhost}
                      onClick={() => confirm("Discard the edits made in the app and restore the original skill?") && run(() => post(`/api/skills/${s.id}/reset`))}
                    >
                      Restore original
                    </button>
                  )}
                  {mayEdit(s) && !s.builtin && (
                    <button className={btnGhost} onClick={() => confirm(`Remove the '${s.name}' skill?`) && run(() => del(`/api/skills/${s.id}`))}>
                      Remove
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
        {skills.length === 0 && <li className="px-5 py-4 text-[14px] text-ink-3">No skills yet.</li>}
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
        Name
        <input className={inputCls} value={d.name} onChange={(e) => set("name", e.target.value)} required maxLength={60} placeholder="e.g. PO route check" />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        When to use it (one line; the AI decides from this)
        <input
          className={inputCls}
          value={d.description}
          onChange={(e) => set("description", e.target.value)}
          required
          maxLength={300}
          placeholder="e.g. read this first for any PO, quotation or rate-list question"
        />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Method (steps, rules, examples; Markdown works)
        <textarea className={`${inputCls} min-h-[320px] font-normal`} value={d.content} onChange={(e) => set("content", e.target.value)} required />
      </label>
      <fieldset className="text-[13px] font-medium text-ink-2">
        <legend className="mb-2">Which bots use it</legend>
        <label className="mb-2 flex items-center gap-2 font-normal text-ink">
          <input type="checkbox" checked={all} onChange={(e) => set("bots", e.target.checked ? null : [])} />
          All bots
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
          Save
        </button>
        <button type="button" className={btnGhost} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
