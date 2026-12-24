"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { usePanel } from "@/lib/panel";
import {
  Activity,
  BarChart3,
  BellRing,
  BookmarkCheck,
  BookOpen,
  Brain,
  ChevronsUpDown,
  ClipboardCheck,
  Cpu,
  Gauge,
  History,
  LogOut,
  Menu,
  MessageSquare,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plug,
  Plus,
  Search,
  Settings,
  Table2,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { api, del, getToken, getUserEmail, patch, setToken, setUserEmail, type Bot } from "@/lib/api";
import { desktopApi } from "@/lib/desktop";
import { can, canOpen, useAccess } from "@/lib/access";
import { panelFor, railCurrent, railItems, settingsItems, type NavItem } from "@/lib/nav";

type Conv = { id: string; title: string; updated_at: number; bot_id: string | null };
type Icon = typeof Plug;

/** Each page's icon, on the rail, in the panel and in the phone drawer. */
const ICONS: Record<string, Icon> = {
  "/": MessageSquare,
  "/plugins": Plug,
  "/skills": BookOpen,
  "/sheet-changes": History,
  "/artifacts": Table2,
  "/fms": ClipboardCheck,
  "/my-score": Gauge,
  "/access": Users,
  "/reports": BellRing,
  "/memory": Brain,
  "/your-memory": BookmarkCheck,
  "/models": Cpu,
  "/usage": BarChart3,
  "/logs": Activity,
};

export const CONVERSATIONS_CHANGED = "bsm:conversations";
/** "1": the panel beside the rail is hidden (the rail stays). */
const COLLAPSE_KEY = "bsm:sidebar-collapsed";
const COLLAPSE_EVENT = "bsm:sidebar";

/** A bot's mark: its colour, its first letter. */
export function BotMark({ bot, size = 20 }: { bot: Pick<Bot, "name" | "color">; size?: number }) {
  return (
    <span
      aria-hidden
      className="grid flex-none place-items-center rounded-[6px] font-semibold text-ink"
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
/** Menus and popovers: a soft shadow on the light page. */
const SHADOW = "shadow-[0_8px_24px_rgba(28,31,29,0.10)]";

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
    return <p className="px-3 py-2 text-[13px] leading-snug text-ink-3">Could not connect to the server. Refresh in a moment.</p>;
  const q = query.trim().toLowerCase();
  const shown = q ? convs.filter((c) => c.title.toLowerCase().includes(q)) : convs;
  if (!convs.length) return <p className="px-3 py-2 text-[13px] text-ink-3">No chats yet.</p>;
  if (!shown.length) return <p className="px-3 py-2 text-[13px] text-ink-3">No chats match “{query}”.</p>;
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
                  className="h-9 w-full rounded-md border border-accent bg-surface px-3 text-[16px] text-ink outline-none md:h-[31px] md:text-[13.5px]"
                />
              </li>
            );
          return (
            <li key={c.id} className="group relative">
              <Link
                href={`/?c=${c.id}`}
                title={c.title}
                className={`block truncate rounded-md py-1.5 pr-8 pl-3 text-[13.5px] ${
                  on || menuOpen ? "bg-paper font-medium text-ink" : "text-ink-2 hover:bg-paper hover:text-ink"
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
                className={`absolute top-1/2 right-1 -translate-y-1/2 rounded p-1 text-ink-3 hover:bg-line hover:text-ink focus-visible:opacity-100 ${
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
          className={`fixed z-30 rounded-xl border border-line bg-surface p-1.5 ${SHADOW}`}
        >
          <button
            role="menuitem"
            onClick={() => {
              setRenaming(menuConv.id);
              setMenu(null);
            }}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] text-ink hover:bg-paper"
          >
            <Pencil size={15} className="text-ink-3" /> Rename
          </button>
          <button
            role="menuitem"
            onClick={() => remove(menuConv)}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px] text-bad hover:bg-bad-soft"
          >
            <Trash2 size={15} /> Delete
          </button>
        </div>
      )}
    </>
  );
}

