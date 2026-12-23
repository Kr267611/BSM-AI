// What the sidebar shows: the rail's pages, the settings pages, and which panel sits beside the rail.
// Pure: no imports, so `npm test` can run it (tests/nav.test.mjs). Sidebar.tsx adds the icons and the access checks.

export type NavItem = { href: string; label: string };

/** The rail, top to bottom. */
export const MAIN_PAGES: NavItem[] = [
  { href: "/", label: "Chat" },
  { href: "/plugins", label: "Connectors" },
  { href: "/skills", label: "Skills" },
  { href: "/sheet-changes", label: "Drive changes" },
  { href: "/artifacts", label: "Saved reports" },
  { href: "/fms", label: "FMS" },
  { href: "/my-score", label: "My score" },
];

/** Less used pages, behind the rail's Settings icon. */
export const SETTINGS_PAGES: NavItem[] = [
  { href: "/your-memory", label: "Your memory" },
  { href: "/access", label: "Access" },
  { href: "/reports", label: "Reports & alerts" },
  { href: "/memory", label: "Memory" },
  { href: "/models", label: "Models & routing" },
  { href: "/usage", label: "Usage & budget" },
  { href: "/logs", label: "Run logs & evals" },
];

/** "/" is only the chat itself; every other page also owns the paths under it. */
const on = (pathname: string, href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));

export function railItems(canOpen: (href: string) => boolean): NavItem[] {
  return MAIN_PAGES.filter((p) => canOpen(p.href));
}

export function settingsItems(canOpen: (href: string) => boolean): NavItem[] {
  return SETTINGS_PAGES.filter((p) => canOpen(p.href));
}

/** The panel beside the rail: recent chats on the chat, the settings list on a settings page, else none. */
export function panelFor(pathname: string): "chats" | "settings" | null {
  if (pathname === "/") return "chats";
  return SETTINGS_PAGES.some((p) => on(pathname, p.href)) ? "settings" : null;
}

/** The rail item to mark as current: a page's href, "settings" on any settings page, or null. */
export function railCurrent(pathname: string): string | null {
  if (SETTINGS_PAGES.some((p) => on(pathname, p.href))) return "settings";
  return MAIN_PAGES.find((p) => on(pathname, p.href))?.href ?? null;
}
