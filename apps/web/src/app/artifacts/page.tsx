"use client";

import { useCallback, useEffect, useState } from "react";
import { Download, Trash2 } from "lucide-react";
import { api, del, timeAgo } from "@/lib/api";
import { DataTable } from "@/components/DataTable";
import { btnGhost, ErrorNote, Page } from "@/components/Page";

type Artifact = { id: string; title: string; columns: string[]; rows: unknown[][]; sql: string; created_at: number };

function toCsv(a: Artifact) {
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [a.columns.map(esc).join(","), ...a.rows.map((r) => r.map(esc).join(","))].join("\n");
}

export default function ArtifactsPage() {
  const [items, setItems] = useState<Artifact[]>([]);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<Artifact[]>("/api/artifacts").then(setItems).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  return (
    <Page title="Saved tables" intro="Chat ke jawab se save ki gayi tables. CSV download karke Excel mein kholo.">
      {error && <ErrorNote text={error} />}
      {!items.length && !error && (
        <p className="rounded-xl border border-dashed border-line-strong px-5 py-8 text-[14.5px] text-ink-2">
          Abhi koi table save nahi hai. Chat mein data wala sawaal puchho, phir jawab ke neeche “Table save karo” dabao.
        </p>
      )}
      <ul className="space-y-6">
        {items.map((a) => (
          <li key={a.id}>
            <div className="mb-2 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-[16px] font-semibold">{a.title}</h2>
                <p className="text-[12.5px] text-ink-3">
                  {a.rows.length.toLocaleString("en-IN")} rows, {timeAgo(a.created_at)}
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  className={`${btnGhost} flex items-center gap-1.5`}
                  onClick={() => {
                    const url = URL.createObjectURL(new Blob([toCsv(a)], { type: "text/csv" }));
                    const link = document.createElement("a");
                    link.href = url;
                    link.download = `${a.title.slice(0, 40).replace(/[^\w-]+/g, "_")}.csv`;
                    link.click();
                    URL.revokeObjectURL(url);
                  }}
                >
                  <Download size={14} /> CSV
                </button>
                <button aria-label="Delete" className="rounded p-1.5 text-ink-3 hover:bg-paper hover:text-bad" onClick={async () => { await del(`/api/artifacts/${a.id}`); load(); }}>
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
            <DataTable columns={a.columns} rows={a.rows} />
          </li>
        ))}
      </ul>
    </Page>
  );
}
