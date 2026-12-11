"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  BarChart3,
  BellRing,
  Brain,
  Cpu,
  LayoutGrid,
  MessageSquarePlus,
  Plug,
  Table2,
  Trash2,
  LogOut,
} from "lucide-react";
import { api, del, getToken, setToken } from "@/lib/api";

type Conv = { id: string; title: string; updated_at: number };

const NAV = [
  { href: "/artifacts", label: "Saved tables", icon: Table2 },
  { href: "/reports", label: "Reports & alerts", icon: BellRing },
  { href: "/plugins", label: "Plugins", icon: Plug },
  { href: "/memory", label: "Memory", icon: Brain },
  { href: "/models", label: "Models & routing", icon: Cpu },
  { href: "/usage", label: "Usage & budget", icon: BarChart3 },
];

export const CONVERSATIONS_CHANGED = "bsm:conversations";

function ConversationList() {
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
      <p className="px-3 py-2 text-[13px] leading-snug text-white/60">
        API se connect nahi hua. <code className="text-white/80">apps/api</code> chalu karo (port 8000).
      </p>
    );
  if (!convs.length) return <p className="px-3 py-2 text-[13px] text-white/50">Abhi koi chat nahi.</p>;

  return (
    <ul className="space-y-0.5">
      {convs.map((c) => (
        <li key={c.id} className="group relative">
          <Link
            href={`/?c=${c.id}`}
            className={`block truncate rounded-md py-1.5 pr-8 pl-3 text-[13.5px] ${
              active === c.id ? "bg-white/12 text-white" : "text-white/70 hover:bg-white/6 hover:text-white"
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

export function Sidebar() {
  const pathname = usePathname();
  if (pathname === "/login") return null;
  return (
    <aside className="flex w-[264px] flex-none flex-col bg-indigo-deep text-white">
      <div className="px-4 pt-5 pb-4">
        <Link href="/" className="flex items-center gap-2.5">
          <Loom />
          <span className="text-[17px] font-semibold tracking-tight">BSM AI</span>
        </Link>
        <p className="mt-3 rounded-md bg-white/8 px-3 py-2 text-[12.5px] leading-tight text-white/75">
          Company
          <span className="mt-0.5 block text-[13.5px] font-semibold text-white">Bhaskar Silk Mills</span>
        </p>
      </div>

      <div className="px-3">
        <Link
          href="/"
          className="flex items-center gap-2 rounded-lg bg-white px-3 py-2 text-[14px] font-semibold text-indigo-deep hover:bg-white/90"
        >
          <MessageSquarePlus size={16} /> Naya sawaal
        </Link>
      </div>

      <nav className="mt-4 px-3" aria-label="Main">
        <ul className="space-y-0.5">
          {NAV.map(({ href, label, icon: Icon }) => {
            const on = pathname.startsWith(href);
            return (
              <li key={href}>
                <Link
                  href={href}
                  className={`flex items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] ${
                    on ? "bg-white/12 text-white" : "text-white/75 hover:bg-white/6 hover:text-white"
                  }`}
                >
                  <Icon size={16} className="opacity-80" />
                  {label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="mt-5 flex min-h-0 flex-1 flex-col">
        <p className="flex items-center gap-2 px-6 pb-1.5 text-[12.5px] text-white/50">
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
      className="mx-3 mb-3 flex items-center gap-2.5 rounded-md px-3 py-1.5 text-[14px] text-white/60 hover:bg-white/6 hover:text-white"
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
        <line key={x} x1={x} y1="5" x2={x} y2="21" stroke="#182157" strokeWidth="2" strokeLinecap="round" />
      ))}
      <path d="M5 13 Q8 10 10.5 13 T15.5 13 T21 13" stroke="#b07d0c" strokeWidth="2.2" fill="none" strokeLinecap="round" />
    </svg>
  );
}
