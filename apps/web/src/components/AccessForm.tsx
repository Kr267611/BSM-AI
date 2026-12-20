"use client";

import { useState } from "react";
import { btnGhost, btnPrimary, ErrorNote, inputCls } from "./Page";
import { Dialog } from "./Dialog";
import type { Level } from "@/lib/access";

export type Module = { key: string; label: string; levels: Level[] };
export type Department = { id: string; name: string };
export type Person = {
  email: string;
  name: string;
  admin: boolean;
  active: boolean;
  modules: Record<string, Level>;
  departments: string[];
  last_login: number | null;
  updated_by: string;
  updated_at: number | null;
};

/** One line on what a module gives, so the admin does not have to guess. */
const HELP: Record<string, string> = {
  chat: "Ask questions, use voice, keep own chats.",
  company_data: "Answers in chat from ERP tables, synced sheets, documents and the shared Drive folder.",
  fms: "Scores and systems of the departments you pick, on the page and in chat.",
  connectors: "Shared connectors, synced sheets and office PCs.",
  skills: "The written ways of working the AI follows.",
  bots: "Instructions and model of each bot.",
  drive_changes: "View: their own history. Edit: let the AI change their own Drive files, and Undo.",
  saved_reports: "Reports saved from chat, when they may see the data in them.",
  reports: "Scheduled questions and number alerts.",
  memory: "Notes and verified queries used in every chat.",
  models: "Which AI model answers what.",
  usage: "What the AI costs.",
  logs: "Everyone's questions and answers. Give this to very few people.",
  chrome: "The AI works in their own Chrome, after they approve.",
  computer: "The AI works on their own PC, after they approve. Needed for the desktop app.",
  phone: "The AI opens apps, chats and the call screen on their own Android phone. Needed for the Android app.",
  auto_mode:
    "May switch chat to Auto: sheet edits, Drive changes, tasks on their own PC and WhatsApp messages from their own phone run without a card. Other messages, new websites and Trash still ask.",
};

type Draft = { email: string; name: string; modules: Record<string, Level>; departments: string[] };

export function AccessForm({ person, modules, departments, onSave, onClose }: {
  person: Person | null; // null: a new person
  modules: Module[];
  departments: Department[];
  onSave: (d: Draft) => Promise<void>;
  onClose: () => void;
}) {
  const [d, setD] = useState<Draft>(
    person
      ? { email: person.email, name: person.name, modules: { ...person.modules }, departments: [...person.departments] }
      : { email: "", name: "", modules: { chat: "view" }, departments: [] },
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function setLevel(key: string, level: Level | null) {
    setD((x) => {
      const next = { ...x.modules };
      if (level) next[key] = level;
      else delete next[key];
      return { ...x, modules: next };
    });
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (d.modules.fms && !d.departments.length) {
      setError("Pick at least one department for FMS.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onSave(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Dialog title={person ? `Access for ${person.name || person.email}` : "Add person"} onClose={onClose} wide>
      <form onSubmit={submit}>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
            Name
            <input className={inputCls} value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} required maxLength={80} autoFocus={!person} />
          </label>
          <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
            Google account email
            <input className={`${inputCls} disabled:opacity-60`} type="email" value={d.email} onChange={(e) => setD({ ...d, email: e.target.value })}
              required disabled={!!person} placeholder="name@company.com" />
          </label>
        </div>
        {!person && <p className="mt-2 text-[13px] text-ink-3">They sign in with this Google account. No password to set or send.</p>}

        <ul className="mt-5 divide-y divide-line border-y border-line">
          {modules.map((m) => (
            <li key={m.key} className="py-3">
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <div className="min-w-[200px] flex-1">
                  <p className="text-[14.5px] font-medium">{m.label}</p>
                  <p className="text-[12.5px] leading-snug text-ink-3">{HELP[m.key]}</p>
                </div>
                <LevelPicker module={m} value={d.modules[m.key] ?? null} onChange={(v) => setLevel(m.key, v)} />
              </div>
              {m.key === "fms" && d.modules.fms && (
                <Departments all={departments} value={d.departments} onChange={(v) => setD((x) => ({ ...x, departments: v }))} />
              )}
            </li>
          ))}
        </ul>

        {error && <div className="mt-4"><ErrorNote text={error} /></div>}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className={btnGhost} onClick={onClose}>Cancel</button>
          <button type="submit" className={btnPrimary} disabled={busy}>{busy ? "Saving…" : person ? "Save" : "Add person"}</button>
        </div>
      </form>
    </Dialog>
  );
}

function LevelPicker({ module: m, value, onChange }: { module: Module; value: Level | null; onChange: (v: Level | null) => void }) {
  const onOff = m.levels.length === 1 && m.key !== "usage";
  const options: { v: Level | null; label: string }[] = [
    { v: null, label: onOff ? "Off" : "No access" },
    ...m.levels.map((l) => ({ v: l, label: onOff ? "On" : l === "edit" ? "Edit" : "View" })),
  ];
  return (
    <fieldset className="flex flex-none rounded-lg border border-line bg-paper p-0.5">
      <legend className="sr-only">{m.label}</legend>
      {options.map((o) => (
        <label key={o.label}
          className={`cursor-pointer rounded-md px-3 py-1 text-[13px] has-focus-visible:outline-2 has-focus-visible:outline-accent ${
            value !== o.v ? "text-ink-2 hover:text-ink" : o.v ? "bg-accent font-semibold text-white" : "bg-line font-medium text-ink"}`}>
          <input type="radio" name={`level-${m.key}`} className="sr-only" checked={value === o.v} onChange={() => onChange(o.v)} />
          {o.label}
        </label>
      ))}
    </fieldset>
  );
}

function Departments({ all, value, onChange }: { all: Department[]; value: string[]; onChange: (v: string[]) => void }) {
  const every = value.includes("*");
  return (
    <fieldset className="mt-3 rounded-lg border border-line bg-paper px-3.5 py-3">
      <legend className="sr-only">Departments they see in FMS</legend>
      <label className="flex items-center gap-2 text-[14px] font-medium">
        <input type="checkbox" checked={every} onChange={(e) => onChange(e.target.checked ? ["*"] : [])} />
        All departments, also ones added later
      </label>
      {!every && (
        <div className="mt-2.5 grid gap-x-5 gap-y-2 sm:grid-cols-2">
          {all.map((x) => (
            <label key={x.id} className="flex items-center gap-2 text-[14px]">
              <input type="checkbox" checked={value.includes(x.id)}
                onChange={(e) => onChange(e.target.checked ? [...value, x.id] : value.filter((v) => v !== x.id))} />
              {x.name}
            </label>
          ))}
          {!all.length && <p className="text-[13px] text-ink-3">No departments yet. Add them on the FMS page first.</p>}
        </div>
      )}
    </fieldset>
  );
}
