"use client";

import { useCallback, useEffect, useState } from "react";
import { Play, Trash2 } from "lucide-react";
import { api, del, patch, post, timeAgo } from "@/lib/api";
import { Markdown } from "@/components/Markdown";
import { btnGhost, btnPrimary, ErrorNote, inputCls, Page, Section, Toggle } from "@/components/Page";

type Report = { id: string; name: string; question: string; schedule: string; channel: string; enabled: number; last_run: number | null; last_result: string | null };
type Watch = { id: string; name: string; sql: string; op: string; threshold: number; channel: string; enabled: number; last_value: number | null; last_checked: number | null };

export default function ReportsPage() {
  const [reports, setReports] = useState<Report[]>([]);
  const [watches, setWatches] = useState<Watch[]>([]);
  const [running, setRunning] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", question: "", schedule: "Daily 09:00", channel: "WhatsApp (owner)" });

  const load = useCallback(() => {
    api<Report[]>("/api/reports").then(setReports).catch((e) => setError(e.message));
    api<Watch[]>("/api/watches").then(setWatches).catch(() => {});
  }, []);
  useEffect(load, [load]);

  async function run(id: string) {
    setRunning(id);
    try {
      await post(`/api/reports/${id}/run`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setRunning(null);
    load();
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!form.name.trim() || !form.question.trim()) return;
    await post("/api/reports", { ...form, enabled: true });
    setForm({ ...form, name: "", question: "" });
    load();
  }

  async function check() {
    setChecking(true);
    await post("/api/watches/check").catch((e) => setError(e.message));
    setChecking(false);
    load();
  }

  return (
    <Page
      title="Reports & alerts"
      intro="Saved sawaal schedule pe chalte hain aur jawab WhatsApp ya email pe jaata hai. Business Watch numbers pe nazar rakhta hai aur limit cross hote hi alert bhejta hai. Scheduled run kabhi khud kuch nahi bhejta jisme approval chahiye."
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}

      <Section title="Scheduled reports" note="Abhi 'Abhi chalao' se test karo. Cron scheduler (Render worker / n8n) Phase 4 mein judega.">
        <ul className="space-y-3">
          {reports.map((r) => (
            <li key={r.id} className="rounded-xl border border-line bg-surface px-5 py-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-[15px] font-semibold">{r.name}</h3>
                  <p className="mt-0.5 text-[14px] text-ink-2">“{r.question}”</p>
                  <p className="mt-1.5 text-[12.5px] text-ink-3">
                    {r.schedule}, {r.channel}
                    {r.last_run ? `, last run ${timeAgo(r.last_run)}` : ", abhi tak nahi chala"}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button className={`${btnGhost} flex items-center gap-1.5`} onClick={() => run(r.id)} disabled={running !== null}>
                    <Play size={13} /> {running === r.id ? "Chal raha hai…" : "Abhi chalao"}
                  </button>
                  <Toggle on={!!r.enabled} label={`${r.name} chalu`} onChange={async (v) => { await patch(`/api/reports/${r.id}`, { enabled: v }); load(); }} />
                  <button aria-label={`Delete ${r.name}`} className="rounded p-1.5 text-ink-3 hover:bg-paper hover:text-bad" onClick={async () => { await del(`/api/reports/${r.id}`); load(); }}>
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
              {r.last_result && (
                <details className="mt-3 rounded-lg bg-paper px-4 py-2.5">
                  <summary className="cursor-pointer text-[13px] font-medium text-indigo">Pichhla result dekho</summary>
                  <div className="mt-2"><Markdown text={r.last_result} /></div>
                </details>
              )}
            </li>
          ))}
        </ul>

        <form onSubmit={add} className="mt-5 grid gap-3 rounded-xl border border-dashed border-line-strong p-5 sm:grid-cols-2">
          <h3 className="text-[14px] font-semibold sm:col-span-2">Nayi report</h3>
          <input className={inputCls} placeholder="Naam, jaise “Roz ka dispatch status”" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className={inputCls} placeholder="Schedule, jaise Daily 09:00" value={form.schedule} onChange={(e) => setForm({ ...form, schedule: e.target.value })} />
          <input className={`${inputCls} sm:col-span-2`} placeholder="Sawaal, jaise “aaj kitne orders dispatch hue?”" value={form.question} onChange={(e) => setForm({ ...form, question: e.target.value })} />
          <select className={inputCls} value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}>
            <option>WhatsApp (owner)</option>
            <option>WhatsApp (HOD group)</option>
            <option>Email (accounts)</option>
          </select>
          <button className={btnPrimary} type="submit">Report save karo</button>
        </form>
      </Section>

      <Section title="Business Watch" note="Har check ek read-only SQL chalata hai aur number ko limit se milata hai.">
        <div className="mb-3">
          <button className={btnGhost} onClick={check} disabled={checking}>{checking ? "Check ho raha hai…" : "Abhi check karo"}</button>
        </div>
        <div className="overflow-hidden rounded-xl border border-line bg-surface">
          <table className="w-full text-[14px]">
            <thead>
              <tr className="border-b border-line text-left text-[13px] text-ink-2">
                <th className="px-4 py-2.5 font-semibold">Watch</th>
                <th className="px-4 py-2.5 font-semibold">Limit</th>
                <th className="px-4 py-2.5 text-right font-semibold">Abhi</th>
                <th className="px-4 py-2.5 font-semibold">Halat</th>
                <th className="px-4 py-2.5 font-semibold">Alert kahan</th>
              </tr>
            </thead>
            <tbody>
              {watches.map((w) => {
                const v = w.last_value;
                const hit = v !== null && ({ ">": v > w.threshold, "<": v < w.threshold, ">=": v >= w.threshold, "<=": v <= w.threshold } as Record<string, boolean>)[w.op];
                return (
                  <tr key={w.id} className="border-b border-line last:border-0">
                    <td className="px-4 py-3">
                      <span className="font-medium">{w.name}</span>
                      <code className="mt-0.5 block max-w-[46ch] truncate text-[12px] text-ink-3" title={w.sql}>{w.sql}</code>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">{w.op} {w.threshold.toLocaleString("en-IN")}</td>
                    <td className="px-4 py-3 text-right">{v === null ? "—" : v.toLocaleString("en-IN")}</td>
                    <td className="px-4 py-3">
                      {v === null ? (
                        <span className="text-ink-3">Check nahi hua</span>
                      ) : hit ? (
                        <span className="whitespace-nowrap rounded-full bg-bad-soft px-2.5 py-0.5 text-[12.5px] font-medium text-bad">▲ Limit cross</span>
                      ) : (
                        <span className="whitespace-nowrap rounded-full bg-ok-soft px-2.5 py-0.5 text-[12.5px] text-ok">✓ Theek</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-ink-2">{w.channel}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>
    </Page>
  );
}
