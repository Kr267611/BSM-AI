"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowUp, BadgeCheck, Copy, Square, Table2, ThumbsDown, ThumbsUp } from "lucide-react";
import { api, post, streamChat, API_URL, DEFAULT_BOT, type AgentEvent, type Bot, type ModelInfo, type ModelsResponse, type RunSummary } from "@/lib/api";
import { useBots } from "@/lib/useBots";
import { applyEvent, lastSqlResult, newAssistantTurn, pendingApproval, type Turn } from "@/lib/turns";
import { ModelPicker } from "./ModelPicker";
import { Markdown } from "./Markdown";
import { RunSummaryBar, StepList } from "./RunTrace";
import { ApprovalCard } from "./ApprovalCard";
import { BotMark, CONVERSATIONS_CHANGED } from "./Sidebar";

const SUGGESTIONS = [
  "PO lines ko quotation, rate-list aur direct PO routes mein baant ke dikhao",
  "FMS mein kaunse tasks pending hain? Late doers ko WhatsApp reminder bhejo",
  "90 din se zyada outstanding wali parties",
  "Purchase policy mein approval limit kya hai?",
];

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
  const [tables, setTables] = useState<{ table: string; rows: number }[]>([]);
  const convId = useRef<string | null>(convParam);
  const ownConv = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const running = turns.some((t) => t.status === "running");

  useEffect(() => {
    api<ModelsResponse>("/api/models").then((r) => setModels(r.models)).catch(() => setOffline(true));
    api<Health>("/api/health").then(setHealth).catch(() => setOffline(true));
    api<{ tables: { table: string; rows: number }[] }>("/api/warehouse").then((r) => setTables(r.tables)).catch(() => {});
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
          { message, conversation_id: convId.current, model, bot: convId.current ? null : botId },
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
        update((t) => (t.status === "running" ? { ...t, status: t.text ? "done" : "error", text: t.text || "Stream beech mein band ho gaya." } : t));
      } catch (e) {
        const stopped = e instanceof DOMException && e.name === "AbortError";
        update((t) => ({
          ...t,
          status: stopped ? "done" : "error",
          thinkingStep: undefined,
          text: stopped ? t.text || "Aapne rok diya." : `API se baat nahi ho payi: ${e instanceof Error ? e.message : e}`,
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
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between gap-4 border-b border-line bg-surface/70 px-6 py-3 backdrop-blur">
        <div className="flex min-w-0 items-center gap-3">
          {bot && bot.id !== DEFAULT_BOT && (
            <span className="flex flex-none items-center gap-1.5 text-[13px] font-medium text-ink-2" title={bot.description}>
              <BotMark bot={bot} size={18} />
              {bot.name}
            </span>
          )}
          <h1 className="truncate text-[15px] font-semibold">{empty ? "Naya sawaal" : turns[0]?.text}</h1>
          {health?.demo_mode && (
            <span
              className="flex-none rounded-full bg-attn-soft px-2.5 py-0.5 text-[12px] font-medium text-attn"
              title="Koi API key set nahi. Sample data pe scripted jawab."
            >
              Demo mode
            </span>
          )}
        </div>
        <ModelPicker models={models} value={model} onChange={pickModel} />
      </header>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[860px] px-6 pt-8 pb-6">
          {offline && (
            <p className="mb-6 rounded-lg border border-bad/30 bg-bad-soft px-4 py-3 text-[14px] text-bad">
              {API_URL.includes("localhost")
                ? "API (http://localhost:8000) se connect nahi hua. apps/api folder mein server chalu karo, phir page refresh karo."
                : "Server se connect nahi ho paaya. Server kuch der khaali rehne pe so jaata hai aur jaagne mein lagbhag 1 minute lagta hai. Thodi der baad page refresh karo."}
            </p>
          )}
          {empty ? (
            <Welcome tables={tables} onPick={send} bot={bot} />
          ) : (
            <div className="space-y-7">
              {turns.map((t) => (t.role === "user" ? <UserBubble key={t.key} text={t.text} /> : <AssistantTurn key={t.key} turn={t} question={questionFor(turns, t)} />))}
            </div>
          )}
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
    </div>
  );
}

function questionFor(turns: Turn[], t: Turn) {
  const i = turns.indexOf(t);
  return i > 0 ? turns[i - 1].text : "";
}

function Welcome({ tables, onPick, bot }: { tables: { table: string; rows: number }[]; onPick: (q: string) => void; bot?: Bot }) {
  const special = bot && bot.id !== DEFAULT_BOT;
  const starters = bot?.starters.length ? bot.starters : SUGGESTIONS;
  return (
    <div className="pt-[8vh]">
      {special ? (
        <>
          <div className="flex items-center gap-3">
            <BotMark bot={bot} size={40} />
            <h2 className="text-[40px] leading-[1.08] font-semibold tracking-[-0.02em] text-ink">{bot.name}</h2>
          </div>
          <p className="mt-4 max-w-[60ch] text-[16px] leading-relaxed text-ink-2">{bot.description}</p>
        </>
      ) : (
        <>
          <h2 className="max-w-[18ch] text-[40px] leading-[1.08] font-semibold tracking-[-0.02em] text-ink">
            Business ka koi bhi sawaal, seedha data se jawab.
          </h2>
          <p className="mt-4 max-w-[60ch] text-[16px] leading-relaxed text-ink-2">
            ERP, FMS sheets, Google Drive aur company documents se agent khud data nikaalta hai. Har jawab ke saath dikhta hai ki kaunsi
            query chali aur kitna kharcha hua. Kuch bhejna ya likhna ho to pehle aapse poochta hai.
          </p>
        </>
      )}

      <ul className="mt-9 divide-y divide-line border-y border-line">
        {starters.map((s) => (
          <li key={s}>
            <button
              onClick={() => onPick(s)}
              className="group flex w-full items-center justify-between gap-4 py-3.5 text-left text-[15px] text-ink hover:text-indigo"
            >
              {s}
              <ArrowUp size={16} className="flex-none rotate-45 text-ink-3 group-hover:text-indigo" />
            </button>
          </li>
        ))}
      </ul>

      {tables.length > 0 && (
        <p className="mt-6 text-[13px] text-ink-3">
          Warehouse mein abhi:{" "}
          {tables.map((t, i) => (
            <span key={t.table}>
              {i > 0 && ", "}
              {t.table} ({t.rows.toLocaleString("en-IN")})
            </span>
          ))}
        </p>
      )}
    </div>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[78%] rounded-2xl rounded-br-md bg-indigo px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-white">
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
      <button className={btn} aria-label="Sahi jawab" aria-pressed={rated === 1} onClick={() => rate(1)}>
        <ThumbsUp size={14} className={rated === 1 ? "text-ok" : ""} />
      </button>
      <button className={btn} aria-label="Galat jawab" aria-pressed={rated === -1} onClick={() => rate(-1)}>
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
              setSaved("Table save ho gayi");
            }}
          >
            <Table2 size={14} /> Table save karo
          </button>
          {sql.sql && (
            <button
              className={btn}
              onClick={async () => {
                await post("/api/verified-queries", { question, sql: sql.sql });
                setSaved("Query verified list mein judi");
              }}
            >
              <BadgeCheck size={14} /> Sahi query hai, yaad rakho
            </button>
          )}
        </>
      )}
      {saved && <span className="text-[12.5px] text-ok">{saved}</span>}
      {rated === -1 && <span className="text-[12.5px] text-ink-3">Note ho gaya. Ye sawaal eval set mein review ke liye jaayega.</span>}
    </div>
  );
}

