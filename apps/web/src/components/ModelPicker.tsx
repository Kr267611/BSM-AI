"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Sparkles } from "lucide-react";
import { PROVIDER_COLOR, type ModelInfo } from "@/lib/api";

const TIER_LABEL: Record<string, string> = { fast: "Fast + cheap", main: "Main", power: "Most capable", any: "Test" };

export function ProviderDot({ provider }: { provider: ModelInfo["provider"] }) {
  return <span className="inline-block size-2.5 flex-none rounded-full" style={{ background: PROVIDER_COLOR[provider] }} aria-hidden />;
}

export function ModelPicker({
  models,
  value,
  onChange,
}: {
  models: ModelInfo[];
  value: string;
  onChange: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const current = models.find((m) => m.id === value);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, []);

  const usable = (m: ModelInfo) => m.has_key && m.enabled;

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex items-center gap-2 whitespace-nowrap rounded-lg border border-line bg-surface px-3 py-1.5 text-[13.5px] font-medium hover:border-line-strong"
      >
        {value === "auto" ? <Sparkles size={14} className="text-indigo" /> : current && <ProviderDot provider={current.provider} />}
        <span className="max-w-[110px] truncate sm:max-w-none">{value === "auto" ? "Auto model" : current?.label ?? value}</span>
        <ChevronDown size={14} className="text-ink-3" />
      </button>

      {open && (
        <div
          role="listbox"
          className="scroll-thin absolute right-0 z-30 mt-1.5 max-h-[min(70vh,520px)] w-[min(330px,calc(100vw-24px))] overflow-y-auto rounded-xl border border-line bg-surface p-1.5 shadow-[0_12px_32px_-12px_rgba(21,26,45,0.28)]"
        >
          <Option
            selected={value === "auto"}
            onClick={() => {
              onChange("auto");
              setOpen(false);
            }}
            title="Auto"
            subtitle="The router picks a model per question: cheap where it is enough, big where it matters."
            icon={<Sparkles size={14} className="text-indigo" />}
          />
          <div className="my-1 border-t border-line" />
          {models.map((m) => (
            <Option
              key={m.id}
              selected={value === m.id}
              disabled={!usable(m)}
              onClick={() => {
                onChange(m.id);
                setOpen(false);
              }}
              title={m.label}
              badge={m.free ? "Free" : TIER_LABEL[m.tier]}
              subtitle={!m.has_key ? "API key not set" : !m.enabled ? "Turned off on the Models page" : m.about}
              icon={<ProviderDot provider={m.provider} />}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function Option(props: {
  selected: boolean;
  disabled?: boolean;
  onClick: () => void;
  title: string;
  subtitle: string;
  badge?: string;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      role="option"
      aria-selected={props.selected}
      disabled={props.disabled}
      onClick={props.onClick}
      className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-paper disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:bg-transparent"
    >
      <span className="mt-1">{props.icon}</span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2 text-[13.5px] font-medium">
          {props.title}
          {props.badge && <span className="rounded bg-paper px-1.5 py-px text-[11.5px] font-normal text-ink-2">{props.badge}</span>}
        </span>
        <span className="block text-[12.5px] leading-snug text-ink-3">{props.subtitle}</span>
      </span>
      {props.selected && <Check size={15} className="mt-1 text-indigo" />}
    </button>
  );
}