/** Search box and Recents: the chat panel on a computer, the lower half of the drawer on a phone. */
/** Chats: search and Recents. `onSearching` lets the phone drawer make room for results while the keyboard is up. */
function Chats({ onSearching }: { onSearching?: (on: boolean) => void } = {}) {
  const [searching, setSearchingState] = useState(false);
  const setSearching = (on: boolean) => {
    setSearchingState(on);
    onSearching?.(on);
  };
  const [query, setQuery] = useState("");
  return (
    <>
      {searching ? (
        <div className="mb-2 flex items-center gap-2 rounded-lg border border-line-strong bg-surface px-2.5 focus-within:border-accent">
          <Search size={14} className="flex-none text-ink-3" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setSearching(false)}
            placeholder="Search chats"
            aria-label="Search chats"
            className="h-9 min-w-0 flex-1 bg-transparent text-[16px] text-ink outline-none placeholder:text-ink-3 md:h-8 md:text-[13.5px]"
          />
          <button aria-label="Close search" onClick={() => setSearching(false)} className="text-ink-3 hover:text-ink">
            <X size={14} />
          </button>
        </div>
      ) : (
        <PanelRow icon={Search} label="Search chats" onClick={() => setSearching(true)} />
      )}
      {!searching && <p className="px-3 pt-4 pb-1.5 text-[12px] font-medium text-ink-3">Recents</p>}
      <div className="scroll-thin -mx-1 min-h-0 flex-1 overflow-y-auto px-1 pt-1 pb-3">
        <Suspense>
          <ConversationList query={searching ? query : ""} />
        </Suspense>
      </div>
    </>
  );
}

/** One row in the panel or the drawer: icon and label. */
function PanelRow({ icon: Icon, label, href, onClick, on = false }: { icon: Icon; label: string; href?: string; onClick?: () => void; on?: boolean }) {
  const cls = `flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-[14px] ${
    on ? "bg-paper font-medium text-ink" : "text-ink-2 hover:bg-paper hover:text-ink"
  }`;
  const body = (
    <>
      <Icon size={16} className={on ? "text-accent" : "text-ink-3"} />
      <span className="truncate">{label}</span>
    </>
  );
  return href ? (
    <Link href={href} aria-current={on ? "page" : undefined} className={cls}>
      {body}
    </Link>
  ) : (
    <button onClick={onClick} className={cls}>
      {body}
    </button>
  );
}

