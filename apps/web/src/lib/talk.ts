// The small voice panel (components/Talk.tsx), without any React: which key opens it, where its button shows and when
// it starts a new chat. Tests in tests/talk.test.mjs.

/** Pages without the panel: nobody is signed in there, or the page is the panel itself (the Windows app's window). */
const WITHOUT = ["/login", "/link", "/talk"];

export const talksHere = (pathname: string) => !WITHOUT.includes(pathname);

type Key = Pick<KeyboardEvent, "code" | "ctrlKey" | "shiftKey" | "altKey" | "metaKey" | "repeat">;

/** Ctrl+M by the key's place, so it also works while the keyboard writes Hindi. */
export const isTalkKey = (e: Key) => e.code === "KeyM" && e.ctrlKey && !e.shiftKey && !e.altKey && !e.metaKey && !e.repeat;

/** The round button in the corner; the chat page and Ask FMS have their own voice button there. */
export const showsButton = (pathname: string, tab: string | null) =>
  talksHere(pathname) && pathname !== "/" && !(pathname === "/fms" && tab === "ask");

const KEEP_MS = 10 * 60_000;

/** Reopened long after it was closed: a new chat, so that a new question does not pay for an old one. */
export const startsFresh = (closedAt: number | null, now: number) => closedAt !== null && now - closedAt > KEEP_MS;
