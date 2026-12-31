import type { PanelTab } from "./panel";
import { desktopApi } from "./desktop";
import { forget } from "./kept";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ---- login token ---------------------------------------------------------------

const TOKEN_KEY = "bsm:token";

export function getToken(): string {
  return typeof window === "undefined" ? "" : (localStorage.getItem(TOKEN_KEY) ?? "");
}

export function setToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else {
    localStorage.removeItem(TOKEN_KEY);
    forget();
  }
  desktopApi()?.save_token(token); // the desktop app keeps the login (encrypted) for its next start
}

const NAME_KEY = "bsm:name";
export const NAME_CHANGED = "bsm:name";

/** The name typed at login, used for the greeting and passed to the agent. */
export function getUserName(): string {
  return typeof window === "undefined" ? "" : (localStorage.getItem(NAME_KEY) ?? "");
}

export function setUserName(name: string) {
  const n = name.trim().slice(0, 30);
  if (n) localStorage.setItem(NAME_KEY, n);
  else localStorage.removeItem(NAME_KEY);
  window.dispatchEvent(new Event(NAME_CHANGED));
}

const EMAIL_KEY = "bsm:email";

/** The Google account used to sign in ("" for the setup password). */
export function getUserEmail(): string {
  return typeof window === "undefined" ? "" : (localStorage.getItem(EMAIL_KEY) ?? "");
}

export function setUserEmail(email: string) {
  if (email) localStorage.setItem(EMAIL_KEY, email.slice(0, 120));
  else localStorage.removeItem(EMAIL_KEY);
}

function authHeaders(): Record<string, string> {
  const t = getToken();
  return t ? { authorization: `Bearer ${t}` } : {};
}

/** The server sends a renewed token while you use the app, so a login only ends after 7 days without use. */
function keepFreshToken(res: Response) {
  const fresh = res.headers.get("x-bsm-token");
  if (fresh && getToken()) setToken(fresh);
}

/** Sent when the server refuses something this person has no access to (any more): see lib/access.ts. */
export const NO_ACCESS_EVENT = "bsm:no-access";

/** On a 401, drop the saved token and send the person to the login screen. */
function handleUnauthorized(res: Response) {
  if (res.status !== 401 || typeof window === "undefined") return;
  setToken("");
  const app = desktopApi();
  if (app) {
    app.signed_out(); // Google refuses sign-in inside the app window: the app shows its own sign-in page
    return;
  }
  if (window.location.pathname !== "/login") {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.href = `/login?next=${next}`;
  }
}

