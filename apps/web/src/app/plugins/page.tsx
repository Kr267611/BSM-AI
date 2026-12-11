"use client";

import { useCallback, useEffect, useState } from "react";
import { api, patch } from "@/lib/api";
import { ErrorNote, Page, Toggle } from "@/components/Page";

type Plugin = {
  id: string;
  name: string;
  description: string;
  category: string;
  status: "connected" | "demo" | "not_connected";
  enabled: number;
  tools: string[];
  needs_approval: string[];
};

const STATUS: Record<Plugin["status"], { label: string; cls: string }> = {
  connected: { label: "Juda hua", cls: "bg-ok-soft text-ok" },
  demo: { label: "Demo", cls: "bg-attn-soft text-attn" },
  not_connected: { label: "Abhi nahi juda", cls: "bg-paper text-ink-3" },
};

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Plugin[]>("/api/plugins").then(setPlugins).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function toggle(p: Plugin, enabled: boolean) {
    setError("");
    try {
      await patch(`/api/plugins/${p.id}`, { enabled });
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <Page
      title="Plugins"
      intro="Har software ek plugin se judta hai, aur andar se har plugin ek MCP server hai. Naya software jodne ke liye agent ka code nahi badalta. Band plugin ke tools agent ko dikhte hi nahi."
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}
      <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
        {plugins.map((p) => (
          <li key={p.id} className="flex flex-wrap items-start gap-4 px-5 py-4">
            <div className="min-w-[240px] flex-1">
              <div className="flex items-center gap-2.5">
                <h2 className="text-[15px] font-semibold">{p.name}</h2>
                <span className={`rounded-full px-2.5 py-0.5 text-[12px] ${STATUS[p.status].cls}`}>{STATUS[p.status].label}</span>
              </div>
              <p className="mt-1 max-w-[62ch] text-[14px] text-ink-2">{p.description}</p>
              {p.tools.length > 0 && (
                <p className="mt-2 flex flex-wrap gap-1.5 text-[12.5px]">
                  {p.tools.map((t) => (
                    <code key={t} className={`rounded px-1.5 py-0.5 ${p.needs_approval.includes(t) ? "bg-attn-soft text-attn" : "bg-paper text-ink-2"}`}>
                      {t}
                      {p.needs_approval.includes(t) ? " (approval)" : ""}
                    </code>
                  ))}
                </p>
              )}
            </div>
            <div className="flex items-center gap-3 pt-1">
              {p.status === "not_connected" ? (
                <span className="text-[13px] text-ink-3">Roadmap mein</span>
              ) : (
                <Toggle on={!!p.enabled} onChange={(v) => toggle(p, v)} label={`${p.name} chalu`} />
              )}
            </div>
          </li>
        ))}
      </ul>
    </Page>
  );
}
