"use client";

import { useState } from "react";
import { can, useMe } from "@/lib/access";
import { Undo2 } from "lucide-react";
import { undoDrivePlan, undoSheetPlan } from "@/lib/api";
import type { Turn } from "@/lib/turns";

/** Undo for a sheet edit or a Drive file change, by plan id. Shows the result in place. */
export function UndoPlanButton({ planId, done = false, drive = false }: { planId: string; done?: boolean; drive?: boolean }) {
  const edit = can(useMe(), "drive_changes", "edit");
  const [state, setState] = useState<"idle" | "busy" | "done">(done ? "done" : "idle");
  const [note, setNote] = useState("");

  async function undo() {
    setState("busy");
    setNote("");
    try {
      const r = await (drive ? undoDrivePlan : undoSheetPlan)(planId);
      if (r.status === "applied") {
        setState("done");
        setNote(drive ? `Undone: ${r.undone ?? 0} files restored` : `Undone: ${r.undone ?? 0} cells restored`);
      } else {
        setState("idle");
        setNote(r.message || "Could not undo");
      }
    } catch (e) {
      setState("idle");
      setNote(e instanceof Error ? e.message : "Could not undo");
    }
  }

  if (!edit) return done ? <span className="text-[12.5px] text-ink-3">Undone</span> : null;
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button
        onClick={undo}
        disabled={state !== "idle"}
        className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-[13px] text-ink-2 hover:bg-paper disabled:opacity-60"
      >
        <Undo2 size={13} /> {state === "busy" ? "Undoing…" : state === "done" ? "Undone" : "Undo"}
      </button>
      {note && <span className="text-[12.5px] text-ink-2">{note}</span>}
    </span>
  );
}

/** Under an answer that wrote to a sheet: what was written, with Undo. */
export function SheetUndo({ turn }: { turn: Turn }) {
  const applied = turn.steps.filter(
    (s) =>
      s.kind === "tool" &&
      (s.name === "sheet_edit_apply" || s.name === "mydrive_sheet_edit_apply" || s.name === "fms_fix_apply") &&
      s.result?.status === "applied" &&
      typeof s.result?.plan_id === "string",
  );
  const files = turn.steps.filter(
    (s) =>
      s.kind === "tool" &&
      s.name === "mydrive_change_apply" &&
      (s.result?.status === "applied" || s.result?.status === "partial") &&
      typeof s.result?.plan_id === "string",
  );
  if (!applied.length && !files.length) return null;
  return (
    <div className="mt-2 space-y-1.5">
      {applied.map((s) => {
        const r = (s.kind === "tool" ? s.result : undefined) ?? {};
        const errors = Array.isArray(r.errors) ? (r.errors as { cell: string; value: string }[]) : [];
        return (
          <div key={String(r.plan_id)} className="flex flex-wrap items-center gap-2 text-[13px] text-ink-2">
            <span>
              Wrote {String(r.written ?? 0)} cells in sheet &ldquo;{String(r.spreadsheet ?? "")}&rdquo;.
              {errors.length > 0 && <span className="text-bad"> {errors.map((e) => `${e.cell}: ${e.value}`).join(", ")}</span>}
            </span>
            <UndoPlanButton planId={String(r.plan_id)} />
          </div>
        );
      })}
      {files.map((s) => {
        const r = (s.kind === "tool" ? s.result : undefined) ?? {};
        return (
          <div key={String(r.plan_id)} className="flex flex-wrap items-center gap-2 text-[13px] text-ink-2">
            <span>{String(r.done ?? 0)} actions done in Google Drive.</span>
            <UndoPlanButton planId={String(r.plan_id)} drive />
          </div>
        );
      })}
    </div>
  );
}