function Composer(props: { value: string; onChange: (v: string) => void; onSend: () => void; onStop: () => void; running: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [props.value]);

  return (
    <div className="border-t border-line bg-paper px-6 pt-3 pb-5">
      <div className="mx-auto flex max-w-[860px] items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 pl-4 focus-within:border-indigo">
        <label htmlFor="composer" className="sr-only">
          Sawaal likho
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
          placeholder="Apna sawaal likho: English, Hindi ya Hinglish. Jaise “is mahine kitne PO direct gaye?”"
          className="max-h-[200px] min-h-[40px] flex-1 resize-none bg-transparent py-2 text-[15px] outline-none placeholder:text-ink-3"
        />
        {props.running ? (
          <button onClick={props.onStop} aria-label="Rok do" className="grid size-10 place-items-center rounded-xl bg-ink text-white hover:bg-ink-2">
            <Square size={14} fill="currentColor" />
          </button>
        ) : (
          <button
            onClick={props.onSend}
            disabled={!props.value.trim()}
            aria-label="Bhejo"
            className="grid size-10 place-items-center rounded-xl bg-indigo text-white hover:bg-indigo-deep disabled:bg-line-strong"
          >
            <ArrowUp size={18} />
          </button>
        )}
      </div>
      <p className="mx-auto mt-2 max-w-[860px] text-[12px] text-ink-3">
        Agent sirf data padhta hai. WhatsApp ya sheet mein kuch bhi likhne se pehle aapka approval leta hai.
      </p>
    </div>
  );
}
