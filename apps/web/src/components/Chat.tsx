"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { ArrowUp, BadgeCheck, Copy, Square, SquarePen, Table2, ThumbsDown, ThumbsUp } from "lucide-react";
import { api, post, streamChat, getUserName, API_URL, DEFAULT_BOT, NAME_CHANGED, type AgentEvent, type ModelInfo, type ModelsResponse, type RunSummary } from "@/lib/api";
import { useBots } from "@/lib/useBots";
import { applyEvent, lastSqlResult, newAssistantTurn, pendingApproval, type Turn } from "@/lib/turns";
import { ModelPicker } from "./ModelPicker";
import { Markdown } from "./Markdown";
import { RunSummaryBar, StepList } from "./RunTrace";
import { ApprovalCard } from "./ApprovalCard";
import { BotMark, CONVERSATIONS_CHANGED, Logo, MenuButton } from "./Sidebar";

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
type StoredMessage = { id: string; role: "user" | "assistant"; content: string; meta: { steps?: AgentEvent[]; summary?: RunSummary } };

export function Chat() {
  const params = useSearchParams();
  const router = useRouter();
  const convParam = params.get("c");
  const botParam = params.get("bot");
  const bots = useBots();
  const [convBot, setConvBot] = useState<string | null>(null);
  const botId = convParam ? (convBot ?? DEFAULT_BOT) : (botParam ?? DEFAULT_BOT);
  const bot = bots.find((b) => b.id === botId);

  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [model, setModel] = useState("auto");
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);
  const convId = useRef<string | null>(convParam);
  const ownConv = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const running = turns.some((t) => t.status === "running");

  useEffect(() => {
    api<ModelsResponse>("/api/models").then((r) => setModels(r.models)).catch(() => setOffline(true));
    api<Health>("/api/health").then(setHealth).catch(() => setOffline(true));
    const saved = localStorage.getItem("bsm:model");
    if (saved) setModel(saved);
  }, []);

  // Load a saved chat when the URL points at one we didn't just create.
  useEffect(() => {
    convId.current = convParam;
    if (!convParam) {
      if (!running) setTurns([]);
      return;
    }
    if (ownConv.current === convParam) return;
    api<{ bot: string; messages: StoredMessage[] }>(`/api/conversations/${convParam}`)
      .then(({ bot: b, messages }) => {
        setConvBot(b);
        setTurns(
          messages.map((m) => {
            if (m.role === "user") return { key: m.id, role: "user", text: m.content, status: "done", steps: [] } as Turn;
            let t = newAssistantTurn(m.id);
            for (const ev of m.meta.steps ?? []) t = applyEvent(t, ev);
            return { ...t, text: m.content, status: "done", summary: m.meta.summary, messageId: m.id, thinkingStep: undefined };
          }),
        );
      })
      .catch(() => setTurns([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [convParam]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  const send = useCallback(
    async (text: string) => {
      const message = text.trim();
      if (!message || running) return;
      setInput("");
      const key = crypto.randomUUID();
      setTurns((prev) => [...prev, { key: `u-${key}`, role: "user", text: message, status: "done", steps: [] }, newAssistantTurn(key)]);
      const update = (fn: (t: Turn) => Turn) => setTurns((prev) => prev.map((t) => (t.key === key ? fn(t) : t)));

      abort.current = new AbortController();
      try {
        await streamChat(
          { message, conversation_id: convId.current, model, bot: convId.current ? null : botId, user_name: getUserName() || undefined },
          (ev) => {
            if (ev.type === "conversation") {
              setConvBot(ev.bot);
              if (convId.current !== ev.conversation_id) {
                convId.current = ev.conversation_id;
                ownConv.current = ev.conversation_id;
                router.replace(`/?c=${ev.conversation_id}`, { scroll: false });
              }
              window.dispatchEvent(new Event(CONVERSATIONS_CHANGED));
              return;
            }
            update((t) => applyEvent(t, ev));
          },
          abort.current.signal,
        );
        update((t) => (t.status === "running" ? { ...t, status: t.text ? "done" : "error", text: t.text || "The answer stopped midway." } : t));
      } catch (e) {
        const stopped = e instanceof DOMException && e.name === "AbortError";
        update((t) => ({
          ...t,
          status: stopped ? "done" : "error",
          thinkingStep: undefined,
          text: stopped ? t.text || "You stopped it." : `Could not reach the server: ${e instanceof Error ? e.message : e}`,
        }));
      }
    },
    [model, router, running, botId],
  );

  function pickModel(id: string) {
    setModel(id);
    localStorage.setItem("bsm:model", id);
  }

  const empty = turns.length === 0;

  return (
    <div className="relative isolate flex h-full flex-col">
      {/* Cobalt light rising from the bottom edge; brighter on the empty home screen, pulsing while the AI answers. */}
      <div
        aria-hidden
        className={`bsm-glow pointer-events-none absolute inset-x-0 bottom-0 -z-10 h-[60%] ${empty ? "" : "opacity-60"} ${running ? "is-busy" : ""}`}
      />
      <header className="flex items-center justify-between gap-2 border-b border-line bg-surface/70 px-3 py-2.5 backdrop-blur md:gap-4 md:px-6 md:py-3">
        <div className="flex min-w-0 items-center gap-2 md:gap-3">
          <MenuButton />
          {bot && bot.id !== DEFAULT_BOT && (
            <span className="flex flex-none items-center gap-1.5 text-[13px] font-medium text-ink-2" title={bot.description}>
              <BotMark bot={bot} size={18} />
              {bot.name}
            </span>
          )}
          <h1 className="truncate text-[15px] font-semibold">{empty ? "New chat" : turns[0]?.text}</h1>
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
          <ModelPicker models={models} value={model} onChange={pickModel} />
          {/* Leave this chat for a fresh one, like the pencil button in Claude and Gemini. */}
          {!empty && (
            <Link
              href="/"
              aria-label="New chat"
              title="New chat"
              className="grid size-9 place-items-center rounded-lg text-ink-2 hover:bg-line hover:text-ink"
            >
              <SquarePen size={18} />
            </Link>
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

      {empty ? (
        <div className="flex min-h-0 flex-1 flex-col items-center px-3 pb-3 md:justify-center md:px-6 md:pb-[12vh]">
          {/* Phones: greeting in the middle, input at the bottom (thumb reach). Desktop: both centred. */}
          <div className="flex flex-1 items-center md:flex-none">
            <Greeting />
          </div>
          <div className="w-full max-w-[760px] md:mt-8">
            <Composer
              value={input}
              onChange={setInput}
              onSend={() => send(input)}
              onStop={() => abort.current?.abort()}
              running={running}
              centered
            />
          </div>
        </div>
      ) : (
        <>
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
            <div className="mx-auto max-w-[860px] px-4 pt-5 pb-6 md:px-6 md:pt-8">
              <div className="space-y-7">
                {turns.map((t) => (t.role === "user" ? <UserBubble key={t.key} text={t.text} /> : <AssistantTurn key={t.key} turn={t} question={questionFor(turns, t)} />))}
              </div>
              <div ref={bottom} />
            </div>
          </div>

          <Composer
            value={input}
            onChange={setInput}
            onSend={() => send(input)}
            onStop={() => abort.current?.abort()}
            running={running}
          />
        </>
      )}
    </div>
  );
}

function questionFor(turns: Turn[], t: Turn) {
  const i = turns.indexOf(t);
  return i > 0 ? turns[i - 1].text : "";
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
  return (
    <div className="flex items-center gap-3 px-2 md:gap-3.5">
      <Logo size={34} />
      <h2 className="text-[26px] leading-tight md:text-[34px] font-semibold tracking-[-0.02em] text-ink">
        {greeting(hour)}
        {first ? `, ${first}` : ""}
      </h2>
    </div>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[86%] rounded-2xl md:max-w-[78%] rounded-br-md bg-indigo px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-white">
        {text}
      </p>
    </div>
  );
}

function AssistantTurn({ turn, question }: { turn: Turn; question: string }) {
  const [open, setOpen] = useState<boolean | null>(null); // null = automatic (open while running)
  const approval = pendingApproval(turn);
  const showSteps = open ?? (turn.status === "running" && !approval);

  return (
    <article className="min-w-0">
      <RunSummaryBar turn={turn} open={showSteps} onToggle={() => setOpen(!showSteps)} />
      {showSteps && <StepList turn={turn} />}
      {approval && <ApprovalCard key={approval.approval_id} approval={approval} />}
      {turn.text && (
        <div className={`mt-3 ${turn.status === "error" ? "rounded-lg border border-bad/30 bg-bad-soft px-4 py-3 text-bad" : ""}`}>
          <Markdown text={turn.text} />
        </div>
      )}
      {turn.status === "done" && turn.messageId && <AnswerActions turn={turn} question={question} />}
    </article>
  );
}

function AnswerActions({ turn, question }: { turn: Turn; question: string }) {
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
      {sql && (
        <>
          <button
            className={btn}
            onClick={async () => {
              await post("/api/artifacts", { title: question.slice(0, 90), columns: sql.columns, rows: sql.rows, sql: sql.sql ?? "" });
              setSaved("Table saved");
            }}
          >
            <Table2 size={14} /> Save table
          </button>
          {sql.sql && (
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

function Composer(props: { value: string; onChange: (v: string) => void; onSend: () => void; onStop: () => void; running: boolean; centered?: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null);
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
    <div className={props.centered ? "" : "px-3 pt-2 pb-3 md:px-6 md:pb-5"}>
      <div
        className={`mx-auto flex max-w-[860px] items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 pl-4 focus-within:border-indigo ${
          "shadow-[0_6px_24px_rgba(17,24,39,0.07)]"
        }`}
      >
        <label htmlFor="composer" className="sr-only">
          Ask a question
        </label>
        <textarea
          id="composer"
          ref={ref}
          rows={1}
          value={props.value}
          onChange={(e) => props.onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              props.onSend();
            }
          }}
          placeholder="Ask anything…"
          className={`max-h-[200px] min-h-[40px] flex-1 resize-none bg-transparent py-2 text-[16px] outline-none placeholder:text-ink-3 md:text-[15px] ${props.centered ? "md:min-h-[64px]" : ""}`}
        />
        {props.running ? (
          <button onClick={props.onStop} aria-label="Stop" className="grid size-10 place-items-center rounded-xl bg-ink text-paper hover:bg-ink-2">
            <Square size={14} fill="currentColor" />
          </button>
        ) : (
          <button
            onClick={props.onSend}
            disabled={!props.value.trim()}
            aria-label="Send"
            className="grid size-10 place-items-center rounded-xl bg-indigo text-white hover:bg-indigo-deep disabled:bg-line-strong"
          >
            <ArrowUp size={18} />
          </button>
        )}
      </div>
      <p className={`mx-auto mt-2 max-w-[860px] text-[12px] text-ink-3 ${props.centered ? "text-center" : ""}`}>
        BSM AI can make mistakes. It asks for your approval before sending or writing anything.
      </p>
    </div>
  );
}
