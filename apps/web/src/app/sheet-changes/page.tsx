"use client";

import { useCallback, useEffect, useState } from "react";
import { api, timeAgo, type SheetChange } from "@/lib/api";
import { ErrorNote, Page } from "@/components/Page";
import { UndoPlanButton } from "@/components/SheetChanges";

type Group = { plan_id: string; at: number; who: string; sheet: string; tab: string; undone: boolean; rows: SheetChange[] };

function groups(changes: SheetChange[]): Group[] {
  const out = new Map<string, Group>();
  for (const c of changes) {
    if (c.undo_of) continue; // Undo's own rows show as "undone" on the original
    const g = out.get(c.plan_id) ?? {
      plan_id: c.plan_id, at: c.at, who: c.user_email, sheet: c.spreadsheet_name ?? c.tab, tab: c.tab,
      undone: false, rows: [],
    };
    g.rows.push(c);
    g.undone = g.undone || c.undone_at !== null;
    out.set(c.plan_id, g);
  }
  return [...out.values()];
}

export default function SheetChangesPage() {
  const [items, setItems] = useState<Group[]>([]);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(() => {
    api<SheetChange[]>("/api/sheet-changes")
      .then((r) => setItems(groups(r)))
      .catch((e) => setError(e.message))
      .finally(() => setLoaded(true));
  }, []);
  useEffect(load, [load]);

  return (
    <Page
      title="Sheet changes"
      intro="AI ne aapke approval se Google Sheets mein jo badlaav kiye. Galat laga to Undo karo: purani value ya formula wapas aa jaayega, agar beech mein kisi ne wo cell na badla ho."
    >
      {error && <ErrorNote text={error} />}
      {loaded && !items.length && !error && (
        <p className="text-[14px] text-ink-3">Abhi koi badlaav nahi. Chat mein bolo, jaise &ldquo;Master Scoring mein Asha ka score 82 kar do&rdquo;.</p>
      )}
      <ul className="space-y-3">
        {items.map((g) => (
          <li key={g.plan_id} className="rounded-xl border border-line bg-surface px-5 py-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[14.5px] font-medium text-ink">
                {g.sheet} › {g.tab}: {g.rows.length} cells
              </p>
              <UndoPlanButton planId={g.plan_id} done={g.undone} />
            </div>
            <p className="mt-0.5 text-[12.5px] text-ink-3">
              {g.who || "Password login"}, {timeAgo(g.at)}
            </p>
            <table className="mt-2 w-full text-left text-[13px]">
              <tbody className="divide-y divide-line">
                {g.rows.map((c) => (
                  <tr key={c.id}>
                    <td className="py-1 pr-3 font-mono text-[12px] text-ink-3">{c.cell.split("!").pop()}</td>
                    <td className="py-1 pr-3 font-mono text-[12px] text-ink-3 line-through decoration-ink-3/40">
                      {c.before_formula || c.before_value || "—"}
                    </td>
                    <td className="py-1 font-mono text-[12px] text-ink">{c.after || "(khaali)"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </li>
        ))}
      </ul>
    </Page>
  );
}
