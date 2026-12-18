"use client";

import { useEffect } from "react";
import { X } from "lucide-react";

/** A modal box: a sheet from the bottom on a phone. Closes on Escape and on a click beside it. */
export function Dialog({ title, label, onClose, compact, wide, children }: { title?: string; label?: string; onClose: () => void; compact?: boolean; wide?: boolean; children: React.ReactNode }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 md:items-center md:p-6"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title ?? label}
        className={`bsm-rise max-h-[90dvh] w-full overflow-y-auto rounded-t-2xl border border-line bg-surface p-5 pb-[max(20px,env(safe-area-inset-bottom))] shadow-[0_24px_60px_rgba(0,0,0,0.5)] md:rounded-2xl md:p-6 ${compact ? "md:max-w-[380px]" : wide ? "md:max-w-[680px]" : "md:max-w-[460px]"}`}
      >
        {title && (
          <div className="mb-1 flex items-center justify-between gap-3">
            <h2 className="text-[18px] font-semibold">{title}</h2>
            <button aria-label="Close" className="grid size-8 place-items-center rounded-md text-ink-3 hover:bg-paper hover:text-ink" onClick={onClose}>
              <X size={18} />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
