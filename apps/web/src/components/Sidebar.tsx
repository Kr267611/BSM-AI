"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { usePanel } from "@/lib/panel";
import {
  History,
  Activity,
  BarChart3,
  BellRing,
  BookOpen,
  Brain,
  ChevronsUpDown,
  ClipboardCheck,
  Cpu,
  LogOut,
  Menu,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plug,
  Plus,
  Search,
  Table2,
  Trash2,
  X,
} from "lucide-react";
import { api, del, getToken, getUserEmail, patch, setToken, setUserEmail, type Bot } from "@/lib/api";
import { desktopApi } from "@/lib/desktop";

type Conv = { id: string; title: string; updated_at: number; bot_id: string | null };
type Icon = typeof Plug;

/** Rows under "New chat": the things people use every day. */
const MAIN: { href: string; label: string; icon: Icon }[] = [
  { href: "/plugins", label: "Connectors", icon: Plug },
  { href: "/skills", label: "Skills", icon: BookOpen },
  { href: "/sheet-changes", label: "Drive changes", icon: History },
  { href: "/artifacts", label: "Saved reports", icon: Table2 },
];

/** Admin pages, in the account menu at the bottom (like Settings in Claude). */
const SETTINGS: { href: string; label: string; icon: Icon }[] = [
  { href: "/reports", label: "Reports & alerts", icon: BellRing },
  { href: "/memory", label: "Memory", icon: Brain },
  { href: "/models", label: "Models & routing", icon: Cpu },
  { href: "/usage", label: "Usage & budget", icon: BarChart3 },
];
/** Only for admins (ADMIN_EMAILS on the server, or the password login when that is empty). */
const ADMIN_MAIN: { href: string; label: string; icon: Icon }[] = [
  { href: "/fms", label: "FMS", icon: ClipboardCheck },
];
const ADMIN_SETTINGS: { href: string; label: string; icon: Icon }[] = [
  { href: "/logs", label: "Run logs & evals", icon: Activity },
];

/** Whether the signed-in person is an admin (asked once per email). */
function useAdmin(): boolean {
  const loggedIn = useSyncExternalStore(subscribeStorage, () => Boolean(getToken()), () => false);
  const email = useSyncExternalStore(subscribeStorage, getUserEmail, () => "");
  const [admin, setAdmin] = useState(false);
  useEffect(() => {
    if (!loggedIn) return;
    api<{ admin?: boolean }>("/api/me")
      .then((m) => setAdmin(Boolean(m.admin)))
      .catch(() => setAdmin(false));
  }, [loggedIn, email]);
  return loggedIn && admin;
}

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

/** Closes a popover on outside click, Escape, scroll or resize. */
function useDismiss(open: boolean, ref: React.RefObject<HTMLElement | null>, close: () => void, onScroll = false) {
  useEffect(() => {
    if (!open) return;
    const click = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && close();
    const key = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("mousedown", click);
    document.addEventListener("keydown", key);
    if (onScroll) {
      window.addEventListener("resize", close);
      document.addEventListener("scroll", close, true);
    }
    return () => {
      document.removeEventListener("mousedown", click);
      document.removeEventListener("keydown", key);
      window.removeEventListener("resize", close);
      document.removeEventListener("scroll", close, true);
    };
  }, [open, ref, close, onScroll]);
}

const MENU_W = 168;
const MENU_H = 92;

