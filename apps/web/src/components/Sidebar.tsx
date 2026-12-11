"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  BarChart3,
  BellRing,
  BookOpen,
  Bot as BotIcon,
  Brain,
  Cpu,
  LayoutGrid,
  MessageSquarePlus,
  Plug,
  Table2,
  Trash2,
  LogOut,
} from "lucide-react";
import { api, del, getToken, setToken, DEFAULT_BOT, type Bot } from "@/lib/api";
import { useBots } from "@/lib/useBots";

type Conv = { id: string; title: string; updated_at: number; bot_id: string | null };

const NAV = [
  { href: "/bots", label: "Bots", icon: BotIcon },
  { href: "/skills", label: "Skills", icon: BookOpen },
  { href: "/artifacts", label: "Saved tables", icon: Table2 },
  { href: "/reports", label: "Reports & alerts", icon: BellRing },
  { href: "/plugins", label: "Plugins", icon: Plug },
  { href: "/memory", label: "Memory", icon: Brain },
  { href: "/models", label: "Models & routing", icon: Cpu },
  { href: "/usage", label: "Usage & budget", icon: BarChart3 },
];

export const CONVERSATIONS_CHANGED = "bsm:conversations";

/** A bot's mark: its colour, its first letter. */
export function BotMark({ bot, size = 20 }: { bot: Pick<Bot, "name" | "color">; size?: number }) {
  return (
    <span
      aria-hidden
      className="grid flex-none place-items-center rounded-[6px] font-semibold text-night"
      style={{ width: size, height: size, background: bot.color, fontSize: size * 0.55 }}
    >
      {bot.name.slice(0, 1).toUpperCase()}
    </span>
  );
}

