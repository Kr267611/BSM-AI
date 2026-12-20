// The person's own memory as it shows in chat. Pure: `npm test` runs it (tests/memory.test.mjs).
import type { Turn } from "./turns";

export type MemoryLine = { id: string; text: string; created_at?: number };

/** Lines the AI saved in this answer (memory_save that finished with status "saved"), shown as "Remembered". */
export function remembered(turn: Turn): MemoryLine[] {
  return turn.steps.flatMap((s) => {
    if (s.kind !== "tool" || s.name !== "memory_save" || s.status !== "ok" || s.result?.status !== "saved") return [];
    const { id, text } = s.result;
    return typeof id === "string" && typeof text === "string" ? [{ id, text }] : [];
  });
}
