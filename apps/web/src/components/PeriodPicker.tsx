import { PERIODS, periodName } from "@/lib/weakSpots";

/** Last week, 4 weeks or 8 weeks, with the days it covers. `weeks`: 0 when none of them is chosen. `updating`: the numbers shown are the last ones, new ones are coming. */
export function PeriodPicker({ weeks, onChange, range, updating }: {
  weeks: number; onChange: (weeks: number) => void; range: string; updating?: boolean;
}) {
  return (
    <div className="flex items-center gap-2">
      <div role="radiogroup" aria-label="Period" className="flex rounded-lg border border-line-strong bg-surface p-0.5">
        {PERIODS.map((w) => (
          <button key={w} role="radio" aria-checked={weeks === w} onClick={() => onChange(w)}
            className={`rounded-md px-2.5 py-1 text-[13px] font-medium ${weeks === w ? "bg-paper text-ink shadow-sm" : "text-ink-3 hover:text-ink"}`}>
            {periodName(w)}
          </button>
        ))}
      </div>
      {range && <span className="text-[13px] tabular-nums text-ink-3">{range}{updating && ", updating…"}</span>}
    </div>
  );
}
