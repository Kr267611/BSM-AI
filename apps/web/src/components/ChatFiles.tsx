"use client";

import { FileSpreadsheet, FileText, ImageIcon, LoaderCircle, X } from "lucide-react";
import type { ChatFile } from "@/lib/api";
import type { AddedFile } from "@/lib/chatFiles";

function Picture({ file, size }: { file: Pick<ChatFile, "kind" | "thumb">; size: string }) {
  if (file.thumb)
    // eslint-disable-next-line @next/next/no-img-element -- a data: URL, nothing for next/image to optimise
    return <img src={file.thumb} alt="" className={`${size} flex-none rounded-md border border-line object-cover`} />;
  const Icon = file.kind === "image" ? ImageIcon : file.kind === "pdf" ? FileText : FileSpreadsheet;
  return (
    <span className={`${size} grid flex-none place-items-center rounded-md bg-line/60 ${file.kind === "sheet" ? "text-ok" : "text-accent"}`}>
      <Icon size={17} />
    </span>
  );
}

/** Files added to the next question, above the question box; × takes one off again. */
export function FileChips({ files, onRemove }: { files: AddedFile[]; onRemove: (f: AddedFile) => void }) {
  if (files.length === 0) return null;
  return (
    <ul aria-label="Files for this question" className="flex flex-wrap gap-1.5 px-1 pt-1 pb-2">
      {files.map((f) => (
        <li
          key={f.key}
          className={`flex max-w-full items-center gap-2 rounded-lg border py-1 pr-1 pl-1 text-[13px] sm:max-w-[320px] ${
            f.state === "failed" ? "border-bad/40 bg-bad-soft" : "border-line bg-paper"
          }`}
        >
          <Picture file={f} size="size-9" />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-ink" title={f.name}>
              {f.name}
            </span>
            {f.state === "adding" && (
              <span className="flex items-center gap-1 text-[12px] text-ink-3" role="status">
                <LoaderCircle size={11} className="animate-spin" /> Adding…
              </span>
            )}
            {f.state === "failed" && (
              <span className="block text-[12px] text-bad" role="alert">
                {f.error}
              </span>
            )}
          </span>
          <button
            type="button"
            onClick={() => onRemove(f)}
            aria-label={`Remove ${f.name}`}
            className="grid size-7 flex-none place-items-center rounded text-ink-3 hover:bg-line hover:text-ink"
          >
            <X size={14} />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Files of a question that was sent, in its bubble: photos as pictures, the rest by name. */
export function SentFiles({ files }: { files: ChatFile[] }) {
  return (
    <ul aria-label="Files of this question" className="flex flex-wrap items-end justify-end gap-1.5">
      {files.map((f) =>
        f.thumb ? (
          <li key={f.id}>
            {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL, nothing for next/image to optimise */}
            <img src={f.thumb} alt={f.name} title={f.name} className="max-h-44 max-w-[220px] rounded-xl border border-line object-contain" />
          </li>
        ) : (
          <li key={f.id} className="flex max-w-[280px] items-center gap-2 rounded-xl border border-line bg-surface py-1.5 pr-3 pl-1.5 text-[13px] text-ink">
            <Picture file={f} size="size-8" />
            <span className="truncate" title={f.name}>
              {f.name}
            </span>
          </li>
        ),
      )}
    </ul>
  );
}
