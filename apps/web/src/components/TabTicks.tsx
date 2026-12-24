import { partNote, type Part } from "@/lib/fmsSetup";

/** Every tab of a sheet that has stages, with a tick for those that count together as one system. */
export function TabTicks({ parts, ticks, onChange, disabled }: {
  parts: Part[]; ticks: string[]; onChange: (tabs: string[]) => void; disabled?: boolean;
}) {
  return (
    <ul className="mt-2 divide-y divide-line rounded-lg border border-line">
      {parts.map((p) => {
        const on = ticks.includes(p.tab);
        return (
          <li key={p.tab}>
            <label className="flex cursor-pointer items-start gap-2.5 px-3 py-2">
              <input type="checkbox" className="mt-1 shrink-0" checked={on} disabled={disabled}
                onChange={(e) => onChange(parts.map((x) => x.tab).filter((t) => (t === p.tab ? e.target.checked : ticks.includes(t))))} />
              <span className="min-w-0 break-words">
                <span className={`font-medium ${on ? "text-ink" : "text-ink-2"}`}>{p.tab}</span>
                <span className="block text-[12.5px] text-ink-3">{partNote(p)}</span>
                {p.note && <span className="block text-[12.5px] text-ink-2">{p.note.charAt(0).toUpperCase() + p.note.slice(1)}.</span>}
              </span>
            </label>
          </li>
        );
      })}
    </ul>
  );
}
