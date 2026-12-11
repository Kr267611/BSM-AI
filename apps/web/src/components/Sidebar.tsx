"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  BarChart3,
  BellRing,
  BookOpen,
  Brain,
  ChevronsUpDown,
  Cpu,
  LogOut,
  PanelLeft,
  Plug,
  Plus,
  Search,
  Table2,
  Trash2,
  X,
} from "lucide-react";
import { api, del, getToken, setToken, type Bot } from "@/lib/api";

type Conv = { id: string; title: string; updated_at: number; bot_id: string | null };
type Icon = typeof Plug;

/** Rows under "Naya sawaal": the things people use every day. */
const MAIN: { href: string; label: string; icon: Icon }[] = [
  { href: "/plugins", label: "Connectors", icon: Plug },
  { href: "/skills", label: "Skills", icon: BookOpen },
];

/** Admin pages, in the account menu at the bottom (like Settings in Claude). */
const SETTINGS: { href: string; label: string; icon: Icon }[] = [
  { href: "/artifacts", label: "Saved tables", icon: Table2 },
  { href: "/reports", label: "Reports & alerts", icon: BellRing },
  { href: "/memory", label: "Memory", icon: Brain },
  { href: "/models", label: "Models & routing", icon: Cpu },
  { href: "/usage", label: "Usage & budget", icon: BarChart3 },
];

export const CONVERSATIONS_CHANGED = "bsm:conversations";
const COLLAPSE_KEY = "bsm:sidebar-collapsed";
const COLLAPSE_EVENT = "bsm:sidebar";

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

function ConversationList({ query }: { query: string }) {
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
    return <p className="px-3 py-2 text-[13px] leading-snug text-white/55">Server se connect nahi hua. Thodi der baad page refresh karo.</p>;
  const q = query.trim().toLowerCase();
  const shown = q ? convs.filter((c) => c.title.toLowerCase().includes(q)) : convs;
  if (!convs.length) return <p className="px-3 py-2 text-[13px] text-white/45">Abhi koi chat nahi.</p>;
  if (!shown.length) return <p className="px-3 py-2 text-[13px] text-white/45">“{query}” se koi chat nahi mili.</p>;

  return (
    <ul className="space-y-px">
      {shown.map((c) => (
        <li key={c.id} className="group relative">
          <Link
            href={`/?c=${c.id}`}
            title={c.title}
            className={`block truncate rounded-md py-1.5 pr-8 pl-3 text-[13.5px] ${
              active === c.id ? "bg-white/10 text-white" : "text-white/70 hover:bg-white/6 hover:text-white"
            }`}
          >
            {c.title}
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
      ))}
    </ul>
  );
}

/** One sidebar row: icon + label; in the collapsed rail only the icon shows. */
function Row({
  icon: Icon,
  label,
  href,
  onClick,
  on = false,
  collapsed,
  accent = false,
}: {
  icon: Icon;
  label: string;
  href?: string;
  onClick?: () => void;
  on?: boolean;
  collapsed: boolean;
  accent?: boolean;
}) {
  const cls = `flex h-9 w-full items-center gap-3 rounded-lg text-[14px] ${collapsed ? "justify-center px-0" : "px-2.5"} ${
    on ? "bg-white/10 text-white" : "text-white/80 hover:bg-white/6 hover:text-white"
  }`;
  const icon = accent ? (
    <span className="grid size-6 flex-none place-items-center rounded-full bg-indigo text-white">
      <Icon size={15} strokeWidth={2.4} />
    </span>
  ) : (
    <span className="grid size-6 flex-none place-items-center">
      <Icon size={17} className={on ? "text-[#7ea6f2]" : "opacity-80"} />
    </span>
  );
  const body = (
    <>
      {icon}
      {!collapsed && <span className={`truncate ${accent ? "font-semibold text-white" : ""}`}>{label}</span>}
    </>
  );
  return href ? (
    <Link href={href} aria-current={on ? "page" : undefined} title={collapsed ? label : undefined} className={cls}>
      {body}
    </Link>
  ) : (
    <button onClick={onClick} title={collapsed ? label : undefined} className={cls}>
      {body}
    </button>
  );
}

function subscribeCollapse(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(COLLAPSE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(COLLAPSE_EVENT, onChange);
  };
}

function setCollapsed(v: boolean) {
  localStorage.setItem(COLLAPSE_KEY, v ? "1" : "");
  window.dispatchEvent(new Event(COLLAPSE_EVENT));
}

