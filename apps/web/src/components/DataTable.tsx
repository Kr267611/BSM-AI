export function DataTable({ columns, rows, max = 50 }: { columns: string[]; rows: unknown[][]; max?: number }) {
  const shown = rows.slice(0, max);
  return (
    <div className="scroll-thin max-h-80 overflow-auto rounded-md border border-line bg-surface">
      <table className="w-full border-collapse text-[13px]">
        <thead className="sticky top-0 bg-surface">
          <tr>
            {columns.map((c, i) => (
              <th
                key={c}
                className={`border-b border-line-strong px-3 py-1.5 font-semibold whitespace-nowrap text-ink-2 ${i ? "text-right" : "text-left"}`}
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((r, ri) => (
            <tr key={ri} className="even:bg-paper/60">
              {r.map((v, ci) => (
                <td key={ci} className={`border-b border-line px-3 py-1 whitespace-nowrap ${ci ? "text-right" : "text-left"}`}>
                  {v === null ? <span className="text-ink-3">—</span> : typeof v === "number" ? v.toLocaleString("en-IN") : String(v)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > max && (
        <p className="px-3 py-1.5 text-[12px] text-ink-3">
          Pehli {max} rows dikh rahi hain, kul {rows.length.toLocaleString("en-IN")}.
        </p>
      )}
    </div>
  );
}