export async function api<T = unknown>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...authHeaders(), ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  keepFreshToken(res);
  if (!res.ok) {
    handleUnauthorized(res);
    let detail = `${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
      if (body.code === "no_access") {
        forget(); // nor what pages showed before
        window.dispatchEvent(new Event(NO_ACCESS_EVENT));
      }
    } catch {}
    throw new Error(String(detail));
  }
  return res.json() as Promise<T>;
}

/** Sends a 🎤 recording to the server and gets back the spoken words as text. */
export async function transcribeAudio(audio: Blob): Promise<string> {
  const res = await fetch(`${API_URL}/api/voice/transcribe`, {
    method: "POST",
    headers: { "content-type": audio.type || "audio/webm", ...authHeaders() },
    body: audio,
    cache: "no-store",
  });
  keepFreshToken(res);
  if (!res.ok) {
    handleUnauthorized(res);
    let detail = `Voice error ${res.status}`;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new Error(String(detail));
  }
  return ((await res.json()) as { text: string }).text;
}

/** Which voice reads answers aloud in voice mode: Fish Audio or ElevenLabs (server key set), or the browser's own. */
export type VoiceService = "fish" | "elevenlabs" | "browser";

export function voiceConfig() {
  return api<{ tts: VoiceService }>("/api/voice/config");
}

/** The text as speech (mp3) from the server's voice service. Throws if the server has no voice key or it fails. */
export async function speakAudio(text: string): Promise<Blob> {
  const res = await fetch(`${API_URL}/api/voice/speak`, {
    method: "POST",
    headers: { "content-type": "application/json", ...authHeaders() },
    body: JSON.stringify({ text }),
    cache: "no-store",
  });
  keepFreshToken(res);
  if (!res.ok) {
    handleUnauthorized(res);
    throw new Error(`Speech error ${res.status}`);
  }
  return res.blob();
}

export const post = <T = unknown>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const put = <T = unknown>(path: string, body: unknown) =>
  api<T>(path, { method: "PUT", body: JSON.stringify(body) });
export const patch = <T = unknown>(path: string, body: unknown) =>
  api<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export const del = <T = unknown>(path: string) => api<T>(path, { method: "DELETE" });

/** The /link page: approve pairing the BSM AI desktop app on this computer, or the Android app (Google login only). */
export const linkPc = (challenge: string, pc: string, kind: "pc" | "phone" = "pc") =>
  post<{ code: string }>("/api/pc/link", { challenge, pc, kind });

/** The latest BSM AI desktop app (Windows installer). */
export const desktopVersion = () => api<{ version: string; url: string }>("/api/desktop/version");

/** The current BSM AI Android app (an APK on a GitHub release). */
export const phoneVersion = () => api<{ version: string; url: string; sha256_url: string }>("/api/phone/version");

// ---- types ------------------------------------------------------------------

export type Provider = "anthropic" | "openai" | "xai" | "gemini" | "groq" | "openrouter" | "zai" | "demo";

export type ModelInfo = {
  id: string;
  provider: Provider;
  label: string;
  tier: "fast" | "main" | "power" | "any";
  input_usd: number;
  output_usd: number;
  cache_read_usd: number | null;
  about: string;
  free?: boolean;
  has_key: boolean;
  enabled: boolean;
  usage_30d: { calls: number; input_tokens: number; output_tokens: number; cost_inr: number };
};

export type ModelsResponse = {
  models: ModelInfo[];
  routing: Record<string, "fast" | "main" | "power">;
  tiers: Record<string, string[]>;
  usd_inr: number;
};

export type SqlResult = { columns: string[]; rows: unknown[][]; row_count: number; truncated?: boolean; sql?: string };

export type Bot = {
  id: string;
  name: string;
  description: string;
  color: string;
  instructions: string;
  plugins: string[] | null; // null = every enabled plugin
  model: string;
  starters: string[];
  builtin: boolean;
};

export const DEFAULT_BOT = "agent";
export const BOTS_CHANGED = "bsm:bots";

export type AgentEvent =
  | { type: "conversation"; conversation_id: string; bot: string }
  | { type: "route"; intent: string; complex: boolean; router: string; router_seconds?: number | null; model: string; model_label: string; provider: Provider; reason: string; bot: string; bot_name: string }
  | { type: "step_start"; step: number; model: string }
  | { type: "llm"; step: number; model: string; thinking: string; text: string; input_tokens: number; cached_tokens: number; output_tokens: number; cost_inr: number; notes: string[] }
  | { type: "tool_call"; step: number; id: string; name: string; input: Record<string, unknown>; needs_approval: boolean }
  | { type: "tool_result"; id: string; ok: boolean; result?: Record<string, unknown>; rows?: number; ms?: number; error?: string }
  | { type: "approval_required"; approval_id: string; tool: string; input: Record<string, unknown>; summary: string; card?: SheetCard | DriveCard | AnswersCard | null }
  | { type: "approval_result"; approval_id: string; decision: string }
  | { type: "auto_approved"; id: string; tool: string; summary: string; card?: SheetCard | DriveCard | AnswersCard | null } // ran without a card (Auto)
  | { type: "file"; step: number; file_id: string; name: string; mime: string }
  | { type: "screen"; step: number; pc?: string; image?: string }
  | { type: "answer_delta"; text: string } // the next words of the answer; `answer` brings all of it at the end
  | { type: "answer"; text: string }
  | { type: "error"; message: string }
  | { type: "done"; steps: number; rows_read: number; seconds: number; cost_inr: number; input_tokens: number; output_tokens: number; models: string[]; message_id: string };

export type RunSummary = Extract<AgentEvent, { type: "done" }>;
export type SheetCardRow = {
  cell: string;
  row: number;
  key: string;
  column: string;
  before_value: string;
  before_formula: string;
  after: string;
};
export type SheetCard = { plan_id: string; spreadsheet: string; tab: string; rows: SheetCardRow[]; count: number; warnings: string[] };
/** One file action on a Drive approval card (rename / move / Trash / restore / Doc text). */
export type DriveCardRow = {
  file_id: string;
  file: string;
  kind: string;
  action: string;
  label: string;
  before: string;
  after: string;
  count?: number | null;
  link: string;
};
/** The answers about an FMS sheet that the AI wants to save (fms_ask.card). */
export type AnswersCard = { kind: "answers"; system: string; count: number; rows: { key: string; tab: string; stage: string; ask: string; before: string; after: string }[] };
export type DriveCard = { kind: "drive"; plan_id: string; count: number; actions: DriveCardRow[] };
export type DriveChange = {
  id: string;
  plan_id: string;
  user_email: string;
  file_id: string;
  file_name: string;
  action: string;
  label: string;
  kind: string;
  before: string;
  after: string;
  link: string;
  at: number;
  undone_at: number | null;
  undoable: boolean;
};

export function undoDrivePlan(planId: string) {
  return post<SheetUndoResult>(`/api/drive-changes/${planId}/undo`, {});
}
export type SheetChange = {
  id: string;
  plan_id: string;
  user_email: string;
  spreadsheet_name: string | null;
  tab: string;
  cell: string;
  before_value: string;
  before_formula: string;
  after: string;
  at: number;
  undone_at: number | null;
  undo_of: string | null;
};
export type SheetUndoResult = { status: string; message?: string; undone?: number };

export function undoSheetPlan(planId: string) {
  return post<SheetUndoResult>(`/api/sheet-changes/${planId}/undo`, {});
}

export type AgentFile = Omit<Extract<AgentEvent, { type: "file" }>, "type" | "step">;

/** Download a file the agent made (Excel, PDF, ...). Needs the login token, so it is fetched, not linked. */
export async function downloadFile(fileId: string, name: string): Promise<void> {
  return downloadAuthed(`/api/files/${encodeURIComponent(fileId)}`, name);
}

/** A CSV of a database answer (server re-runs the query; up to 10,000 rows). */
export function downloadAnswerCsv(messageId: string, stepId: string, name: string): Promise<void> {
  return downloadAuthed(`/api/exports/csv?message=${encodeURIComponent(messageId)}&step=${encodeURIComponent(stepId)}`, name);
}

/** A CSV of a saved report. */
export function downloadSavedCsv(id: string, name: string): Promise<void> {
  return downloadAuthed(`/api/artifacts/${encodeURIComponent(id)}/csv`, name);
}

/** A new Google Sheet in the user's own Drive. */
export type SheetMade = { url: string; title: string; spreadsheet_id?: string; tabs?: { name: string; rows: number; truncated?: boolean }[] };

/** The server's words when Google needs the user to sign in again (new-file permission). */
export const RELOGIN_HINT = "sign in with Google again";

export function googleReloginUrl(): string {
  const here = typeof window === "undefined" ? "/" : window.location.pathname + window.location.search;
  return `${API_URL}/api/auth/google/start?consent=1&next=${encodeURIComponent(here)}`;
}

async function downloadAuthed(path: string, name: string): Promise<void> {
  const res = await fetch(`${API_URL}${path}`, { headers: authHeaders(), cache: "no-store" });
  keepFreshToken(res);
  if (!res.ok) {
    handleUnauthorized(res);
    let detail = `${res.status}`;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new Error(String(detail));
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** A Google Sheet attached to a chat with the + button. */
export type AttachedSheet = { id: string; name: string; source?: "mine" | "shared" };

/** A photo, PDF or Excel file sent with a question; `thumb` is a small picture (data: URL) of a photo. */
export type ChatFile = { id: string; name: string; kind: "image" | "pdf" | "sheet"; thumb?: string };

/** Adds a file for the next question. Throws with the server's words when it can't be used. */
export async function uploadChatFile(file: Blob, name: string, thumb: string, signal?: AbortSignal): Promise<ChatFile> {
  const form = new FormData();
  form.append("file", file, name);
  if (thumb) form.append("thumb", thumb);
  return postForm<ChatFile>("/api/chat-files", form, signal);
}

/** Sends a form with a file. Throws with the server's words. */
export async function postForm<T>(path: string, form: FormData, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { method: "POST", headers: authHeaders(), body: form, signal, cache: "no-store" });
  keepFreshToken(res);
  if (!res.ok) {
    handleUnauthorized(res);
    let detail = `Could not add it (${res.status})`;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new Error(String(detail));
  }
  return (await res.json()) as T;
}

/** POST /api/chat and read the Server-Sent Events stream. */
export async function streamChat(
  body: {
    message: string;
    files?: string[]; // ids from uploadChatFile
    conversation_id?: string | null;
    model: string;
    bot?: string | null;
    user_name?: string;
    sheets?: AttachedSheet[];
    tab?: PanelTab; // the tab open beside the Chrome side panel
    permission?: "ask" | "auto"; // Permission mode; the server checks who may use Auto
    voice?: boolean; // asked in voice mode: the answer starts with a few sentences made to be read aloud
  },
  onEvent: (ev: AgentEvent) => void,
  signal?: AbortSignal,
) {
  const res = await fetch(`${API_URL}/api/chat`, {
    method: "POST",
    headers: { "content-type": "application/json", ...authHeaders() },
    body: JSON.stringify(body),
    signal,
  });
  keepFreshToken(res);
  handleUnauthorized(res);
  if (!res.ok || !res.body) {
    let detail = `The server did not respond (${res.status})`;
    try {
      const said = (await res.json()).detail;
      if (typeof said === "string") detail = said;
    } catch {}
    throw new Error(detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const line = chunk.split("\n").find((l) => l.startsWith("data: "));
      if (line) onEvent(JSON.parse(line.slice(6)) as AgentEvent);
    }
  }
}

// ---- formatting ---------------------------------------------------------------

export function inr(v: number, digits = 2) {
  if (v === 0) return "₹0";
  if (Math.abs(v) < 1) return `₹${v.toFixed(Math.max(digits, 3))}`;
  return `₹${v.toLocaleString("en-IN", { maximumFractionDigits: digits })}`;
}

export function compact(n: number) {
  return n.toLocaleString("en-IN", { notation: "compact", maximumFractionDigits: 1 });
}

export function timeAgo(ts: number) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} days ago`;
}

export const PROVIDER_COLOR: Record<Provider, string> = {
  anthropic: "var(--p-anthropic)",
  openai: "var(--p-openai)",
  xai: "var(--p-xai)",
  gemini: "var(--p-gemini)",
  groq: "var(--p-groq)",
  openrouter: "var(--p-openrouter)",
  zai: "var(--p-zai)",
  demo: "var(--p-demo)",
};

export const PROVIDER_NAME: Record<Provider, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  xai: "xAI",
  gemini: "Google",
  groq: "Groq",
  openrouter: "OpenRouter",
  zai: "Zhipu",
  demo: "Demo",
};
