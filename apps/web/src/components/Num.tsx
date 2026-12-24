/** A white box with a thin line around it. */
export const card = "rounded-xl border border-line bg-surface";

/** A count that opens its jobs, when there are any. */
export function Num({ n, label, cls = "", onOpen }: { n: number; label: string; cls?: string; onOpen?: () => void }) {
  const box = "inline-flex min-h-7 min-w-7 items-center";
  if (!onOpen || n === 0) return <span className={`${box} ${n === 0 ? "text-ink-3" : cls}`}>{n}</span>;
  return <button className={`${box} hover:underline ${cls}`} aria-label={label} onClick={onOpen}>{n}</button>;
}
