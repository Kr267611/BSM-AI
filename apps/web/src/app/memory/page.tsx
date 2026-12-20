"use client";

import { useCallback, useEffect, useState } from "react";
import { can, useMe } from "@/lib/access";
import { Trash2 } from "lucide-react";
import { api, del, post, timeAgo } from "@/lib/api";
import { btnPrimary, ErrorNote, inputCls, Page, Section } from "@/components/Page";

type Mem = { id: string; text: string; created_at: number };
type VQ = { id: string; question: string; sql: string; created_at: number };

export default function MemoryPage() {
  const edit = can(useMe(), "memory", "edit");
  const [memory, setMemory] = useState<Mem[]>([]);
  const [verified, setVerified] = useState<VQ[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<{ memory: Mem[]; verified_queries: VQ[] }>("/api/memory")
      .then((r) => {
        setMemory(r.memory);
        setVerified(r.verified_queries);
      })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  return (
    <Page title="Memory" intro="The agent reads these notes at the start of every chat. Write how you want answers, and keep correct SQL in the verified list so similar questions are faster and right.">
      {error && <ErrorNote text={error} />}
      <Section title="Company notes" note="Every chat of everyone reads these. Each person's own memory is on their Your memory page.">
        {edit && <form
          className="mb-4 flex gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!text.trim()) return;
            await post("/api/memory", { text });
            setText("");
            load();
          }}
        >
          <input className={inputCls} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. “show weaving numbers in metres”" />
          <button className={`${btnPrimary} whitespace-nowrap`} type="submit">Remember</button>
        </form>}
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {memory.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-4 px-5 py-3 text-[14.5px]">
              {m.text}
              {edit && <button aria-label="Delete" className="rounded p-1.5 text-ink-3 hover:bg-paper hover:text-bad" onClick={async () => { await del(`/api/memory/${m.id}`); load(); }}>
                <Trash2 size={15} />
              </button>}
            </li>
          ))}
          {!memory.length && <li className="px-5 py-3 text-[14px] text-ink-3">Nothing saved yet.</li>}
        </ul>
      </Section>

      <Section title="Verified queries" note="Click “Correct query, remember it” under an answer in chat to add a query here.">
        <ul className="space-y-3">
          {verified.map((v) => (
            <li key={v.id} className="rounded-xl border border-line bg-surface px-5 py-4">
              <div className="flex items-start justify-between gap-4">
                <p className="text-[14.5px] font-medium">{v.question}</p>
                {edit && <button aria-label="Delete" className="rounded p-1.5 text-ink-3 hover:bg-paper hover:text-bad" onClick={async () => { await del(`/api/verified-queries/${v.id}`); load(); }}>
                  <Trash2 size={15} />
                </button>}
              </div>
              <pre className="scroll-thin mt-2 overflow-x-auto rounded-md border border-line bg-paper px-3 py-2 text-[12px] leading-relaxed text-ink">{v.sql}</pre>
              <p className="mt-1.5 text-[12px] text-ink-3">{timeAgo(v.created_at)}</p>
            </li>
          ))}
          {!verified.length && <li className="text-[14px] text-ink-3">No verified queries yet.</li>}
        </ul>
      </Section>
    </Page>
  );
}
