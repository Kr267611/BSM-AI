"use client";

import { useEffect, useRef, useState } from "react";
import { Ellipsis } from "lucide-react";

export type MenuItem = { label: string; onSelect: () => void; danger?: boolean };

/** A three-dot button with a small menu. Closes on Escape, on a click outside it, and after a pick;
 * the focus goes back to the button, so a dialog the pick opens can give it back there. */
export function RowMenu({ label, items }: { label: string; items: MenuItem[] }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", key, true);
    };
  }, [open]);

  return (
    <div ref={box} className="relative flex-none">
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        className="grid size-9 place-items-center rounded-lg text-ink-3 hover:bg-paper hover:text-ink"
        onClick={() => setOpen((v) => !v)}
      >
        <Ellipsis size={18} />
      </button>
      {open && (
        <div
          role="menu"
          aria-label={label}
          className="absolute right-0 top-10 z-40 min-w-[170px] rounded-xl border border-line bg-surface p-1 shadow-[0_8px_24px_rgba(28,31,29,0.10)]"
        >
          {items.map((it) => (
            <button
              key={it.label}
              type="button"
              role="menuitem"
              className={`block w-full rounded-lg px-3 py-2 text-left text-[13.5px] font-medium hover:bg-paper ${it.danger ? "text-bad" : "text-ink"}`}
              onClick={() => {
                setOpen(false);
                button.current?.focus();
                it.onSelect();
              }}
            >
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
