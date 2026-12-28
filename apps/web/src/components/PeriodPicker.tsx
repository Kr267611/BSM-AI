import { PERIODS, periodName } from "@/lib/weakSpots";

/** Last week, 4 weeks or 8 weeks, with the days it covers. `weeks`: 0 when none of them is chosen. `month`: offers this month
 *  too. `updating`: the numbers shown are the last ones, new ones are coming. */
export function PeriodPicker({ weeks, onChange, month, range, updating }: {
  weeks: number; onChange: (weeks: number) => void; month?: { on: boolean; onPick: () => void }; range: string; updating?: boolean;
}) {
  const cls = (on: boolean) => `rounded-md px-2.5 py-1 text-[13px] font-medium ${on ? "bg-paper text-ink shadow-sm" : "text-ink-3 hover:text-ink"}`;
  return (
    <div className="flex items-center gap-2">
      <div role="radiogroup" aria-label="Period" className="flex rounded-lg border border-line-strong bg-surface p-0.5">
        {month && <button role="radio" aria-checked={month.on} onClick={month.onPick} className={cls(month.on)} title="The 1st of the month to yesterday, as the company's own score">This month</button>}
        {PERIODS.map((w) => (
          <button key={w} role="radio" aria-checked={weeks === w} onClick={() => onChange(w)} className={cls(weeks === w)}>
            {periodName(w)}
          </button>
        ))}
      </div>
      {range && <span className="text-[13px] tabular-nums text-ink-3">{range}{updating && ", updating…"}</span>}
    </div>
  );
}
