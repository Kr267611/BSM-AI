"use client";

import { useCallback, useEffect, useState } from "react";
import { can, useMe } from "@/lib/access";
import { api, inr, put, PROVIDER_NAME, type ModelsResponse } from "@/lib/api";
import { ProviderDot } from "@/components/ModelPicker";
import { ErrorNote, Page, Section, Toggle } from "@/components/Page";

const INTENTS: { key: string; label: string; example: string }[] = [
  { key: "chat", label: "General chat", example: "“Hello”, “what can you do?”" },
  { key: "data", label: "Data questions (SQL)", example: "“how many POs went direct this month?”" },
  { key: "docs", label: "Document questions", example: "“approval limit in the purchase policy?”" },
  { key: "action", label: "Send / write something", example: "“send a reminder to late doers”" },
  { key: "complex", label: "Complex analysis", example: "“verify and compare PO pricing”" },
];
const TIERS = [
  { key: "fast", label: "Fast" },
  { key: "main", label: "Main" },
  { key: "power", label: "Power" },
] as const;

export default function ModelsPage() {
  const edit = can(useMe(), "models", "edit");
  const [data, setData] = useState<ModelsResponse | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<ModelsResponse>("/api/models").then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function setTier(intent: string, tier: string) {
    if (!data) return;
    const routing = { ...data.routing, [intent]: tier };
    setData({ ...data, routing: routing as ModelsResponse["routing"] });
    await put("/api/routing", { routing });
    load();
  }

  async function toggle(id: string, enabled: boolean) {
    await put(`/api/models/${id}`, { enabled });
    load();
  }

  const byId = Object.fromEntries((data?.models ?? []).map((m) => [m.id, m]));
  const firstUsable = (tier: string) =>
    (data?.tiers[tier] ?? []).map((id) => byId[id]).find((m) => m && m.has_key && m.enabled);

  return (
    <Page
      title="Models & routing"
      intro="Every question goes to the router first. It decides the question type, and the first enabled model in that tier answers. Cheap models where they are enough, the big model only for hard work."
    >
      {error && <ErrorNote text={`Could not load models: ${error}`} />}
      {data && (
        <>
          <Section title="Which tier answers which question" note="Changes apply immediately. Picking a model on the chat screen skips this rule for that chat.">
            <div className="overflow-x-auto rounded-xl border border-line bg-surface">
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="border-b border-line text-left text-[13px] text-ink-2">
                    <th className="px-4 py-2.5 font-semibold">Question type</th>
                    <th className="px-4 py-2.5 font-semibold">Tier</th>
                    <th className="px-4 py-2.5 font-semibold">Answers now</th>
                  </tr>
                </thead>
                <tbody>
                  {INTENTS.map((it) => {
                    const tier = data.routing[it.key];
                    const m = firstUsable(tier);
                    return (
                      <tr key={it.key} className="border-b border-line last:border-0">
                        <td className="px-4 py-3">
                          <span className="font-medium">{it.label}</span>
                          <span className="block text-[12.5px] text-ink-3">{it.example}</span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="inline-flex rounded-lg border border-line bg-paper p-0.5" role="radiogroup" aria-label={`Tier for ${it.label}`}>
                            {TIERS.map((t) => (
                              <button
                                key={t.key}
                                role="radio"
                                aria-checked={tier === t.key}
                                disabled={!edit}
                                onClick={() => setTier(it.key, t.key)}
                                className={`rounded-md px-3 py-1 text-[13px] ${tier === t.key ? "bg-surface font-semibold text-indigo shadow-sm" : "text-ink-2 enabled:hover:text-ink"}`}
                              >
                                {t.label}
                              </button>
                            ))}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          {m ? (
                            <span className="flex items-center gap-2">
                              <ProviderDot provider={m.provider} /> {m.label}
                            </span>
                          ) : (
                            <span className="text-ink-3">Demo (no key)</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Section>

          <Section
            title="All models"
            note={`API keys go in the server settings (Render). Prices are USD per 1M tokens, shown in rupees at ₹${data.usd_inr}/$. Model IDs and prices change often, so check the provider's site.`}
          >
            <div className="overflow-x-auto rounded-xl border border-line bg-surface">
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="border-b border-line text-left text-[13px] text-ink-2">
                    <th className="px-4 py-2.5 font-semibold">Model</th>
                    <th className="px-4 py-2.5 font-semibold">Tier</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Input / Output</th>
                    <th className="px-4 py-2.5 text-right font-semibold">30 days</th>
                    <th className="px-4 py-2.5 font-semibold">Status</th>
                    <th className="px-4 py-2.5 font-semibold">On</th>
                  </tr>
                </thead>
                <tbody>
                  {data.models.map((m) => (
                    <tr key={m.id} className="border-b border-line last:border-0">
                      <td className="px-4 py-3">
                        <span className="flex items-center gap-2 font-medium">
                          <ProviderDot provider={m.provider} /> {m.label}
                        </span>
                        <span className="block pl-[18px] text-[12.5px] text-ink-3">
                          {PROVIDER_NAME[m.provider]}, <code>{m.id}</code>
                        </span>
                      </td>
                      <td className="px-4 py-3 capitalize text-ink-2">{m.tier}</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {m.free ? <span className="text-ok">Free</span> : `$${m.input_usd} / $${m.output_usd}`}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {inr(m.usage_30d.cost_inr)}
                        <span className="block text-[12.5px] text-ink-3">{m.usage_30d.calls} calls</span>
                      </td>
                      <td className="px-4 py-3">
                        {m.has_key ? (
                          <span className="rounded-full bg-ok-soft px-2.5 py-0.5 text-[12.5px] text-ok">Key set</span>
                        ) : (
                          <span className="rounded-full bg-paper px-2.5 py-0.5 text-[12.5px] text-ink-3">No key</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <Toggle on={m.enabled} onChange={(v) => toggle(m.id, v)} label={`${m.label} on`} disabled={!edit} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
        </>
      )}
    </Page>
  );
}
