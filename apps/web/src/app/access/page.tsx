"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, UserPlus } from "lucide-react";
import { api, patch, post, timeAgo } from "@/lib/api";
import { AccessForm, type Department, type Module, type Person } from "@/components/AccessForm";
import { btnGhost, btnPrimary, ErrorNote, inputCls, Page } from "@/components/Page";

type Data = { modules: Module[]; departments: Department[]; people: Person[] };
const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function AccessPage() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Person | "new" | null>(null);
  const [added, setAdded] = useState<Person | null>(null);
  const [q, setQ] = useState("");

  const load = useCallback(() => {
    api<Data>("/api/access").then((d) => { setData(d); setError(""); }).catch((e) => setError(msg(e)));
  }, []);
  useEffect(load, [load]);

  async function setActive(p: Person, active: boolean) {
    if (!active && !confirm(`Disable ${p.name || p.email}? They are signed out at once and cannot sign in again until you enable them.`)) return;
    try {
      await patch(`/api/access/${encodeURIComponent(p.email)}`, { active });
      load();
    } catch (e) {
      setError(msg(e));
    }
  }

  const want = q.trim().toLowerCase();
  const people = (data?.people ?? []).filter((p) => !want || `${p.name} ${p.email}`.toLowerCase().includes(want));

  return (
    <Page
      title="Access"
      intro="Add the people who may use BSM AI and choose what each one can open. They sign in with their own Google account; only people in this list get in."
      actions={
        <button className={`${btnPrimary} inline-flex items-center gap-1.5`} onClick={() => setEditing("new")} disabled={!data}>
          <UserPlus size={16} /> Add person
        </button>
      }
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}
      {added && <Added person={added} onClose={() => setAdded(null)} />}

      {data && (
        <>
          {data.people.length > 6 && (
            <input className={`${inputCls} mb-4 max-w-[320px]`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or email" aria-label="Search people" />
          )}
          <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
            {people.map((p) => (
              <li key={p.email} className={`flex flex-wrap items-start justify-between gap-x-5 gap-y-3 px-4 py-4 md:px-5 ${p.active ? "" : "opacity-60"}`}>
                <div className="min-w-0 flex-1 basis-[280px]">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="text-[15px] font-semibold">{p.name || p.email}</span>
                    {p.admin && <span className="rounded-full bg-accent/20 px-2 py-0.5 text-[12px] font-medium text-accent">Admin</span>}
                    {!p.active && <span className="rounded-full bg-bad-soft px-2 py-0.5 text-[12px] font-medium text-bad">Disabled</span>}
                  </p>
                  <p className="truncate text-[13px] text-ink-3">
                    {p.name ? `${p.email}, ` : ""}{p.last_login ? `signed in ${timeAgo(p.last_login)}` : "not signed in yet"}
                  </p>
                  <p className="mt-2 text-[13.5px] leading-relaxed text-ink-2">
                    {p.admin ? "Everything. Admins are set on the server (ADMIN_EMAILS)." : describe(p, data)}
                  </p>
                </div>
                {!p.admin && (
                  <div className="flex gap-2">
                    <button className={btnGhost} onClick={() => setEditing(p)} aria-label={`Edit access for ${p.name || p.email}`}>Edit</button>
                    <button className={btnGhost} onClick={() => setActive(p, !p.active)} aria-label={`${p.active ? "Disable" : "Enable"} ${p.name || p.email}`}>
                      {p.active ? "Disable" : "Enable"}
                    </button>
                  </div>
                )}
              </li>
            ))}
            {!people.length && <li className="px-5 py-4 text-[14px] text-ink-3">{want ? "Nobody matches this search." : "Nobody added yet."}</li>}
          </ul>
        </>
      )}

      {editing && data && (
        <AccessForm
          person={editing === "new" ? null : editing}
          modules={data.modules}
          departments={data.departments}
          onClose={() => setEditing(null)}
          onSave={async (d) => {
            const body = { name: d.name, modules: d.modules, departments: d.departments };
            if (editing === "new") setAdded(await post<Person>("/api/access", { ...body, email: d.email }));
            else await patch(`/api/access/${encodeURIComponent(editing.email)}`, body);
            setEditing(null);
            load();
          }}
        />
      )}
    </Page>
  );
}

/** "Chat, Skills (edit), FMS (view: Production, QC)" */
function describe(p: Person, data: Data): string {
  const parts = data.modules.filter((m) => p.modules[m.key]).map((m) => {
    const level = p.modules[m.key];
    const notes = m.levels.length > 1 ? [level] : [];
    if (m.key !== "fms") return notes.length ? `${m.label} (${notes[0]})` : m.label;
    const names = p.departments.includes("*")
      ? "all departments"
      : p.departments.map((id) => data.departments.find((x) => x.id === id)?.name).filter(Boolean).join(", ") || "no department left";
    return `${m.label} (${level}: ${names})`;
  });
  return parts.length ? parts.join(", ") : "No modules yet.";
}

function Added({ person, onClose }: { person: Person; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const text = `You can now use BSM AI: ${window.location.origin}\nClick "Sign in with Google" and choose ${person.email}.`;
  return (
    <div role="status" className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-ok-soft px-4 py-3 text-[14px]">
      <p>{person.name} is added. Send them the link, and they sign in with {person.email}.</p>
      <div className="flex gap-2">
        <button className={`${btnGhost} inline-flex items-center gap-1.5`} onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}>
          {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy message"}
        </button>
        <button className={btnGhost} onClick={onClose}>Close</button>
      </div>
    </div>
  );
}
