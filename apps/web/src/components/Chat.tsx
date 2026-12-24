"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { can, useMe } from "@/lib/access";
import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import Link from "next/link";
import {
  ArrowUp,
  AudioLines,
  BadgeCheck,
  BookmarkCheck,
  BookOpen,
  Copy,
  FileDown,
  FileSpreadsheet,
  FileText,
  IndianRupee,
  Presentation,
  ListChecks,
  ShoppingCart,
  Square,
  SquarePen,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import { api, del, post, streamChat, downloadFile, uploadChatFile, getUserName, API_URL, DEFAULT_BOT, NAME_CHANGED, type AgentEvent, type AgentFile, type AttachedSheet, type ChatFile, type ModelInfo, type ModelsResponse, type RunSummary } from "@/lib/api";
import { useBots } from "@/lib/useBots";
import { ACCEPT, fileProblem, holdFiles, isPhoto, jpgName, kindOf, MAX_FILES, pastedFiles, type AddedFile } from "@/lib/chatFiles";
import { follows } from "@/lib/follow";
import { readyPhoto } from "@/lib/photo";
import { applyEvent, autoDone, endTurn, lastSqlResult, newAssistantTurn, pendingApproval, STOPPED, turnTitle, type Turn } from "@/lib/turns";
import { modeNote, modeToSend, PERMISSION_KEY, type PermissionMode } from "@/lib/permission";
import { remembered, type MemoryLine } from "@/lib/memory";
import { FileChips, SentFiles } from "./ChatFiles";
import { ModelPicker } from "./ModelPicker";
import { Markdown } from "./Markdown";
import { RunSummaryBar, StepList } from "./RunTrace";
import { ApprovalCard } from "./ApprovalCard";
import { OpenInSheets, ReportCard, SheetCards } from "./ReportCard";
import { SheetUndo } from "./SheetChanges";
import { MAX_SHEETS, SheetChips, SheetPicker } from "./SheetPicker";
import { MicButton, SpeakButton } from "./Voice";
import { VoiceMode } from "./VoiceMode";
import { BotMark, CONVERSATIONS_CHANGED, Logo, MenuButton } from "./Sidebar";
import { listenForPanelTab, panelTab, usePanel } from "@/lib/panel";
import { onDesktopVoice } from "@/lib/desktop";

function subscribeName(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(NAME_CHANGED, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(NAME_CHANGED, onChange);
  };
}

function greeting(hour: number) {
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

type Health = { demo_mode: boolean; auth_required: boolean };
type StoredMessage = { id: string; role: "user" | "assistant"; content: string; meta: { steps?: AgentEvent[]; summary?: RunSummary; files?: ChatFile[]; stopped?: boolean } };

/** The chat as the small voice panel (components/Talk.tsx), which says whether it is talking or typing. */
type Corner = { voice: boolean; onVoice: (on: boolean) => void; onClose: () => void };

/** The chat page; with `bot`, a chat with that one bot inside another page (Ask FMS): the URL stays as it is.
 * With `corner` too it is the small voice panel: no page around it, and the voice line above the question box.
 * `first`: a question the person typed elsewhere on the page; it is sent once, and `onFirst` says so. */
export function Chat({ bot: fixedBot, corner, first, onFirst }: { bot?: string; corner?: Corner; first?: string; onFirst?: () => void } = {}) {
  const params = useSearchParams();
  const router = useRouter();
  const embedded = Boolean(fixedBot);
  const convParam = embedded ? null : params.get("c");
  const botParam = params.get("bot");
  const bots = useBots();
  const [convBot, setConvBot] = useState<string | null>(null);
  const botId = fixedBot ?? (convParam ? (convBot ?? DEFAULT_BOT) : (botParam ?? DEFAULT_BOT));
  const bot = bots.find((b) => b.id === botId);

  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [model, setModel] = useState("auto");
  // Permission mode: the choice is kept in this browser; Auto is used only while an admin allows it (the server checks).
  const autoAllowed = can(useMe(), "auto_mode");
  const [savedMode, setSavedMode] = useState<string | null>(null);
  const mode = modeToSend(savedMode, autoAllowed);
  const panel = usePanel();
  useEffect(() => {
    if (panel) listenForPanelTab(); // the Chrome side panel then tells us which tab is open beside it
  }, [panel]);
  const [health, setHealth] = useState<Health | null>(null);
  // Sheets attached with the + button; they belong to the chat and go with every question.
  const [sheets, setSheets] = useState<AttachedSheet[]>([]);
  // Photos and files for the next question only.
  const [files, setFiles] = useState<AddedFile[]>([]);
  const uploads = useRef(new Map<string, AbortController>());
  const [dropping, setDropping] = useState(false);
  const [offline, setOffline] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const isCorner = Boolean(corner);
  useEffect(() => (isCorner ? undefined : onDesktopVoice(() => setVoiceOpen(true))), [isCorner]); // "Hey BSM" in the desktop app
  const convId = useRef<string | null>(convParam);
  const ownConv = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const place = useRef({ follow: true, top: 0, height: 0 }); // where the page is, and whether it moves with the text
  const running = turns.some((t) => t.status === "running");

  useEffect(() => {
    api<ModelsResponse>("/api/models").then((r) => setModels(r.models)).catch(() => setOffline(true));
    api<Health>("/api/health").then(setHealth).catch(() => setOffline(true));
    const saved = localStorage.getItem("bsm:model");
    if (saved) setModel(saved);
    setSavedMode(localStorage.getItem(PERMISSION_KEY));
  }, []);

  // Load a saved chat when the URL points at one we didn't just create.
  useEffect(() => {
    convId.current = convParam;
    if (!convParam) {
      if (!running) {
        setTurns([]);
        setSheets([]);
        setFiles([]);
      }
      return;
    }
    if (ownConv.current === convParam) return;
    api<{ bot: string; messages: StoredMessage[]; sheets?: AttachedSheet[] }>(`/api/conversations/${convParam}`)
      .then(({ bot: b, messages, sheets: attached }) => {
        setConvBot(b);
        setSheets(attached ?? []);
        setFiles([]);
        place.current.follow = true;
        setTurns(
          messages.map((m) => {
            if (m.role === "user") return { key: m.id, role: "user", text: m.content, attached: m.meta.files, status: "done", steps: [] } as Turn;
            let t = newAssistantTurn(m.id);
            for (const ev of m.meta.steps ?? []) t = applyEvent(t, ev);
            return { ...t, text: m.content, note: m.meta.stopped ? STOPPED : undefined, status: "done", summary: m.meta.summary, messageId: m.id, thinkingStep: undefined };
          }),
        );
      })
      .catch(() => setTurns([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [convParam]);

  useEffect(() => {
    const el = scroller.current;
    if (el && place.current.follow) el.scrollTop = el.scrollHeight;
  }, [turns]);

  /** Checks each file, makes photos smaller and hands them to the server; the question box shows how far they are. */
  function addFiles(list: File[]) {
    const added: { entry: AddedFile; file: File }[] = [];
    for (const file of list) {
      const count = files.length + added.length;
      const error = fileProblem(file, count) ?? undefined;
      added.push({ entry: { key: crypto.randomUUID(), name: file.name, kind: kindOf(file), state: error ? "failed" : "adding", error }, file });
      if (count >= MAX_FILES) break; // say it once, not for every file too many
    }
    setFiles((prev) => [...prev, ...added.map((a) => a.entry)]);
    for (const { entry, file } of added) if (entry.state === "adding") void upload(entry.key, file);
  }

  async function upload(key: string, file: File) {
    const change = (c: Partial<AddedFile>) => setFiles((prev) => prev.map((f) => (f.key === key ? { ...f, ...c } : f)));
    const control = new AbortController();
    uploads.current.set(key, control);
    try {
      let body: Blob = file;
      let name = file.name;
      let thumb = "";
      if (isPhoto(file)) {
        const ready = await readyPhoto(file).catch(() => null);
        if (!ready) throw new Error("This photo can't be opened. Try another one, or a JPG.");
        body = ready.photo;
        thumb = ready.thumb;
        name = jpgName(file.name);
        change({ thumb });
      }
      const saved = await uploadChatFile(body, name, thumb, control.signal);
      change({ state: "ready", id: saved.id, name: saved.name });
    } catch (e) {
      const text = e instanceof TypeError ? "Could not reach the server. Remove it and add it again." : e instanceof Error ? e.message : String(e);
      if (!control.signal.aborted) change({ state: "failed", error: text });
    } finally {
      uploads.current.delete(key);
    }
  }

  function removeFile(f: AddedFile) {
    uploads.current.get(f.key)?.abort();
    setFiles((prev) => prev.filter((x) => x.key !== f.key));
    if (f.id) del(`/api/chat-files/${f.id}`).catch(() => {}); // the server also forgets files that were never sent
  }

  const hold = holdFiles(files, model, models);

  const send = useCallback(
    // `onTurn` comes from voice mode: it follows the answer while it is being made (tools, approval cards).
    async (text: string, onTurn?: (t: Turn) => void): Promise<Turn | null> => {
      const message = text.trim();
      const sent = files.filter((f) => f.state === "ready");
      if ((!message && sent.length === 0) || running || hold.hold) return null;
      setInput("");
      setFiles([]);
      place.current.follow = true;
      const key = crypto.randomUUID();
      const attached = sent.map((f) => ({ id: f.id ?? "", name: f.name, kind: f.kind, thumb: f.thumb }));
      setTurns((prev) => [
        ...prev,
        { key: `u-${key}`, role: "user", text: message, attached, status: "done", steps: [] },
        newAssistantTurn(key),
      ]);
      // No answer came: the files go back into the box, so asking again does not mean adding them again.
      const putBack = () => setFiles((prev) => (prev.length ? prev : sent));
      // `latest` mirrors this answer so the caller (voice mode) gets the finished turn back.
      let latest = newAssistantTurn(key);
      const update = (fn: (t: Turn) => Turn) => {
        latest = fn(latest);
        onTurn?.(latest);
        setTurns((prev) => prev.map((t) => (t.key === key ? fn(t) : t)));
      };

      abort.current = new AbortController();
      try {
        await streamChat(
          { message, files: sent.length ? attached.map((f) => f.id) : undefined, conversation_id: convId.current, model, bot: convId.current ? null : botId, user_name: getUserName() || undefined, sheets,
            tab: panelTab() ?? undefined, permission: mode, voice: Boolean(onTurn) },
          (ev) => {
            if (ev.type === "conversation") {
              setConvBot(ev.bot);
              if (convId.current !== ev.conversation_id) {
                convId.current = ev.conversation_id;
                ownConv.current = ev.conversation_id;
                if (!embedded) router.replace(`/?c=${ev.conversation_id}`, { scroll: false });
              }
              window.dispatchEvent(new Event(CONVERSATIONS_CHANGED));
              return;
            }
            if (ev.type === "approval_required") place.current.follow = true; // a card must not wait unseen below
            if (ev.type === "error") putBack();
            update((t) => applyEvent(t, ev));
          },
          abort.current.signal,
        );
        update((t) => endTurn(t, "broken"));
      } catch (e) {
        const stopped = e instanceof DOMException && e.name === "AbortError";
        const problem = e instanceof Error ? e.message : String(e);
        if (!stopped && !latest.draft && !latest.text) putBack();
        update((t) => endTurn(t, stopped ? "stopped" : "broken", e instanceof TypeError ? `Could not reach the server: ${problem}` : problem));
      }
      return latest;
    },
    [model, router, running, botId, sheets, mode, embedded, files, hold.hold],
  );

  const firstSent = useRef(false);
  useEffect(() => {
    if (!first || firstSent.current || (models.length === 0 && !offline)) return; // the saved model and mode are known by then
    firstSent.current = true;
    void send(first);
    onFirst?.();
  }, [first, models, offline, send, onFirst]);

  const attach = {
    sheets,
    onAdd: (s: AttachedSheet) => setSheets((prev) => (prev.some((x) => x.id === s.id) || prev.length >= MAX_SHEETS ? prev : [...prev, s])),
    onRemove: (id: string) => setSheets((prev) => prev.filter((x) => x.id !== id)),
  };

  const permission = autoAllowed
    ? {
        mode,
        onChange: (m: PermissionMode) => {
          setSavedMode(m);
          localStorage.setItem(PERMISSION_KEY, m);
        },
      }
    : undefined;

  function pickModel(id: string) {
    setModel(id);
    localStorage.setItem("bsm:model", id);
  }

  const empty = turns.length === 0;

  function startOver() {
    abort.current?.abort();
    convId.current = null;
    ownConv.current = null;
    setTurns([]);
    setSheets([]);
    setFiles([]);
    setInput("");
  }
  const toAdd = { items: files, ...hold, onAdd: addFiles, onRemove: removeFile, dropping };
  const starters = embedded
    ? bot && bot.starters.length > 0 && <BotStarters questions={bot.starters} onPick={(q) => send(q)} />
    : <Starters onPick={(q) => send(q)} />;

  return (
    <div
      className={`relative isolate flex flex-col ${corner ? "h-full bg-paper" : embedded ? "h-[calc(100dvh-16rem)] min-h-[480px] overflow-hidden rounded-xl border border-line bg-paper" : "h-full"}`}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        e.preventDefault(); // without this the browser opens the file in place of the chat
        setDropping(true);
      }}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setDropping(false)}
      onDrop={(e) => {
        setDropping(false);
        if (e.dataTransfer.files.length === 0) return;
        e.preventDefault();
        addFiles(Array.from(e.dataTransfer.files));
      }}
    >
      {voiceOpen && <VoiceMode ask={send} onClose={() => setVoiceOpen(false)} />}
      <header className={`flex items-center justify-between gap-2 border-b border-line bg-surface ${corner ? "py-1.5 pr-2 pl-4" : "px-3 py-2.5 md:gap-4 md:px-6 md:py-3"}`}>
        <div className="flex min-w-0 items-center gap-2 md:gap-3">
          {!panel && !embedded && <MenuButton />}
          {bot && bot.id !== DEFAULT_BOT && (
            <span className="flex flex-none items-center gap-1.5 text-[13px] font-medium text-ink-2" title={bot.description}>
              <BotMark bot={bot} size={18} />
              {bot.name}
            </span>
          )}
          <h1 className="truncate text-[15px] font-semibold">{corner ? "Ask BSM AI" : empty ? "New chat" : turnTitle(turns[0])}</h1>
          {health?.demo_mode && (
            <span
              className="hidden flex-none rounded-full bg-attn-soft px-2.5 py-0.5 text-[12px] font-medium text-attn sm:inline"
              title="No API key set. Scripted answers on sample data."
            >
              Demo mode
            </span>
          )}
        </div>
        <div className="flex flex-none items-center gap-1 md:gap-2">
          {!corner && <ModelPicker models={models} value={model} onChange={pickModel} />}
          {/* Leave this chat for a fresh one, like the pencil button in Claude and Gemini. */}
          {!empty && embedded && (
            <button
              onClick={startOver}
              aria-label="New chat"
              title="New chat"
              className="grid size-9 place-items-center rounded-lg text-ink-2 hover:bg-line hover:text-ink"
            >
              <SquarePen size={18} />
            </button>
          )}
          {!empty && !embedded && (
            <Link
              href="/"
              aria-label="New chat"
              title="New chat"
              className="grid size-9 place-items-center rounded-lg text-ink-2 hover:bg-line hover:text-ink"
            >
              <SquarePen size={18} />
            </Link>
          )}
          {corner && (
            <button
              onClick={corner.onClose}
              aria-label="Close"
              title="Close (Esc)"
              className="grid size-9 place-items-center rounded-lg text-ink-2 hover:bg-line hover:text-ink"
            >
              <X size={18} />
            </button>
          )}
        </div>
      </header>

      {offline && (
        <p className="mx-auto mt-4 w-[calc(100%-2rem)] max-w-[760px] rounded-lg md:mt-6 border border-bad/30 bg-bad-soft px-4 py-3 text-[14px] text-bad">
          {API_URL.includes("localhost")
            ? "Could not connect to the API at http://localhost:8000. Start the server in apps/api, then refresh."
            : "Could not connect to the server. It sleeps when idle and takes about a minute to wake up. Refresh the page in a moment."}
        </p>
      )}

      {empty && corner ? (
        <CornerGreeting />
      ) : empty ? (
        <div className="flex min-h-0 flex-1 flex-col items-center px-3 pb-3 md:justify-center md:px-6 md:pb-[12vh]">
          {/* Phones: greeting in the middle, input at the bottom (thumb reach). Desktop: both centred. */}
          <div className="flex flex-1 items-center md:flex-none">
            {embedded && bot ? <BotGreeting name={bot.name} description={bot.description} /> : <Greeting />}
          </div>
          <div className="bsm-fade-up w-full max-w-[760px] md:mt-9" style={{ animationDelay: "380ms" }}>
            <Composer
              value={input}
              onChange={setInput}
              onSend={() => send(input)}
              onStop={() => abort.current?.abort()}
              running={running}
              files={toAdd}
              attach={attach}
              permission={permission}
              mode={mode}
              onVoice={() => setVoiceOpen(true)}
              centered
              starters={starters || undefined}
            />
          </div>
        </div>
      ) : (
        <>
          <div
            ref={scroller}
            onScroll={(e) => {
              const { scrollTop: top, scrollHeight: height, clientHeight: view } = e.currentTarget;
              place.current = { follow: follows(place.current.follow, { top, height, view }, place.current), top, height };
            }}
            className="scroll-thin min-h-0 flex-1 overflow-y-auto"
          >
            <div className={`mx-auto max-w-[860px] px-4 pt-5 pb-6 ${corner ? "" : "md:px-6 md:pt-8"}`}>
              <div className={corner ? "space-y-5" : "space-y-7"}>
                {turns.map((t) => (t.role === "user" ? <UserBubble key={t.key} turn={t} /> : <AssistantTurn key={t.key} turn={t} question={questionFor(turns, t)} />))}
              </div>
            </div>
          </div>

          {!corner && (
            <Composer
              value={input}
              onChange={setInput}
              onSend={() => send(input)}
              onStop={() => abort.current?.abort()}
              running={running}
              files={toAdd}
              attach={attach}
              permission={permission}
              mode={mode}
              onVoice={() => setVoiceOpen(true)}
            />
          )}
        </>
      )}
      {/* Speak and the answer is spoken; type and it is written: the first letter ends the listening. */}
      {corner && (
        <>
          {corner.voice && <VoiceMode strip ask={send} onClose={corner.onClose} onType={() => corner.onVoice(false)} />}
          <Composer
            value={input}
            onChange={(v) => {
              setInput(v);
              if (v.trim()) corner.onVoice(false);
            }}
            onSend={() => {
              corner.onVoice(false);
              void send(input);
            }}
            onStop={() => {
              corner.onVoice(false);
              abort.current?.abort();
            }}
            running={running}
            files={toAdd}
            attach={attach}
            permission={permission}
            mode={mode}
            onVoice={() => corner.onVoice(true)}
            small
            listening={corner.voice}
          />
        </>
      )}
    </div>
  );
}

function questionFor(turns: Turn[], t: Turn) {
  const i = turns.indexOf(t);
  return i > 0 ? turnTitle(turns[i - 1]) : "";
}

/** Claude-style home: a greeting with the name typed at login, nothing else to read. */
function Greeting() {
  const name = useSyncExternalStore(subscribeName, getUserName, () => "");
  const hour = useSyncExternalStore(
    () => () => {},
    () => new Date().getHours(),
    () => 9,
  );
  const first = name.split(" ")[0];
  const text = `${greeting(hour)}${first ? `, ${first}` : ""}`;
  const words = text.split(" ");
  return (
    <div className="flex items-center gap-3 px-2 md:gap-4">
      <span className="bsm-halo relative isolate grid place-items-center">
        <Logo size={38} draw />
      </span>
      {/* Each word rises out of a soft blur, one after another. Keyed on the text so a name change replays it. */}
      <h2 key={text} aria-label={text} className="font-serif text-[28px] leading-tight font-medium tracking-[-0.015em] text-ink md:text-[38px]">
        {words.map((w, i) => (
          <span key={i} aria-hidden className="bsm-word" style={{ animationDelay: `${140 + i * 90}ms` }}>
            {w}
            {i < words.length - 1 ? " " : ""}
          </span>
        ))}
      </h2>
    </div>
  );
}

/** Questions the demo can answer on sample data, one tap each. */
const STARTERS: { icon: typeof IndianRupee; label: string; question: string }[] = [
  { icon: IndianRupee, label: "Overdue payments", question: "Which parties have payments overdue by more than 90 days?" },
  { icon: ListChecks, label: "Pending FMS tasks", question: "Show pending FMS tasks by doer" },
  { icon: ShoppingCart, label: "PO pricing", question: "How were purchase orders priced: quotation, rate-list or direct PO?" },
  { icon: BookOpen, label: "Dispatch policy", question: "What is our dispatch policy?" },
];

function Starters({ onPick }: { onPick: (q: string) => void }) {
  return (
    <div className="scroll-none -mx-3 flex gap-2 overflow-x-auto px-3 pb-2.5 md:mx-0 md:flex-wrap md:justify-center md:overflow-visible md:px-0 md:pt-4 md:pb-0">
      {STARTERS.map((s, i) => (
        <button
          key={s.label}
          onClick={() => onPick(s.question)}
          className="bsm-fade-up group flex flex-none items-center gap-2 rounded-full border border-line-strong bg-surface px-3.5 py-2 text-[13.5px] text-ink-2 transition duration-200 hover:border-accent hover:text-ink"
          style={{ animationDelay: `${560 + i * 70}ms` }}
        >
          <s.icon size={15} className="text-ink-3 transition-colors group-hover:text-accent" />
          {s.label}
        </button>
      ))}
    </div>
  );
}

function BotStarters({ questions, onPick }: { questions: string[]; onPick: (q: string) => void }) {
  return (
    <div className="scroll-none -mx-3 flex gap-2 overflow-x-auto px-3 pb-2.5 md:mx-0 md:flex-wrap md:justify-center md:overflow-visible md:px-0 md:pt-4 md:pb-0">
      {questions.map((q) => (
        <button
          key={q}
          onClick={() => onPick(q)}
          className="flex flex-none items-center rounded-full border border-line-strong bg-surface px-3.5 py-2 text-[13.5px] text-ink-2 transition duration-200 hover:border-accent hover:text-ink"
        >
          {q}
        </button>
      ))}
    </div>
  );
}

/** The small voice panel before the first question. */
function CornerGreeting() {
  const fms = can(useMe(), "fms");
  return (
    <div className="flex min-h-0 flex-1 flex-col justify-center gap-2 px-6 text-center">
      <p className="font-serif text-[22px] leading-tight font-medium text-ink">What do you want to know?</p>
      <p className="text-[14px] leading-relaxed text-ink-2">
        Say it or type it, in Hindi or English.
        {fms && <> For one FMS, say its name: “Who is weak in the dispatch FMS?”</>}
      </p>
    </div>
  );
}

/** What an embedded chat says before the first question: which bot this is and what it knows. */
function BotGreeting({ name, description }: { name: string; description: string }) {
  return (
    <div className="px-2 text-center">
      <h2 className="font-serif text-[24px] leading-tight font-medium text-ink md:text-[30px]">{name}</h2>
      <p className="mx-auto mt-2 max-w-[56ch] text-[14px] text-ink-3">{description}</p>
    </div>
  );
}

function UserBubble({ turn }: { turn: Turn }) {
  return (
    <div className="flex flex-col items-end gap-1.5">
      {turn.attached && turn.attached.length > 0 && <SentFiles files={turn.attached} />}
      {turn.text && (
        <p className="max-w-[86%] rounded-2xl md:max-w-[78%] rounded-br-md border border-line bg-surface px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-ink">
          {turn.text}
        </p>
      )}
    </div>
  );
}

function AssistantTurn({ turn, question }: { turn: Turn; question: string }) {
  const [open, setOpen] = useState<boolean | null>(null); // null = automatic (open while running)
  const approval = pendingApproval(turn);
  // Steps stay open while waiting for approval, so the person sees what led to the card.
  const showSteps = open ?? turn.status === "running";
  const text = turn.text || turn.draft; // the draft is the same answer while it is being written

  return (
    <article className="min-w-0">
      <RunSummaryBar turn={turn} open={showSteps} onToggle={() => setOpen(!showSteps)} />
      {showSteps && <StepList turn={turn} />}
      {approval && <ApprovalCard key={approval.approval_id} approval={approval} />}
      {turn.screen && <ScreenView screen={turn.screen} live={turn.status === "running"} />}
      {text && (
        <div className={`mt-3 ${turn.status === "error" ? "rounded-lg border border-bad/30 bg-bad-soft px-4 py-3 text-bad" : ""}`}>
          <Markdown text={text} />
        </div>
      )}
      {turn.note && <p className="mt-2 text-[13px] text-ink-3">{turn.note}</p>}
      <AutoDone turn={turn} />
      <Remembered turn={turn} />
      {turn.files && turn.files.length > 0 && <FileButtons files={turn.files} />}
      <SheetCards turn={turn} />
      {turn.status === "done" && <ReportCard turn={turn} question={question} />}
      <SheetUndo turn={turn} />
      {turn.status === "done" && turn.messageId && <AnswerActions turn={turn} question={question} />}
    </article>
  );
}

/** Lines the AI saved to the person's own memory in this answer; Forget takes one out again. */
function Remembered({ turn }: { turn: Turn }) {
  const lines = remembered(turn);
  if (!lines.length) return null;
  return (
    <ul aria-label="Remembered" className="mt-3 space-y-1.5">
      {lines.map((m) => (
        <RememberedLine key={m.id} line={m} />
      ))}
    </ul>
  );
}

function RememberedLine({ line }: { line: MemoryLine }) {
  const [state, setState] = useState<"kept" | "busy" | "gone" | "error">("kept");
  async function forget() {
    setState("busy");
    try {
      await del(`/api/my-memory/${line.id}`);
      setState("gone");
    } catch {
      setState("error");
    }
  }
  return (
    <li className="flex items-start gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-[13px] text-ink">
      <BookmarkCheck size={15} className="mt-0.5 flex-none text-accent" />
      <span className={`min-w-0 flex-1 ${state === "gone" ? "text-ink-3 line-through" : ""}`}>
        <span className="font-medium text-ink-2">Remembered:</span> {line.text}
      </span>
      {state === "gone" ? (
        <span className="flex-none text-ink-3">Forgotten.</span>
      ) : (
        <button
          type="button"
          onClick={forget}
          disabled={state === "busy"}
          className="flex-none rounded px-1.5 text-accent hover:underline disabled:opacity-50"
        >
          {state === "error" ? "Could not forget. Try again" : "Forget"}
        </button>
      )}
    </li>
  );
}

/** Writes that ran without a card because Permission mode is Auto, so the person still sees what changed. */
function AutoDone({ turn }: { turn: Turn }) {
  const done = autoDone(turn);
  if (!done.length) return null;
  return (
    <ul aria-label="Done in Auto mode" className="mt-3 space-y-1.5">
      {done.map((s, i) => (
        <li
          key={i}
          className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-[13px] text-ink ${
            s.state === "failed" ? "border-bad/30 bg-bad-soft" : s.state === "done" ? "border-ok/25 bg-ok-soft" : "border-line bg-surface"
          }`}
        >
          <BadgeCheck size={15} className={`mt-0.5 flex-none ${s.state === "failed" ? "text-bad" : s.state === "done" ? "text-ok" : "text-ink-3"}`} />
          <span>
            <span className={`font-medium ${s.state === "failed" ? "text-bad" : s.state === "done" ? "text-ok" : "text-ink-2"}`}>
              {s.state === "failed" ? "Auto, not done:" : s.state === "done" ? "Auto done:" : "Auto, running:"}
            </span>{" "}
            {s.summary}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** The office PC's latest screenshot while BSM AI uses its screen; Stop (in the composer) ends it. */
function ScreenView({ screen, live }: { screen: { image: string; pc: string }; live: boolean }) {
  return (
    <figure className="mt-3 max-w-[420px] overflow-hidden rounded-xl border border-line bg-surface">
      {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL, nothing for next/image to optimise */}
      <img src={screen.image} alt={`Screen of ${screen.pc || "the office PC"}`} className="block w-full" />
      <figcaption className="flex items-center gap-2 px-3 py-2 text-[12.5px] text-ink-3">
        {live && <span className="size-2 flex-none animate-pulse rounded-full bg-bad" aria-hidden />}
        {live
          ? `BSM AI is using ${screen.pc || "the office PC"}. Press Stop to end it; moving the mouse there also stops it.`
          : `Last screen of ${screen.pc || "the office PC"}.`}
      </figcaption>
    </figure>
  );
}

function fileIcon(name: string) {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (["xlsx", "xls", "csv"].includes(ext)) return FileSpreadsheet;
  if (["pptx", "ppt"].includes(ext)) return Presentation;
  if (["docx", "doc", "pdf", "txt", "md"].includes(ext)) return FileText;
  return FileDown;
}

/** Files the agent made in this answer; each button downloads one. */
function FileButtons({ files }: { files: AgentFile[] }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function get(f: AgentFile) {
    setBusy(f.file_id);
    setError(null);
    try {
      await downloadFile(f.file_id, f.name);
    } catch (e) {
      setError(`Could not download ${f.name}: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mt-3">
      <div className="flex flex-wrap gap-2">
        {files.map((f) => {
          const Icon = fileIcon(f.name);
          return (
            <span key={f.file_id} className="inline-flex max-w-full flex-wrap items-start gap-2">
            <button
              onClick={() => get(f)}
              disabled={busy === f.file_id}
              className="flex max-w-full items-center gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-left text-[13.5px] text-ink hover:border-accent hover:bg-paper disabled:opacity-60"
            >
              <Icon size={16} className="flex-none text-accent" />
              <span className="truncate">{f.name}</span>
              <span className="flex-none text-[12px] text-ink-3">{busy === f.file_id ? "Downloading…" : "Download"}</span>
            </button>
            <OpenInSheets file={f} />
            </span>
          );
        })}
      </div>
      {error && <p className="mt-1.5 text-[12.5px] text-bad">{error}</p>}
    </div>
  );
}

function AnswerActions({ turn, question }: { turn: Turn; question: string }) {
  const remember = can(useMe(), "memory", "edit");
  const [rated, setRated] = useState<number | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const sql = lastSqlResult(turn);

  async function rate(r: number) {
    setRated(r);
    await post(`/api/messages/${turn.messageId}/feedback`, { rating: r }).catch(() => setRated(null));
  }

  const btn = "flex items-center gap-1.5 rounded-md px-2 py-1 text-[12.5px] text-ink-3 hover:bg-paper hover:text-ink";
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1">
      <button className={btn} aria-label="Good answer" aria-pressed={rated === 1} onClick={() => rate(1)}>
        <ThumbsUp size={14} className={rated === 1 ? "text-ok" : ""} />
      </button>
      <button className={btn} aria-label="Bad answer" aria-pressed={rated === -1} onClick={() => rate(-1)}>
        <ThumbsDown size={14} className={rated === -1 ? "text-bad" : ""} />
      </button>
      <button className={btn} onClick={() => navigator.clipboard.writeText(turn.text)}>
        <Copy size={14} /> Copy
      </button>
      <SpeakButton text={turn.text} className={btn} />
      {sql && (
        <>
          {remember && sql.sql && (
            <button
              className={btn}
              onClick={async () => {
                await post("/api/verified-queries", { question, sql: sql.sql });
                setSaved("Added to verified queries");
              }}
            >
              <BadgeCheck size={14} /> Correct query, remember it
            </button>
          )}
        </>
      )}
      {saved && <span className="text-[12.5px] text-ok">{saved}</span>}
      {rated === -1 && <span className="text-[12.5px] text-ink-3">Noted. This question goes to the review list.</span>}
    </div>
  );
}

function Composer(props: {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  onStop: () => void;
  running: boolean;
  files: { items: AddedFile[]; hold: boolean; note: string; onAdd: (f: File[]) => void; onRemove: (f: AddedFile) => void; dropping: boolean };
  attach: { sheets: AttachedSheet[]; onAdd: (s: AttachedSheet) => void; onRemove: (id: string) => void };
  permission?: { mode: PermissionMode; onChange: (mode: PermissionMode) => void };
  mode: PermissionMode;
  onVoice: () => void;
  centered?: boolean;
  small?: boolean; // in the voice panel
  listening?: boolean; // the voice line above has the microphone: no microphone buttons here
  starters?: ReactNode;
}) {
  const id = useId(); // the voice panel can be open beside the chat page's own box
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [voiceError, setVoiceError] = useState("");
  const { files } = props;

  function pickFiles() {
    const el = fileInput.current;
    if (!el) return;
    el.accept = window.bsmPhone ? "" : ACCEPT; // the Android app's file window can't work with a list of kinds
    el.click();
  }
  // Focus the home input on desktop only: on a phone it would pop the keyboard over the greeting.
  useEffect(() => {
    if (props.centered && matchMedia("(min-width: 768px)").matches) ref.current?.focus();
  }, [props.centered]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [props.value]);

  return (
    <div className={props.centered ? "flex flex-col" : `px-3 pt-2 pb-3 ${props.small ? "" : "md:px-6 md:pb-5"}`}>
      {/* Phones: starter questions sit above the box, near the thumb. Desktop: below it. */}
      {props.starters && <div className="md:hidden">{props.starters}</div>}
      {/* A 1px frame that turns into a slow-moving silk sheen while the box has focus. */}
      <div className="bsm-sheen mx-auto w-full max-w-[860px] rounded-2xl p-px">
      <div className={`rounded-[15px] bg-surface p-2 ${files.dropping ? "outline-2 outline-dashed outline-accent" : ""}`}>
      {files.dropping && <p className="px-2 pb-1 text-[13px] text-accent">Drop the file to add it to your question.</p>}
      <FileChips files={files.items} onRemove={files.onRemove} />
      {files.note && (
        <p role="status" className="px-2 pb-1 text-[12.5px] text-attn">
          {files.note}
        </p>
      )}
      <SheetChips sheets={props.attach.sheets} onRemove={props.attach.onRemove} />
      {voiceError && (
        <p role="alert" className="px-2 pb-1 text-[12.5px] text-bad">
          {voiceError}
        </p>
      )}
      <div className="flex items-end gap-1.5">
        <SheetPicker selected={props.attach.sheets} onAdd={props.attach.onAdd} onFile={pickFiles} permission={props.permission} />
        <input
          ref={fileInput}
          type="file"
          multiple
          hidden
          aria-label="Add a photo or file"
          onChange={(e) => {
            const picked = Array.from(e.target.files ?? []);
            e.target.value = ""; // so the same file can be picked again
            if (picked.length) files.onAdd(picked);
            ref.current?.focus();
          }}
        />
        <label htmlFor={id} className="sr-only">
          Ask a question
        </label>
        <textarea
          id={id}
          ref={ref}
          rows={1}
          value={props.value}
          onChange={(e) => props.onChange(e.target.value)}
          onPaste={(e) => {
            const pasted = pastedFiles(e.clipboardData);
            if (pasted.length === 0) return;
            e.preventDefault();
            files.onAdd(pasted);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              props.onSend();
            }
          }}
          placeholder={files.items.length ? "Ask about the file…" : props.attach.sheets.length ? "Ask about the attached sheets…" : props.listening ? "Or type here…" : "Ask anything…"}
          className={`max-h-[200px] min-h-[40px] flex-1 resize-none bg-transparent py-2 text-[16px] outline-none placeholder:text-ink-3 md:text-[15px] ${props.centered ? "md:min-h-[64px]" : ""}`}
        />
        {!props.listening && (
          <MicButton
            disabled={props.running}
            onError={setVoiceError}
            onText={(text) => {
              props.onChange(props.value.trim() ? `${props.value.trimEnd()} ${text}` : text);
              ref.current?.focus();
            }}
          />
        )}
        {props.running ? (
          <button onClick={props.onStop} aria-label="Stop" className="grid size-10 place-items-center rounded-xl bg-ink text-paper hover:bg-ink-2">
            <Square size={14} fill="currentColor" />
          </button>
        ) : !props.value.trim() && files.items.length === 0 && !props.listening ? (
          // Empty box: the send button becomes "voice mode" (talk with the AI), like Claude and ChatGPT.
          <button
            onClick={props.onVoice}
            aria-label="Voice mode"
            title="Voice mode: talk instead of typing"
            className="grid size-10 place-items-center rounded-xl bg-accent text-white transition duration-200 hover:bg-accent-deep active:scale-90"
          >
            <AudioLines size={18} />
          </button>
        ) : (
          <button
            onClick={props.onSend}
            disabled={files.hold || (!props.value.trim() && files.items.length === 0)}
            aria-label="Send"
            className="grid size-10 place-items-center rounded-xl bg-accent text-white transition duration-200 hover:bg-accent-deep active:scale-90 disabled:scale-90 disabled:bg-line-strong disabled:shadow-none"
          >
            <ArrowUp size={18} />
          </button>
        )}
      </div>
      </div>
      </div>
      {props.starters && <div className="hidden md:block">{props.starters}</div>}
      <p className={`mx-auto mt-2 max-w-[860px] text-[12px] text-ink-3 ${props.centered ? "text-center" : ""}`}>
        {modeNote(props.mode)}
      </p>
    </div>
  );
}
