// Permission mode in chat: "ask" shows a card before every write; "auto" lets sheet edits, Drive changes and tasks on
// the person's own PC run without one. The server decides what really skips the card (the auto_mode access and each
// tool's rule); this only remembers the choice and words it.

export type PermissionMode = "ask" | "auto";

export const PERMISSION_KEY = "bsm:permission";

export const MODES: { id: PermissionMode; label: string; help: string }[] = [
  { id: "ask", label: "Ask every time", help: "A card before every change or message." },
  { id: "auto", label: "Auto", help: "Sheet edits, Drive changes and tasks on your PC run without a card." },
];

/** What to send with a question: Auto only when the person chose it and may use it. */
export function modeToSend(saved: string | null, allowed: boolean): PermissionMode {
  return saved === "auto" && allowed ? "auto" : "ask";
}

/** The line under the question box. */
export function modeNote(mode: PermissionMode): string {
  return mode === "auto"
    ? "Auto mode: sheet edits, Drive changes, tasks on your PC and WhatsApp messages from your phone run without asking. Other messages, new websites and Trash still ask."
    : "BSM AI can make mistakes. It asks for your approval before sending or writing anything.";
}
