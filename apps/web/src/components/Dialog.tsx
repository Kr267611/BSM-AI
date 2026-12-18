"use client";

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

/** Open dialogs, oldest first: Escape closes only the newest (a dialog opened from inside another). */
const openDialogs: object[] = [];

/** A modal box: a sheet from the bottom on a phone. Closes on Escape and on a click beside it.
 * Rendered into <body>, so a dialog opened from inside another covers the whole screen. */
export function Dialog({ title, label, onClose, compact, wide, children }: { title?: string; label?: string; onClose: () => void; compact?: boolean; wide?: boolean; children: React.ReactNode }) {
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });
  useEffect(() => {
    const me = {};
    openDialogs.push(me);
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && openDialogs[openDialogs.length - 1] === me) close.current();
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      openDialogs.splice(openDialogs.indexOf(me), 1);
    };
  }, []);

  return createPortal(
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
    </div>,
    document.body,
  );
}
