import { Fragment, type ReactNode } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { GradeChip, pct, type Grade, type JobFilter, type Score } from "@/components/DepartmentScore";
import { days } from "@/lib/bySystem";

/** One line of the System-wise or Doer-wise tab, as the API sends it (fms_weak.side with names). */
export type SideLine = Score & { grade: Grade; late_now: number; delayed: number; avg_delay: number | null };
export type SideRow = SideLine & { department: string; department_id: string; worst: { stage: string; days: number } | null };
export type Sort = { key: string; down: boolean };

const COLS: { key: string; label: string; hint?: string }[] = [
  { key: "planned", label: "Planned" },
  { key: "done", label: "Actual (done)" },
  { key: "late", label: "Late", hint: "Done after the Plan date" },
  { key: "pending", label: "Pending" },
  { key: "score_pct", label: "Score" },
  { key: "late_now", label: "Late now", hint: "Open jobs whose Plan date has passed, from any week" },
  { key: "avg_delay", label: "Average delay", hint: "Of the period's jobs that are behind their plan" },
  { key: "worst", label: "Most delayed job", hint: "The open job waiting longest, from any week" },
];
const td = "px-3 py-2 tabular-nums";
const link = "tabular-nums hover:underline";

/** Systems or doers side by side. Every heading sorts, every count opens its jobs. */
export function SideTable<T extends SideRow>({ rows, name, what, cell, worst, total, under, sort, setSort, range, onJobs }: {
  rows: T[]; name: { key: string; label: string };
  /** Whose jobs a count opens. */ what: (r: T) => JobFilter;
  cell: (r: T) => ReactNode; worst: (r: T) => string;
  /** The last line: its name and the numbers of all rows together. */ total?: { name: string; line: SideLine & { worst: { days: number } | null } };
  /** Shown over the full width under a row. */ under?: (r: T) => ReactNode;
  sort: Sort; setSort: (s: Sort) => void; range: { week: string; weeks: number }; onJobs: (f: JobFilter) => void;
}) {
  // The first press shows what needs attention: the lowest score, the biggest count; names from A.
  const press = (key: string) => setSort(sort.key === key ? { key, down: !sort.down } : { key, down: key !== name.key && key !== "score_pct" });
  const lateJobs = (r: T) => { const w = what(r); onJobs({ ...w, title: `${w.title}: late now`, late: true }); };
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-surface">
      <table className="w-full min-w-[980px] text-[14px]">
        <thead className="border-b border-line text-[12.5px] text-ink-3">
          <tr>
            {[name, ...COLS].map((c: { key: string; label: string; hint?: string }) => (
              <th key={c.key} title={c.hint} aria-sort={sort.key === c.key ? (sort.down ? "descending" : "ascending") : "none"} className="px-3 py-2 text-left font-medium">
                <button className={`inline-flex items-center gap-1 whitespace-nowrap hover:text-ink ${sort.key === c.key ? "text-ink" : ""}`} onClick={() => press(c.key)}>
                  {c.label}{sort.key === c.key && (sort.down ? <ArrowDown size={12} /> : <ArrowUp size={12} />)}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const more = under?.(r);
            const w = what(r);
            return (
              <Fragment key={`${r.department_id}|${w.system ?? ""}|${w.doer ?? ""}`}>
                <tr className={`align-top ${more ? "" : "border-b border-line last:border-0"}`}>
                  <td className="px-3 py-2">{cell(r)}</td>
                  <td className={td}>{r.planned > 0
                    ? <button className={link} onClick={() => onJobs({ ...w, title: `${w.title}: jobs in the period`, ...range })}>{r.planned}</button>
                    : 0}</td>
                  <td className={td}>{r.done}</td>
                  <td className={td}>{r.late}</td>
                  <td className={td}>{r.pending}</td>
                  <td className="whitespace-nowrap px-3 py-2">{r.score_pct === null
                    ? <span className="text-ink-3">Nothing planned</span>
                    : <><span className="mr-2 font-semibold tabular-nums">{pct(r.score_pct)}</span><GradeChip grade={r.grade} /></>}</td>
                  <td className={td}>{r.late_now > 0
                    ? <button className={`${link} font-semibold text-bad`} onClick={() => lateJobs(r)}>{r.late_now}</button>
                    : 0}</td>
                  <td className={`${td} whitespace-nowrap`}>{days(r.avg_delay)}</td>
                  <td className="px-3 py-2">{r.worst ? (
                    <button className="text-left hover:underline" onClick={() => lateJobs(r)}>
                      <span className="font-semibold tabular-nums text-bad">{days(r.worst.days)}</span>
                      <span className="block text-[12.5px] text-ink-2">{worst(r)}</span>
                    </button>
                  ) : <span className="text-ink-3">—</span>}</td>
                </tr>
                {more && <tr className="border-b border-line last:border-0"><td colSpan={COLS.length + 1} className="px-3 pb-3">{more}</td></tr>}
              </Fragment>
            );
          })}
        </tbody>
        {total && (
          <tfoot className="border-t border-line-strong font-semibold">
            <tr>
              <td className="px-3 py-2">{total.name}</td>
              <td className={td}>{total.line.planned}</td><td className={td}>{total.line.done}</td><td className={td}>{total.line.late}</td>
              <td className={td}>{total.line.pending}</td><td className={td}>{pct(total.line.score_pct)}</td><td className={td}>{total.line.late_now}</td>
              <td className={`${td} whitespace-nowrap`}>{days(total.line.avg_delay)}</td><td className={td}>{days(total.line.worst?.days ?? null)}</td>
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
}

/** The few numbers above the table: label, value, a line under it. */
export function Glance({ items }: { items: [string, ReactNode, ReactNode][] }) {
  return (
    <dl className="mb-5 grid grid-cols-2 gap-x-6 gap-y-4 lg:grid-cols-[auto_auto_auto_1fr]">
      {items.map(([label, value, note]) => (
        <div key={label} className="min-w-0">
          <dt className="text-[13px] text-ink-3">{label}</dt>
          <dd className="mt-0.5 text-[20px] font-semibold tabular-nums">{value}</dd>
          <dd className="mt-0.5 text-[13px] text-ink-2">{note}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Which department's rows to show; nothing when there is only one. */
export function DepartmentSelect({ departments, value, onChange, className }: {
  departments: { id: string; name: string }[]; value: string; onChange: (id: string) => void; className: string;
}) {
  if (departments.length < 2) return null;
  return (
    <select className={className} aria-label="Department" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All departments</option>
      {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
    </select>
  );
}
