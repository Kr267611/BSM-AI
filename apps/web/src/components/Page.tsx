import { Check } from "lucide-react";
import type { Tone } from "@/lib/connectors";
import { MenuButton } from "./Sidebar";

export function Page({ title, intro, actions, children }: { title: string; intro?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1080px] flex-wrap items-end justify-between gap-x-6 gap-y-3 px-4 pt-3 pb-4 md:px-8 md:pt-6 md:pb-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <MenuButton />
              <h1 className="font-serif text-[22px] leading-tight font-medium tracking-[-0.01em] text-ink">{title}</h1>
            </div>
            {intro && <p className="mt-1.5 max-w-[72ch] text-[13.5px] leading-relaxed text-ink-3">{intro}</p>}
          </div>
          {actions}
        </div>
      </header>
      <div className="mx-auto max-w-[1080px] px-4 pt-5 pb-16 md:px-8 md:pt-7">{children}</div>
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
      className={`relative h-6 w-10 flex-none rounded-full transition-colors disabled:opacity-40 ${on ? "bg-accent" : "bg-line-strong"}`}
    >
      <span className={`absolute top-0.5 size-5 rounded-full bg-white shadow transition-[left] ${on ? "left-[18px]" : "left-0.5"}`} />
    </button>
  );
}

export function ErrorNote({ text }: { text: string }) {
  return <p className="rounded-lg border border-bad/30 bg-bad-soft px-4 py-3 text-[14px] text-bad">{text}</p>;
}

export const inputCls =
  "w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-[16px] outline-none focus:border-accent md:text-[14px] placeholder:text-ink-3";
export const btnPrimary =
  "rounded-lg bg-accent px-4 py-2 text-[14px] font-semibold text-white hover:bg-accent-deep disabled:opacity-50";
export const btnGhost = "rounded-lg border border-line-strong bg-surface px-3 py-1.5 text-[13.5px] font-medium hover:bg-paper disabled:opacity-50";

const PILL_TONE: Record<Tone, string> = { ok: "text-ok", attn: "text-attn", bad: "text-bad", muted: "text-ink-2" };

/** A small status label: a dot (or a check) and a word or two, in the tone's colour. */
export function Pill({ tone, label, check }: { tone: Tone; label: string; check?: boolean }) {
  return (
    <span
      className={`inline-flex h-6 flex-none items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 text-[12px] font-medium whitespace-nowrap ${PILL_TONE[tone]}`}
    >
      {check ? <Check size={12} strokeWidth={2.5} aria-hidden /> : <span aria-hidden className="size-1.5 rounded-full bg-current" />}
      {label}
    </span>
  );
}