export function Sidebar() {
  const pathname = usePathname();
  const collapsed = useSyncExternalStore(subscribeCollapse, () => localStorage.getItem(COLLAPSE_KEY) === "1", () => false);
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  if (pathname === "/login") return null;

  return (
    <aside
      className={`flex flex-none flex-col border-r border-white/5 bg-night text-white transition-[width] duration-150 ${
        collapsed ? "w-[60px]" : "w-[264px]"
      }`}
    >
      <div className={`flex items-center pt-3.5 pb-3 ${collapsed ? "flex-col gap-2 px-2" : "gap-2 px-3"}`}>
        <Link href="/" className="flex min-w-0 items-center gap-2.5 rounded-lg p-1" title="BSM AI">
          <Loom />
          {!collapsed && <span className="text-[16px] font-semibold tracking-tight">BSM AI</span>}
        </Link>
        <button
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "Sidebar kholo" : "Sidebar band karo"}
          title={collapsed ? "Sidebar kholo" : "Sidebar band karo"}
          className={`grid size-8 place-items-center rounded-lg text-white/60 hover:bg-white/8 hover:text-white ${collapsed ? "" : "ml-auto"}`}
        >
          <PanelLeft size={17} />
        </button>
      </div>

      <nav className={`space-y-0.5 ${collapsed ? "px-2" : "px-2.5"}`} aria-label="Main">
        <Row icon={Plus} label="Naya sawaal" href="/" collapsed={collapsed} accent />
        <Row
          icon={Search}
          label="Search"
          collapsed={collapsed}
          on={searching}
          onClick={() => {
            if (collapsed) setCollapsed(false);
            setSearching((s) => !s);
            setQuery("");
          }}
        />
        {MAIN.map((n) => (
          <Row key={n.href} {...n} collapsed={collapsed} on={pathname.startsWith(n.href)} />
        ))}
      </nav>

      {collapsed ? (
        <div className="flex-1" />
      ) : (
        <div className="mt-4 flex min-h-0 flex-1 flex-col">
          {searching ? (
            <div className="mx-2.5 mb-2 flex items-center gap-2 rounded-lg border border-white/12 bg-night-2 px-2.5">
              <Search size={14} className="flex-none text-white/45" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setSearching(false)}
                placeholder="Chats mein dhoondo"
                aria-label="Chats mein dhoondo"
                className="h-8 min-w-0 flex-1 bg-transparent text-[13.5px] text-white outline-none placeholder:text-white/35"
              />
              <button aria-label="Search band karo" onClick={() => setSearching(false)} className="text-white/45 hover:text-white">
                <X size={14} />
              </button>
            </div>
          ) : (
            <p className="px-5 pb-1.5 text-[12px] font-medium text-white/40">Recents</p>
          )}
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-2.5 pb-3">
            <Suspense>
              <ConversationList query={searching ? query : ""} />
            </Suspense>
          </div>
        </div>
      )}

      <AccountMenu collapsed={collapsed} pathname={pathname} />
    </aside>
  );
}

function subscribeStorage(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/** Bottom row: the company, like the account row in Claude. Opens Settings pages and Logout. */
function AccountMenu({ collapsed, pathname }: { collapsed: boolean; pathname: string }) {
  const loggedIn = useSyncExternalStore(subscribeStorage, () => Boolean(getToken()), () => false);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const inSettings = SETTINGS.some((n) => pathname.startsWith(n.href));

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  return (
    <div ref={box} className={`relative border-t border-white/8 py-2.5 ${collapsed ? "px-2" : "px-2.5"}`}>
      {open && (
        <div
          role="menu"
          className={`absolute bottom-full z-20 mb-1 w-[236px] rounded-xl border border-white/10 bg-night-2 p-1.5 shadow-[0_12px_32px_rgba(0,0,0,0.5)] ${
            collapsed ? "left-2" : "left-2.5"
          }`}
        >
          <p className="px-2.5 pt-1.5 pb-1 text-[12px] font-medium text-white/40">Settings</p>
          {SETTINGS.map(({ href, label, icon: Icon }) => {
            const on = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                role="menuitem"
                onClick={() => setOpen(false)}
                className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] ${
                  on ? "bg-white/10 text-white" : "text-white/80 hover:bg-white/6 hover:text-white"
                }`}
              >
                <Icon size={16} className={on ? "text-[#7ea6f2]" : "opacity-75"} />
                {label}
              </Link>
            );
          })}
          {loggedIn && (
            <>
              <div className="my-1.5 border-t border-white/8" />
              <button
                role="menuitem"
                onClick={() => {
                  setToken("");
                  window.location.href = "/login";
                }}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] text-white/80 hover:bg-white/6 hover:text-white"
              >
                <LogOut size={16} className="opacity-75" /> Logout
              </button>
            </>
          )}
        </div>
      )}
      <button
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        title={collapsed ? "Bhaskar Silk Mills: Settings" : undefined}
        className={`flex w-full items-center gap-2.5 rounded-lg py-1.5 text-left hover:bg-white/6 ${collapsed ? "justify-center px-0" : "px-2"} ${
          open || inSettings ? "bg-white/8" : ""
        }`}
      >
        <span className="grid size-7 flex-none place-items-center rounded-full bg-indigo text-[13px] font-semibold text-white">B</span>
        {!collapsed && (
          <>
            <span className="min-w-0 flex-1 leading-tight">
              <span className="block truncate text-[13.5px] font-semibold text-white">Bhaskar Silk Mills</span>
              <span className="block text-[12px] text-white/45">Settings aur logout</span>
            </span>
            <ChevronsUpDown size={15} className="flex-none text-white/45" />
          </>
        )}
      </button>
    </div>
  );
}

/** Mark: three warp threads crossed by a weft — a loom, drawn small. */
export function Loom() {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden className="flex-none">
      <rect width="26" height="26" rx="7" fill="#fff" />
      {[8, 13, 18].map((x) => (
        <line key={x} x1={x} y1="5" x2={x} y2="21" stroke="#030407" strokeWidth="2" strokeLinecap="round" />
      ))}
      <path d="M5 13 Q8 10 10.5 13 T15.5 13 T21 13" stroke="#1558c9" strokeWidth="2.2" fill="none" strokeLinecap="round" />
    </svg>
  );
}
