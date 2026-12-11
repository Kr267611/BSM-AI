"use client";

import { useCallback, useEffect, useState } from "react";
import { api, inr, put, PROVIDER_NAME, type ModelsResponse } from "@/lib/api";
import { ProviderDot } from "@/components/ModelPicker";
import { ErrorNote, Page, Section, Toggle } from "@/components/Page";

const INTENTS: { key: string; label: string; example: string }[] = [
  { key: "chat", label: "Normal baat-cheet", example: "“Namaste”, “tum kya kar sakte ho?”" },
  { key: "data", label: "Data ke sawaal (SQL)", example: "“is mahine kitne PO direct gaye?”" },
  { key: "docs", label: "Documents ke sawaal", example: "“purchase policy mein approval limit?”" },
  { key: "action", label: "Kuch bhejna / likhna", example: "“late doers ko reminder bhejo”" },
  { key: "complex", label: "Mushkil analysis", example: "“PO pricing verify karo, compare karo”" },
];
const TIERS = [
  { key: "fast", label: "Fast" },
  { key: "main", label: "Main" },
  { key: "power", label: "Power" },
] as const;

export default function ModelsPage() {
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
      intro="Har sawaal pehle router ke paas jaata hai. Router dekhta hai sawaal kis type ka hai, aur us type ke tier ka pehla chalu model jawab deta hai. Sasta model jahan chal jaaye, bada model sirf mushkil kaam pe."
    >
      {error && <ErrorNote text={`Models load nahi hue: ${error}`} />}
      {data && (
        <>
          <Section title="Kis sawaal pe kaunsa tier" note="Badlav turant lagu hota hai. Chat screen pe model khud chunne se ye rule us chat ke liye skip ho jaata hai.">
            <div className="overflow-hidden rounded-xl border border-line bg-surface">
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="border-b border-line text-left text-[13px] text-ink-2">
                    <th className="px-4 py-2.5 font-semibold">Sawaal ka type</th>
                    <th className="px-4 py-2.5 font-semibold">Tier</th>
                    <th className="px-4 py-2.5 font-semibold">Abhi jawab dega</th>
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
                          <div className="inline-flex rounded-lg border border-line bg-paper p-0.5" role="radiogroup" aria-label={`${it.label} ka tier`}>
                            {TIERS.map((t) => (
                              <button
                                key={t.key}
                                role="radio"
                                aria-checked={tier === t.key}
                                onClick={() => setTier(it.key, t.key)}
                                className={`rounded-md px-3 py-1 text-[13px] ${tier === t.key ? "bg-surface font-semibold text-indigo shadow-sm" : "text-ink-2 hover:text-ink"}`}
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
                            <span className="text-ink-3">Demo (koi key nahi)</span>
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
            title="Saare models"
            note={`Keys apps/api/.env mein daalo. Price USD per 1M tokens, rupaye ₹${data.usd_inr}/$ se. OpenAI/Gemini ke model ID aur price .env se aate hain; badalte rehte hain, isliye provider ki site pe check karke bharo.`}
          >
            <div className="overflow-x-auto rounded-xl border border-line bg-surface">
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="border-b border-line text-left text-[13px] text-ink-2">
                    <th className="px-4 py-2.5 font-semibold">Model</th>
                    <th className="px-4 py-2.5 font-semibold">Tier</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Input / Output</th>
                    <th className="px-4 py-2.5 text-right font-semibold">30 din</th>
                    <th className="px-4 py-2.5 font-semibold">Status</th>
                    <th className="px-4 py-2.5 font-semibold">Chalu</th>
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
                        ${m.input_usd} / ${m.output_usd}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {inr(m.usage_30d.cost_inr)}
                        <span className="block text-[12.5px] text-ink-3">{m.usage_30d.calls} calls</span>
                      </td>
                      <td className="px-4 py-3">
                        {m.has_key ? (
                          <span className="rounded-full bg-ok-soft px-2.5 py-0.5 text-[12.5px] text-ok">Key mili</span>
                        ) : (
                          <span className="rounded-full bg-paper px-2.5 py-0.5 text-[12.5px] text-ink-3">Key nahi</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <Toggle on={m.enabled} onChange={(v) => toggle(m.id, v)} label={`${m.label} chalu`} />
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
