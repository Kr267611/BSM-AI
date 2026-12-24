import { useEffect, useState } from "react";
import { ErrorNote, btnGhost } from "@/components/Page";

const SLOW = 6000; // ms; after a restart the server needs a moment
const WIDTHS = ["w-40", "w-28", "w-48", "w-32", "w-44", "w-36"];

/** In place of a list until its first answer: the shape of its rows, or why it did not come and a button to ask again. */
export function Waiting({ what, error, retry }: { what: string; error?: string; retry?: () => void }) {
  if (error) {
    return (
      <div className="space-y-3">
        <ErrorNote text={error} />
        {retry && <button className={btnGhost} onClick={retry}>Try again</button>}
      </div>
    );
  }
  return (
    <div role="status">
      <p className="mb-3 text-[14px] text-ink-3">Loading {what}…<Slow /></p>
      <div aria-hidden className="rounded-xl border border-line bg-surface">
        {WIDTHS.map((w) => (
          <div key={w} className="flex items-center gap-8 border-b border-line px-3 py-4 last:border-0">
            <div className={`h-3 ${w} flex-none animate-pulse rounded bg-line motion-reduce:animate-none`} />
            <div className="h-3 flex-1 animate-pulse rounded bg-line motion-reduce:animate-none" />
          </div>
        ))}
      </div>
    </div>
  );
}

function Slow() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), SLOW);
    return () => clearTimeout(t);
  }, []);
  return slow && " This takes longer than usual. The server may have just restarted.";
}
