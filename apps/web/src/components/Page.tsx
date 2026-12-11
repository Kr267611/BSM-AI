export function Page({ title, intro, actions, children }: { title: string; intro?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-[1080px] px-8 pt-9 pb-16">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.015em]">{title}</h1>
            {intro && <p className="mt-2 max-w-[68ch] text-[15px] leading-relaxed text-ink-2">{intro}</p>}
          </div>
          {actions}
        </header>
        <div className="mt-8">{children}</div>
      </div>
    </div>
  );
}

export function Section({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="mt-10 first:mt-0">
      <h2 className="text-[17px] font-semibold">{title}</h2>
      {note && <p className="mt-1 max-w-[70ch] text-[13.5px] text-ink-3">{note}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

export function Toggle({ on, onChange, label, disabled }: { on: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={`relative h-6 w-10 flex-none rounded-full transition-colors disabled:opacity-40 ${on ? "bg-indigo" : "bg-line-strong"}`}
    >
      <span className={`absolute top-0.5 size-5 rounded-full bg-white shadow transition-[left] ${on ? "left-[18px]" : "left-0.5"}`} />
    </button>
  );
}

export function ErrorNote({ text }: { text: string }) {
  return <p className="rounded-lg border border-bad/30 bg-bad-soft px-4 py-3 text-[14px] text-bad">{text}</p>;
}

export const inputCls =
  "w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-[14px] outline-none focus:border-indigo placeholder:text-ink-3";
export const btnPrimary =
  "rounded-lg bg-indigo px-4 py-2 text-[14px] font-semibold text-white hover:bg-indigo-deep disabled:opacity-50";
export const btnGhost = "rounded-lg border border-line-strong bg-surface px-3 py-1.5 text-[13.5px] font-medium hover:bg-paper disabled:opacity-50";
