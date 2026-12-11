"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  BarChart3,
  BellRing,
  BookOpen,
  Brain,
  ChevronDown,
  Cpu,
  MessageSquarePlus,
  Plug,
  Settings,
  Table2,
  Trash2,
  LogOut,
} from "lucide-react";
import { api, del, getToken, setToken, DEFAULT_BOT, type Bot } from "@/lib/api";
import { useBots } from "@/lib/useBots";

type Conv = { id: string; title: string; updated_at: number; bot_id: string | null };

/** Always visible, like Claude's sidebar: the things people use every day. */
const MAIN = [
  { href: "/plugins", label: "Connectors", icon: Plug },
  { href: "/skills", label: "Skills", icon: BookOpen },
];

/** Admin pages, folded under Settings. */
const SETTINGS = [
  { href: "/artifacts", label: "Saved tables", icon: Table2 },
  { href: "/reports", label: "Reports & alerts", icon: BellRing },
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

function NavLink({ href, label, icon: Icon, on }: { href: string; label: string; icon: typeof Plug; on: boolean }) {
  return (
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
  );
}

export function Sidebar() {
  const pathname = usePathname();
  const inSettings = SETTINGS.some((n) => pathname.startsWith(n.href));
  const [open, setOpen] = useState(inSettings);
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

      <nav className="mt-3 px-3" aria-label="Main">
        <ul className="space-y-0.5">
          {MAIN.map((n) => (
            <li key={n.href}>
              <NavLink {...n} on={pathname.startsWith(n.href)} />
            </li>
          ))}
        </ul>
      </nav>

      <div className="mt-4 flex min-h-0 flex-1 flex-col border-t border-white/8 pt-3">
        <p className="px-6 pb-1.5 text-[12px] font-medium text-white/40">Chats</p>
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-3 pb-3">
          <Suspense>
            <ConversationList />
          </Suspense>
        </div>
      </div>

      <div className="border-t border-white/8 px-3 pt-2 pb-1">
        <button
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          className={`flex w-full items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] hover:bg-white/6 hover:text-white ${
            inSettings ? "text-white" : "text-white/65"
          }`}
        >
          <Settings size={16} className="opacity-75" />
          Settings
          <ChevronDown size={15} className={`ml-auto opacity-60 transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
        {open && (
          <ul className="mt-0.5 space-y-0.5 pl-3">
            {SETTINGS.map((n) => (
              <li key={n.href}>
                <NavLink {...n} on={pathname.startsWith(n.href)} />
              </li>
            ))}
          </ul>
        )}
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
      className="mx-3 mb-3 flex w-[calc(100%-1.5rem)] items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] text-white/50 hover:bg-white/6 hover:text-white"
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