/** The bordered New chat button at the top of the chat panel and the drawer. */
function NewChat() {
  return (
    <Link href="/" className="mb-1.5 flex h-9 items-center gap-2 rounded-lg border border-line-strong px-3 text-[14px] font-medium text-ink hover:bg-paper">
      <Plus size={16} /> New chat
    </Link>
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

/** A computer gets the rail and, on the chat and on settings pages, a panel beside it; a phone gets a drawer. */
export function Sidebar() {
  const pathname = usePathname();
  const extension = usePanel(); // inside the Chrome side panel there is no room for it
  const phone = useSyncExternalStore(subscribePhone, () => matchMedia(PHONE).matches, () => false);
  const hidden = useSyncExternalStore(subscribeCollapse, () => localStorage.getItem(COLLAPSE_KEY) === "1", () => false);
  const signIn = pathname === "/login" || pathname === "/link";
  const { me } = useAccess(!signIn);
  if (signIn || extension || pathname === "/talk") return null; // /talk: the Windows app's small voice window

  const allowed = (href: string) => canOpen(me, href);
  const rail = railItems(allowed);
  const settings = settingsItems(allowed);
  const kind = panelFor(pathname);
  const hasPanel = kind === "chats" ? can(me, "chat") : kind === "settings" && settings.length > 0;

  if (phone) return <Drawer rail={rail} settings={settings} pathname={pathname} chats={can(me, "chat")} />;
  return (
    <>
      <Rail rail={rail} settings={settings} current={railCurrent(pathname)} showPanel={hasPanel && hidden ? () => setCollapsed(false) : null} />
      {hasPanel && !hidden && (
        <aside className="hidden w-[248px] flex-none flex-col border-r border-line bg-surface px-3 pt-3.5 md:flex" aria-label={kind === "chats" ? "Chats" : "Settings"}>
          <div className="mb-2 flex items-center justify-between pl-1">
            <span className="text-[13px] font-medium text-ink-3">{kind === "chats" ? "Chats" : "Settings"}</span>
            <button
              onClick={() => setCollapsed(true)}
              aria-label="Hide panel"
              title="Hide panel"
              className="grid size-8 place-items-center rounded-lg text-ink-3 hover:bg-paper hover:text-ink"
            >
              <PanelLeft size={17} />
            </button>
          </div>
          {kind === "chats" ? (
            <>
              <NewChat />
              <Chats />
            </>
          ) : (
            <nav className="space-y-0.5" aria-label="Settings pages">
              {settings.map((n) => (
                <PanelRow key={n.href} icon={ICONS[n.href]} label={n.label} href={n.href} on={pathname.startsWith(n.href)} />
              ))}
            </nav>
          )}
        </aside>
      )}
    </>
  );
}

/** The slim strip on the left of a computer screen: the pages, Settings and the account. */
function Rail({ rail, settings, current, showPanel }: { rail: NavItem[]; settings: NavItem[]; current: string | null; showPanel: (() => void) | null }) {
  const icon = "grid size-10 place-items-center rounded-lg";
  const look = (on: boolean) => (on ? `${icon} bg-surface text-ink ring-1 ring-line` : `${icon} text-ink-3 hover:bg-surface hover:text-ink`);
  return (
    <nav aria-label="Main" className="hidden w-[60px] flex-none flex-col items-center gap-1 border-r border-line bg-paper py-3 md:flex">
      <Link href="/" title="New chat" aria-label="New chat" className="mb-3 grid size-10 place-items-center rounded-lg">
        <Logo size={28} />
      </Link>
      {showPanel && (
        <button onClick={showPanel} aria-label="Show panel" title="Show panel" className={look(false)}>
          <PanelLeft size={18} />
        </button>
      )}
      {rail.map((n) => {
        const Icon = ICONS[n.href];
        const on = current === n.href;
        return (
          <Link key={n.href} href={n.href} aria-label={n.label} title={n.label} aria-current={on ? "page" : undefined} className={look(on)}>
            <Icon size={19} strokeWidth={1.8} />
          </Link>
        );
      })}
      <div className="flex-1" />
      {settings.length > 0 && (
        <Link
          href={settings[0].href}
          aria-label="Settings"
          title="Settings"
          aria-current={current === "settings" ? "page" : undefined}
          className={look(current === "settings")}
        >
          <Settings size={19} strokeWidth={1.8} />
        </Link>
      )}
      <AccountMenu compact settings={[]} pathname="" />
    </nav>
  );
}

/** Phones: everything in one column that slides in from the left. */
function Drawer({ rail, settings, pathname, chats }: { rail: NavItem[]; settings: NavItem[]; pathname: string; chats: boolean }) {
  const open = useSyncExternalStore(subscribeDrawer, () => drawerOpen, () => false);
  // While searching on a phone the keyboard takes half the screen, so only the search and its results stay.
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open]);
  return (
    <>
      {open && <div aria-hidden onClick={() => setDrawer(false)} className="fixed inset-0 z-40 bg-black/25" />}
      <aside
        onClick={(e) => {
          // Picking any link closes the drawer.
          if ((e.target as HTMLElement).closest("a")) setDrawer(false);
        }}
        className={`fixed inset-y-0 left-0 z-50 flex w-[min(84vw,300px)] flex-col border-r border-line bg-surface px-3 transition-transform duration-200 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center gap-2.5 pt-3.5 pb-3 pl-1">
          <Logo />
          <span className="font-serif text-[18px] font-medium">BSM AI</span>
          <button onClick={() => setDrawer(false)} aria-label="Close menu" className="ml-auto grid size-9 place-items-center rounded-lg text-ink-3 hover:bg-paper hover:text-ink">
            <X size={19} />
          </button>
        </div>
        {chats && !searching && <NewChat />}
        <nav className={`space-y-0.5 ${searching ? "hidden" : ""}`} aria-label="Main">
          {rail.filter((n) => n.href !== "/").map((n) => (
            <PanelRow key={n.href} icon={ICONS[n.href]} label={n.label} href={n.href} on={pathname.startsWith(n.href)} />
          ))}
        </nav>
        {chats ? (
          <div className={`flex min-h-0 flex-1 flex-col ${searching ? "" : "mt-3 border-t border-line pt-3"}`}>
            <Chats onSearching={setSearching} />
          </div>
        ) : (
          <div className="flex-1" />
        )}
        {!searching && <AccountMenu settings={settings} pathname={pathname} />}
      </aside>
    </>
  );
}

function subscribeStorage(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/** The account: the company, the signed-in email and Log out; on a phone also the settings pages.
 * `compact`: only the round mark, at the foot of the rail, with the menu opening to its right. */
function AccountMenu({ compact = false, settings, pathname }: { compact?: boolean; settings: NavItem[]; pathname: string }) {
  const loggedIn = useSyncExternalStore(subscribeStorage, () => Boolean(getToken()), () => false);
  const email = useSyncExternalStore(subscribeStorage, getUserEmail, () => "");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const inSettings = settings.some((n) => pathname.startsWith(n.href));
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, box, close);
  const item = "flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[14px]";
  return (
    <div ref={box} className={compact ? "relative mt-1" : "relative -mx-3 border-t border-line px-3 py-2.5"}>
      {open && (
        <div
          role="menu"
          className={`absolute z-20 w-[236px] rounded-xl border border-line bg-surface p-1.5 ${SHADOW} ${
            compact ? "bottom-0 left-full ml-2" : "bottom-full left-3 mb-1"
          }`}
        >
          {compact && (
            <div className="px-2.5 pt-1.5 pb-2 leading-tight">
              <p className="truncate text-[13.5px] font-semibold">Bhaskar Silk Mills</p>
              {email && <p className="truncate text-[12px] text-ink-3">{email}</p>}
            </div>
          )}
          {settings.length > 0 && <p className="px-2.5 pt-1.5 pb-1 text-[12px] font-medium text-ink-3">Settings</p>}
          {settings.map(({ href, label }) => {
            const Icon = ICONS[href];
            const on = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                role="menuitem"
                onClick={() => setOpen(false)}
                className={`${item} ${on ? "bg-paper font-medium text-ink" : "text-ink-2 hover:bg-paper hover:text-ink"}`}
              >
                <Icon size={16} className={on ? "text-accent" : "text-ink-3"} />
                {label}
              </Link>
            );
          })}
          {loggedIn && (
            <>
              {(settings.length > 0 || compact) && <div className="my-1.5 border-t border-line" />}
              <button
                role="menuitem"
                onClick={() => {
                  setToken("");
                  setUserEmail("");
                  const app = desktopApi();
                  if (app) app.signed_out(); // the desktop app shows its own start page
                  else window.location.href = "/login";
                }}
                className={`${item} text-ink-2 hover:bg-paper hover:text-ink`}
              >
                <LogOut size={16} className="text-ink-3" /> Log out
              </button>
            </>
          )}
          {compact && !loggedIn && <p className="px-2.5 pb-1.5 text-[12.5px] text-ink-3">Not signed in.</p>}
        </div>
      )}
      <button
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={compact ? "Account" : undefined}
        title={compact ? "Bhaskar Silk Mills" : undefined}
        className={
          compact
            ? "grid size-10 place-items-center rounded-lg hover:bg-surface"
            : `flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left hover:bg-paper ${open || inSettings ? "bg-paper" : ""}`
        }
      >
        <span className="grid size-7 flex-none place-items-center rounded-full bg-accent-soft text-[13px] font-semibold text-accent">B</span>
        {!compact && (
          <>
            <span className="min-w-0 flex-1 leading-tight">
              <span className="block truncate text-[13.5px] font-semibold">Bhaskar Silk Mills</span>
              <span className="block truncate text-[12px] text-ink-3">{email || "Settings and log out"}</span>
            </span>
            <ChevronsUpDown size={15} className="flex-none text-ink-3" />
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
          <stop offset="0" stopColor="#cfe3d8" />
          <stop offset="0.55" stopColor="#1f4a3a" />
          <stop offset="1" stopColor="#123326" />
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
