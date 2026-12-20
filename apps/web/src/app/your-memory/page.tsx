"use client";

import { useCallback, useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { api, del, post, timeAgo } from "@/lib/api";
import type { MemoryLine } from "@/lib/memory";
import { btnPrimary, ErrorNote, inputCls, Page, Section } from "@/components/Page";

/** The person's own memory: what the AI keeps about them for every chat. Only they see and change it. */
export default function YourMemoryPage() {
  const [lines, setLines] = useState<MemoryLine[] | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<{ lines: MemoryLine[] }>("/api/my-memory")
      .then((r) => setLines(r.lines))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(load, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setError("");
    try {
      await post("/api/my-memory", { text });
      setText("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function forget(id: string) {
    setError("");
    try {
      await del(`/api/my-memory/${id}`);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <Page
      title="Your memory"
      intro="BSM AI keeps these lines about you and reads them in every chat of yours. Say “remember …” in a chat to add one. Only you see this list."
    >
      {error && <ErrorNote text={error} />}
      <Section title="What BSM AI remembers about you">
        <form className="mb-4 flex gap-2" onSubmit={add}>
          <label htmlFor="remember" className="sr-only">
            Something to remember
          </label>
          <input
            id="remember"
            className={inputCls}
            value={text}
            maxLength={300}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. “show my reports in lakh”"
          />
          <button className={`${btnPrimary} whitespace-nowrap`} type="submit">
            Remember
          </button>
        </form>
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {(lines ?? []).map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-4 px-5 py-3 text-[14.5px]">
              <span className="min-w-0">
                {m.text}
                {m.created_at ? <span className="ml-2 text-[12px] text-ink-3">{timeAgo(m.created_at)}</span> : null}
              </span>
              <button
                aria-label={`Forget: ${m.text}`}
                title="Forget"
                className="flex-none rounded p-1.5 text-ink-3 hover:bg-paper hover:text-bad"
                onClick={() => forget(m.id)}
              >
                <Trash2 size={15} />
              </button>
            </li>
          ))}
          {lines && !lines.length && <li className="px-5 py-3 text-[14px] text-ink-3">Nothing remembered yet.</li>}
          {!lines && !error && <li className="px-5 py-3 text-[14px] text-ink-3">Loading…</li>}
        </ul>
      </Section>
    </Page>
  );
}