function BotList() {
  const bots = useBots();
  const params = useSearchParams();
  const pathname = usePathname();
  const current = pathname === "/" && !params.get("c") ? (params.get("bot") ?? DEFAULT_BOT) : null;
  if (!bots.length) return null;
  return (
    <ul className="space-y-0.5">
      {bots.map((b) => (
        <li key={b.id}>
          <Link
            href={b.id === DEFAULT_BOT ? "/" : `/?bot=${b.id}`}
            title={b.description}
            className={`flex items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] ${
              current === b.id ? "bg-indigo/20 text-white ring-1 ring-indigo/50 ring-inset" : "text-white/75 hover:bg-white/6 hover:text-white"
            }`}
          >
            <BotMark bot={b} />
            <span className="truncate">{b.name}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function ConversationList() {
  const bots = useBots();
  const [convs, setConvs] = useState<Conv[]>([]);
  const [offline, setOffline] = useState(false);
  const params = useSearchParams();
  const pathname = usePathname();
  const active = pathname === "/" ? params.get("c") : null;

  const load = useCallback(() => {
    api<Conv[]>("/api/conversations")
      .then((c) => {
        setConvs(c);
        setOffline(false);
      })
      .catch(() => setOffline(true));
  }, []);

  useEffect(() => {
    load();
    window.addEventListener(CONVERSATIONS_CHANGED, load);
    return () => window.removeEventListener(CONVERSATIONS_CHANGED, load);
  }, [load]);

  if (offline)
    return (
      <p className="px-3 py-2 text-[13px] leading-snug text-white/55">
        Server se connect nahi hua. Thodi der baad page refresh karo.
      </p>
    );
  if (!convs.length) return <p className="px-3 py-2 text-[13px] text-white/50">Abhi koi chat nahi.</p>;

  return (
    <ul className="space-y-0.5">
      {convs.map((c) => {
        const bot = c.bot_id && c.bot_id !== DEFAULT_BOT ? bots.find((b) => b.id === c.bot_id) : undefined;
        return (
        <li key={c.id} className="group relative">
          <Link
            href={`/?c=${c.id}`}
            title={bot ? `${bot.name}: ${c.title}` : c.title}
            className={`flex items-center gap-2 rounded-md py-1.5 pr-8 pl-3 text-[13.5px] ${
              active === c.id ? "bg-white/10 text-white" : "text-white/65 hover:bg-white/6 hover:text-white"
            }`}
          >
            {bot && <span aria-hidden className="size-2 flex-none rounded-full" style={{ background: bot.color }} />}
            <span className="truncate">{c.title}</span>
          </Link>
          <button
            aria-label={`Delete chat: ${c.title}`}
            onClick={async () => {
              await del(`/api/conversations/${c.id}`);
              load();
            }}
            className="absolute top-1/2 right-1.5 hidden -translate-y-1/2 rounded p-1 text-white/50 group-hover:block hover:text-white focus-visible:block"
          >
            <Trash2 size={14} />
          </button>
        </li>
        );
      })}
    </ul>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  if (pathname === "/login") return null;
  return (
    <aside className="flex w-[264px] flex-none flex-col border-r border-white/5 bg-night text-white">
      <div className="px-4 pt-5 pb-4">
        <Link href="/" className="flex items-center gap-2.5">
          <Loom />
          <span className="text-[17px] font-semibold tracking-tight">BSM AI</span>
        </Link>
        <p className="mt-3 rounded-lg border border-white/8 bg-night-2 px-3 py-2 text-[12px] leading-tight text-white/50">
          Company
          <span className="mt-0.5 block text-[13.5px] font-semibold text-white/95">Bhaskar Silk Mills</span>
        </p>
      </div>

      <div className="px-3">
        <Link
          href="/"
          className="flex items-center gap-2 rounded-lg bg-indigo px-3 py-2 text-[14px] font-semibold text-white shadow-[0_1px_0_rgba(255,255,255,0.12)_inset] hover:bg-indigo-deep"
        >
          <MessageSquarePlus size={16} /> Naya sawaal
        </Link>
      </div>

      <nav className="mt-4 px-3" aria-label="Bots">
        <Suspense>
          <BotList />
        </Suspense>
      </nav>

      <nav className="mt-3 border-t border-white/8 px-3 pt-3" aria-label="Main">
        <ul className="space-y-0.5">
          {NAV.map(({ href, label, icon: Icon }) => {
            const on = pathname.startsWith(href);
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={on ? "page" : undefined}
                  className={`relative flex items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] ${
                    on
                      ? "bg-white/8 text-white before:absolute before:top-1.5 before:bottom-1.5 before:left-0 before:w-[3px] before:rounded-full before:bg-indigo"
                      : "text-white/65 hover:bg-white/6 hover:text-white"
                  }`}
                >
                  <Icon size={16} className={on ? "text-[#6f9cf0]" : "opacity-75"} />
                  {label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="mt-5 flex min-h-0 flex-1 flex-col">
        <p className="flex items-center gap-2 px-6 pb-1.5 text-[12.5px] text-white/40">
          <LayoutGrid size={13} /> Pichhli chats
        </p>
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-3 pb-4">
          <Suspense>
            <ConversationList />
          </Suspense>
        </div>
      </div>
      <LogoutButton />
    </aside>
  );
}

function subscribeStorage(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

function LogoutButton() {
  const loggedIn = useSyncExternalStore(subscribeStorage, () => Boolean(getToken()), () => false);
  if (!loggedIn) return null;
  return (
    <button
      onClick={() => {
        setToken("");
        window.location.href = "/login";
      }}
      className="mx-3 mb-3 flex items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] text-white/50 hover:bg-white/6 hover:text-white"
    >
      <LogOut size={16} className="opacity-80" /> Logout
    </button>
  );
}

/** Mark: three warp threads crossed by a weft — a loom, drawn small. */
export function Loom() {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden>
      <rect width="26" height="26" rx="7" fill="#fff" />
      {[8, 13, 18].map((x) => (
        <line key={x} x1={x} y1="5" x2={x} y2="21" stroke="#030407" strokeWidth="2" strokeLinecap="round" />
      ))}
      <path d="M5 13 Q8 10 10.5 13 T15.5 13 T21 13" stroke="#1558c9" strokeWidth="2.2" fill="none" strokeLinecap="round" />
    </svg>
  );
}
