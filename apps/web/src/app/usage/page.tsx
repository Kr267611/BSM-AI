"use client";

import { useEffect, useState } from "react";
import { api, inr } from "@/lib/api";
import { ErrorNote, Page, Section } from "@/components/Page";

type Usage = {
  total_spent_inr: number;
  month_spent_inr: number;
  monthly_budget_inr: number;
  total_budget_inr: number;
  calls: number;
  questions: number;
  by_model: { model: string; label: string; provider: string; calls: number; cost_inr: number; input_tokens: number; output_tokens: number }[];
  by_purpose: { purpose: string; calls: number; cost_inr: number }[];
  days: { day: string; cost_inr: number; calls: number }[];
};

export default function UsagePage() {
  const [u, setU] = useState<Usage | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Usage>("/api/usage").then(setU).catch((e) => setError(e.message));
  }, []);

  return (
    <Page
      title="Usage & budget"
      intro="AI ka kharcha har model call pe gina jaata hai. 12 mahine ka LLM budget ₹2 lakh hai, yaani lagbhag ₹16,000 har mahine. Mahine ki limit cross hone pe agent naye sawaal lena band kar deta hai."
    >
      {error && <ErrorNote text={`Usage load nahi hua: ${error}`} />}
      {u && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <Meter label="Is mahine" spent={u.month_spent_inr} budget={u.monthly_budget_inr} />
            <Meter label="Poore budget mein se" spent={u.total_spent_inr} budget={u.total_budget_inr} />
            <div className="rounded-xl border border-line bg-surface px-5 py-4">
              <p className="text-[13px] text-ink-2">Sawaal / model calls</p>
              <p className="mt-1 text-[28px] font-semibold tracking-tight">
                {u.questions.toLocaleString("en-IN")} <span className="text-[16px] font-normal text-ink-3">/ {u.calls.toLocaleString("en-IN")}</span>
              </p>
              <p className="mt-1 text-[12.5px] text-ink-3">
                Ek sawaal ka average {inr(u.questions ? u.total_spent_inr / u.questions : 0)}
              </p>
            </div>
          </div>

          <Section title="Roz ka kharcha (30 din)">
            <DailyBars days={u.days} />
          </Section>

          <Section title="Model-wise kharcha" note="Router aur agent dono ke calls shamil hain.">
            {u.by_model.length === 0 ? (
              <p className="text-[14px] text-ink-3">Abhi koi call nahi hua. Chat pe ek sawaal puchho.</p>
            ) : (
              <ModelBars rows={u.by_model} />
            )}
          </Section>
        </>
      )}
    </Page>
  );
}

function Meter({ label, spent, budget }: { label: string; spent: number; budget: number }) {
  const pct = budget ? Math.min(100, (spent / budget) * 100) : 0;
  const state = pct >= 90 ? "bad" : pct >= 70 ? "attn" : "ok";
  return (
    <div className="rounded-xl border border-line bg-surface px-5 py-4">
      <p className="text-[13px] text-ink-2">{label}</p>
      <p className="mt-1 text-[28px] font-semibold tracking-tight">
        {inr(spent)} <span className="text-[16px] font-normal text-ink-3">/ {inr(budget, 0)}</span>
      </p>
      <div className="mt-3 h-2 rounded-full bg-paper" role="meter" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} aria-label={`${label}: ${pct.toFixed(1)}% kharch`}>
        <div className="h-2 rounded-full" style={{ width: `${Math.max(pct, 0.8)}%`, background: `var(--${state})` }} />
      </div>
      <p className="mt-1.5 text-[12.5px] text-ink-3">
        {pct.toFixed(1)}% kharch{state !== "ok" ? (state === "bad" ? ", limit ke kareeb" : ", dhyan do") : ""}
      </p>
    </div>
  );
}

/** Single-series bars: one hue, rounded data-end, hover tooltip, table fallback via title. */
function DailyBars({ days }: { days: Usage["days"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [now] = useState(() => Date.now());
  const byDay = new Map(days.map((d) => [d.day, d]));
  const series = Array.from({ length: 30 }, (_, i) => {
    const d = new Date(now - (29 - i) * 86400000);
    const key = d.toLocaleDateString("en-CA");
    return { key, label: d.toLocaleDateString("en-IN", { day: "numeric", month: "short" }), cost: byDay.get(key)?.cost_inr ?? 0, calls: byDay.get(key)?.calls ?? 0 };
  });
  const max = Math.max(...series.map((s) => s.cost), 0.0001);
  const h = 160;
  return (
    <div className="rounded-xl border border-line bg-surface px-5 pt-5 pb-3">
      <div className="relative" style={{ height: h }}>
        <div className="absolute inset-x-0 top-0 border-t border-dashed border-line" />
        <span className="absolute -top-2.5 right-0 bg-surface pl-1 text-[11.5px] text-ink-3">{inr(max)}</span>
        <div className="absolute inset-0 flex items-end gap-[2px]">
          {series.map((s, i) => (
            <div
              key={s.key}
              className="relative flex h-full flex-1 items-end"
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              tabIndex={0}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              aria-label={`${s.label}: ${inr(s.cost)}, ${s.calls} calls`}
            >
              <div
                className="w-full rounded-t-[4px]"
                style={{ height: s.cost ? `${Math.max((s.cost / max) * 100, 2)}%` : 0, background: hover === i ? "var(--indigo-deep)" : "var(--indigo)" }}
              />
              {hover === i && (
                <div className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 -translate-x-1/2 rounded-md bg-ink px-2.5 py-1.5 text-[12px] whitespace-nowrap text-white">
                  {s.label}: {inr(s.cost)}, {s.calls} calls
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="mt-2 flex justify-between border-t border-line-strong pt-1.5 text-[11.5px] text-ink-3">
        <span>{series[0].label}</span>
        <span>aaj</span>
      </div>
    </div>
  );
}

function ModelBars({ rows }: { rows: Usage["by_model"] }) {
  const max = Math.max(...rows.map((r) => r.cost_inr), 0.0001);
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-surface">
      <table className="w-full text-[14px]">
        <thead>
          <tr className="border-b border-line text-left text-[13px] text-ink-2">
            <th className="px-4 py-2.5 font-semibold">Model</th>
            <th className="w-[40%] px-4 py-2.5 font-semibold">Kharcha</th>
            <th className="px-4 py-2.5 text-right font-semibold">Calls</th>
            <th className="px-4 py-2.5 text-right font-semibold">Tokens in / out</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.model} className="border-b border-line last:border-0">
              <td className="px-4 py-3 font-medium">{r.label}</td>
              <td className="px-4 py-3">
                <div className="flex items-center gap-3">
                  <div className="h-2.5 flex-1 rounded-full bg-paper">
                    <div className="h-2.5 rounded-r-[4px] rounded-l-full bg-indigo" style={{ width: `${Math.max((r.cost_inr / max) * 100, r.cost_inr ? 2 : 0)}%` }} />
                  </div>
                  <span className="w-20 text-right">{inr(r.cost_inr)}</span>
                </div>
              </td>
              <td className="px-4 py-3 text-right">{r.calls.toLocaleString("en-IN")}</td>
              <td className="px-4 py-3 text-right text-ink-2">
                {(r.input_tokens ?? 0).toLocaleString("en-IN")} / {(r.output_tokens ?? 0).toLocaleString("en-IN")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
