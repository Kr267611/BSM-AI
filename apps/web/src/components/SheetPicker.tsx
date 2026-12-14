"use client";

import { useEffect, useRef, useState } from "react";
import { Check, FileSpreadsheet, Plus, Search, X } from "lucide-react";
import { api, timeAgo, type AttachedSheet } from "@/lib/api";

export const MAX_SHEETS = 3;

type PickerSheet = AttachedSheet & { path: string; modified: string };
type PickerResponse = { connected: boolean; sheets: PickerSheet[]; error?: string };

/** The + button in the question box: lists every Google Sheet the Drive connector can see, newest first. */
export function SheetPicker({ selected, onAdd }: { selected: AttachedSheet[]; onAdd: (s: AttachedSheet) => void }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<PickerResponse | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const full = selected.length >= MAX_SHEETS;

  useEffect(() => {
    if (!open) return;
    const click = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", click);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", click);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  function toggle() {
    const next = !open;
    setOpen(next);
    setQuery("");
    if (next) {
      // Fetched on every open, so a sheet added to Drive a minute ago shows up.
      setFailed(null);
      api<PickerResponse>("/api/drive/sheet-picker")
        .then(setData)
        .catch((e) => setFailed(e instanceof Error ? e.message : String(e)));
    }
  }

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = (data?.sheets ?? []).filter((s) => words.every((w) => `${s.name} ${s.path}`.toLowerCase().includes(w)));

  return (
    <div ref={box} className="relative flex-none">
      <button
        type="button"
        onClick={toggle}
        aria-label="Add a sheet from Drive"
        title="Add a sheet from Drive"
        aria-expanded={open}
        className={`grid size-10 place-items-center rounded-xl text-ink-2 transition hover:bg-line hover:text-ink ${open ? "bg-line text-ink" : ""}`}
      >
        <Plus size={20} />
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Add a sheet from Drive"
          className="absolute bottom-full left-0 z-30 mb-2 flex max-h-[min(420px,60vh)] w-[min(380px,calc(100vw-2rem))] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-[0_12px_40px_rgba(0,0,0,0.35)]"
        >
          <div className="border-b border-line px-3 pt-3 pb-2">
            <p className="text-[13px] font-semibold text-ink">Add a sheet from Drive</p>
            <p className="mt-0.5 text-[12px] text-ink-3">
              {full ? `${MAX_SHEETS} sheets are attached. Remove one to add another.` : "The AI will answer from the sheets you add."}
            </p>
            <div className="mt-2 flex items-center gap-2 rounded-lg border border-line bg-paper px-2.5">
              <Search size={14} className="flex-none text-ink-3" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search sheets"
                aria-label="Search sheets"
                className="h-9 min-w-0 flex-1 bg-transparent text-[14px] outline-none placeholder:text-ink-3"
              />
            </div>
          </div>

          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto p-1.5">
            {failed ? (
              <p className="px-2 py-3 text-[13px] text-bad">Could not load your sheets: {failed}</p>
            ) : !data ? (
              <p className="px-2 py-3 text-[13px] text-ink-3">Loading sheets…</p>
            ) : !data.connected ? (
              <p className="px-2 py-3 text-[13px] text-ink-2">
                Google Drive is not connected, so there are no sheets to show. Turn on the Google Drive connector on the Plugins page.
                {data.error ? <span className="mt-1 block text-[12px] text-ink-3">{data.error}</span> : null}
              </p>
            ) : shown.length === 0 ? (
              <p className="px-2 py-3 text-[13px] text-ink-3">
                {query ? `No sheet matches “${query}”.` : "No Google Sheets in the shared BSM AI folder yet."}
              </p>
            ) : (
              <ul>
                {shown.map((s) => {
                  const added = selected.some((x) => x.id === s.id);
                  const folder = s.path.split("/").slice(0, -1).join(" / ");
                  const when = Date.parse(s.modified);
                  return (
                    <li key={s.id}>
                      <button
                        type="button"
                        disabled={added || full}
                        onClick={() => {
                          onAdd({ id: s.id, name: s.name });
                          setOpen(false);
                        }}
                        className="flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left hover:bg-paper disabled:cursor-default disabled:hover:bg-transparent"
                      >
                        <FileSpreadsheet size={17} className={`flex-none ${added ? "text-ok" : "text-ok/80"}`} />
                        <span className="min-w-0 flex-1">
                          <span className={`block truncate text-[14px] ${full && !added ? "text-ink-3" : "text-ink"}`}>{s.name}</span>
                          <span className="block truncate text-[12px] text-ink-3">
                            {folder || "BSM AI"}
                            {Number.isFinite(when) ? ` · edited ${timeAgo(when / 1000)}` : ""}
                          </span>
                        </span>
                        {added && <Check size={16} className="flex-none text-ok" aria-label="Added" />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** The attached sheets, shown above the question box; × takes one off the chat. */
export function SheetChips({ sheets, onRemove }: { sheets: AttachedSheet[]; onRemove: (id: string) => void }) {
  if (sheets.length === 0) return null;
  return (
    <ul aria-label="Attached sheets" className="flex flex-wrap gap-1.5 px-1 pt-1 pb-2">
      {sheets.map((s) => (
        <li
          key={s.id}
          className="flex max-w-[260px] items-center gap-1.5 rounded-lg border border-line bg-paper py-1 pr-1 pl-2 text-[13px] text-ink"
        >
          <FileSpreadsheet size={14} className="flex-none text-ok" />
          <span className="truncate" title={s.name}>
            {s.name}
          </span>
          <button
            type="button"
            onClick={() => onRemove(s.id)}
            aria-label={`Remove ${s.name}`}
            className="grid size-5 flex-none place-items-center rounded text-ink-3 hover:bg-line hover:text-ink"
          >
            <X size={13} />
          </button>
        </li>
      ))}
    </ul>
  );
}