function ConversationList({ query }: { query: string }) {
  const [convs, setConvs] = useState<Conv[]>([]);
  const [offline, setOffline] = useState(false);
  const [menu, setMenu] = useState<{ id: string; top: number; left: number } | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const router = useRouter();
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

  const closeMenu = useCallback(() => setMenu(null), []);
  useDismiss(menu !== null, menuRef, closeMenu, true);

  async function rename(c: Conv, title: string) {
    setRenaming(null);
    const t = title.trim();
    if (!t || t === c.title) return;
    setConvs((all) => all.map((x) => (x.id === c.id ? { ...x, title: t } : x)));
    await patch(`/api/conversations/${c.id}`, { title: t }).catch(load);
  }

  async function remove(c: Conv) {
    setMenu(null);
    if (!confirm(`Delete “${c.title}”? This cannot be undone.`)) return;
    await del(`/api/conversations/${c.id}`);
    if (active === c.id) router.push("/");
    load();
  }

  if (offline)
    return <p className="px-3 py-2 text-[13px] leading-snug text-white/55">Could not connect to the server. Refresh in a moment.</p>;
  const q = query.trim().toLowerCase();
  const shown = q ? convs.filter((c) => c.title.toLowerCase().includes(q)) : convs;
  if (!convs.length) return <p className="px-3 py-2 text-[13px] text-white/45">No chats yet.</p>;
  if (!shown.length) return <p className="px-3 py-2 text-[13px] text-white/45">No chats match “{query}”.</p>;
  const menuConv = menu && convs.find((c) => c.id === menu.id);

  return (
    <>
      <ul className="space-y-px">
        {shown.map((c) => {
          const on = active === c.id;
          const menuOpen = menu?.id === c.id;
          if (renaming === c.id)
            return (
              <li key={c.id}>
                <input
                  autoFocus
                  defaultValue={c.title}
                  aria-label="Chat name"
                  maxLength={120}
                  onFocus={(e) => e.currentTarget.select()}
                  onBlur={(e) => rename(c, e.currentTarget.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") e.currentTarget.blur();
                    if (e.key === "Escape") setRenaming(null);
                  }}
                  className="h-9 w-full rounded-md border border-indigo bg-night-2 px-3 text-[16px] text-white outline-none md:h-[31px] md:text-[13.5px]"
                />
              </li>
            );
          return (
            <li key={c.id} className="group relative">
              <Link
                href={`/?c=${c.id}`}
                title={c.title}
                className={`block truncate rounded-md py-1.5 pr-8 pl-3 text-[13.5px] ${
                  on || menuOpen ? "bg-white/10 text-white" : "text-white/70 hover:bg-white/6 hover:text-white"
                }`}
              >
                {c.title}
              </Link>
              <button
                aria-label={`More options for ${c.title}`}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                onMouseDown={(e) => e.stopPropagation()}
                onClick={(e) => {
                  if (menuOpen) return setMenu(null);
                  // Open below the button, or above it near the bottom edge; never past the right edge.
                  const r = e.currentTarget.getBoundingClientRect();
                  const below = r.bottom + 4 + MENU_H <= window.innerHeight;
                  setMenu({
                    id: c.id,
                    top: below ? r.bottom + 4 : r.top - 4 - MENU_H,
                    left: Math.max(8, Math.min(r.left - 4, window.innerWidth - MENU_W - 8)),
                  });
                }}
                className={`absolute top-1/2 right-1 -translate-y-1/2 rounded p-1 text-white/55 hover:bg-white/10 hover:text-white focus-visible:opacity-100 ${
                  menuOpen || on ? "opacity-100" : "opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100"
                }`}
              >
                <MoreHorizontal size={15} />
              </button>
            </li>
          );
        })}
      </ul>
      {menu && menuConv && (
        <div
          ref={menuRef}
          role="menu"
          style={{ top: menu.top, left: menu.left, width: MENU_W }}
          className="fixed z-30 rounded-xl border border-white/10 bg-night-2 p-1.5 shadow-[0_12px_32px_rgba(0,0,0,0.5)]"
        >
          <button
            role="menuitem"
            onClick={() => {
              setRenaming(menuConv.id);
              setMenu(null);
            }}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] text-white/85 hover:bg-white/8 hover:text-white"
          >
            <Pencil size={15} className="opacity-75" /> Rename
          </button>
          <button
            role="menuitem"
            onClick={() => remove(menuConv)}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] text-[#f08a7c] hover:bg-[#f08a7c]/10"
          >
            <Trash2 size={15} /> Delete
          </button>
        </div>
      )}
    </>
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

/* Phones: the sidebar becomes a drawer that slides in over the page. */
const DRAWER_EVENT = "bsm:drawer";
let drawerOpen = false;

function setDrawer(v: boolean) {
  drawerOpen = v;
  window.dispatchEvent(new Event(DRAWER_EVENT));
}

function subscribeDrawer(onChange: () => void) {
  window.addEventListener(DRAWER_EVENT, onChange);
  return () => window.removeEventListener(DRAWER_EVENT, onChange);
}

const PHONE = "(max-width: 767px)";

function subscribePhone(onChange: () => void) {
  const mq = matchMedia(PHONE);
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}

/** Opens the sidebar drawer. Shown only on phones, at the left of each page header. */
export function MenuButton() {
  return (
    <button
      onClick={() => setDrawer(true)}
      aria-label="Open menu"
      className="-ml-1.5 grid size-9 flex-none place-items-center rounded-lg text-ink-2 hover:bg-line hover:text-ink md:hidden"
    >
      <Menu size={20} />
    </button>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  const admin = useAdmin();
  const panel = usePanel(); // inside the Chrome side panel there is no room for it
  const phone = useSyncExternalStore(subscribePhone, () => matchMedia(PHONE).matches, () => false);
  const open = useSyncExternalStore(subscribeDrawer, () => drawerOpen, () => false);
  const stored = useSyncExternalStore(subscribeCollapse, () => localStorage.getItem(COLLAPSE_KEY) === "1", () => false);
  const collapsed = stored && !phone;
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open]);
  if (pathname === "/login" || pathname === "/link" || panel) return null;

  return (
    <>
      {open && <div aria-hidden onClick={() => setDrawer(false)} className="fixed inset-0 z-40 bg-black/60 md:hidden" />}
      <aside
        onClick={(e) => {
          // On a phone, picking any link closes the drawer.
          if ((e.target as HTMLElement).closest("a")) setDrawer(false);
        }}
        className={`fixed inset-y-0 left-0 z-50 flex w-[min(84vw,300px)] flex-none flex-col border-r border-white/5 bg-night text-white transition-transform duration-200 md:static md:translate-x-0 md:transition-[width] md:duration-150 ${
          open ? "translate-x-0" : "-translate-x-full"
        } ${collapsed ? "md:w-[60px]" : "md:w-[264px]"}`}
      >
      <div className={`flex items-center pt-3.5 pb-3 ${collapsed ? "flex-col gap-2 px-2" : "gap-2 px-3"}`}>
        <Link href="/" className="flex min-w-0 items-center gap-2.5 rounded-lg p-1" title="BSM AI">
          <Logo />
          {!collapsed && <span className="text-[16px] font-semibold tracking-tight">BSM AI</span>}
        </Link>
        <button
          onClick={() => (phone ? setDrawer(false) : setCollapsed(!collapsed))}
          aria-label={phone ? "Close menu" : collapsed ? "Open sidebar" : "Close sidebar"}
          title={phone ? undefined : collapsed ? "Open sidebar" : "Close sidebar"}
          className={`grid size-8 place-items-center rounded-lg text-white/60 hover:bg-white/8 hover:text-white ${collapsed ? "" : "ml-auto"}`}
        >
          {phone ? <X size={19} /> : <PanelLeft size={17} />}
        </button>
      </div>

      <nav className={`space-y-0.5 ${collapsed ? "px-2" : "px-2.5"}`} aria-label="Main">
        <Row icon={Plus} label="New chat" href="/" collapsed={collapsed} accent />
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
        {/* Phone + search: the keyboard takes half the screen, so drop these rows to leave room for results. */}
        {!(phone && searching) &&
          [...MAIN, ...(admin ? ADMIN_MAIN : [])].map((n) => <Row key={n.href} {...n} collapsed={collapsed} on={pathname.startsWith(n.href)} />)}
      </nav>

      {collapsed ? (
        <div className="flex-1" />
      ) : (
        <div className="mt-4 flex min-h-0 flex-1 flex-col">
          {searching ? (
            <div className="mx-2.5 mb-2 flex items-center gap-2 rounded-lg border border-white/12 bg-night-2 px-2.5 focus-within:border-indigo">
              <Search size={14} className="flex-none text-white/45" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setSearching(false)}
                placeholder="Search chats"
                aria-label="Search chats"
                className="h-9 min-w-0 flex-1 bg-transparent text-[16px] text-white outline-none placeholder:text-white/35 md:h-8 md:text-[13.5px]"
              />
              <button aria-label="Close search" onClick={() => setSearching(false)} className="text-white/45 hover:text-white">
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

      {!(phone && searching) && <AccountMenu collapsed={collapsed} pathname={pathname} />}
      </aside>
    </>
  );
}

function subscribeStorage(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/** Bottom row: the company, like the account row in Claude. Opens Settings pages and Logout. */
function AccountMenu({ collapsed, pathname }: { collapsed: boolean; pathname: string }) {
  const loggedIn = useSyncExternalStore(subscribeStorage, () => Boolean(getToken()), () => false);
  const email = useSyncExternalStore(subscribeStorage, getUserEmail, () => "");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const admin = useAdmin();
  const items = admin ? [...SETTINGS, ...ADMIN_SETTINGS] : SETTINGS;
  const inSettings = [...SETTINGS, ...ADMIN_SETTINGS].some((n) => pathname.startsWith(n.href));

  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, box, close);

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
          {items.map(({ href, label, icon: Icon }) => {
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
                  setUserEmail("");
                  const app = desktopApi();
                  if (app) app.signed_out(); // the desktop app shows its own start page
                  else window.location.href = "/login";
                }}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] text-white/80 hover:bg-white/6 hover:text-white"
              >
                <LogOut size={16} className="opacity-75" /> Log out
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
              <span className="block truncate text-[12px] text-white/45">{email || "Settings and log out"}</span>
            </span>
            <ChevronsUpDown size={15} className="flex-none text-white/45" />
          </>
        )}
      </button>
    </div>
  );
}

/** Mark: a cobalt orb with one silk thread running across it, the AI and the mill in one shape. */
/** `draw`: the circle pops in and the silk thread draws itself across it (home screen only). */
export function Logo({ size = 26, draw = false }: { size?: number; draw?: boolean }) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden className={`flex-none ${draw ? "bsm-pop" : ""}`}>
      <defs>
        <radialGradient id={id} cx="0.35" cy="0.3" r="0.8">
          <stop offset="0" stopColor="#6fa2ff" />
          <stop offset="0.55" stopColor="#1d5fd6" />
          <stop offset="1" stopColor="#0d3a94" />
        </radialGradient>
      </defs>
      <circle cx="14" cy="14" r="10.5" fill={`url(#${id})`} />
      <path
        d="M2 17.5 C6.5 9, 11 21, 15.5 13.5 S23 8, 26 11.5"
        fill="none"
        stroke="#fff"
        strokeWidth="2.1"
        strokeLinecap="round"
        pathLength={draw ? 1 : undefined}
        className={draw ? "bsm-draw" : undefined}
      />
    </svg>
  );
}
