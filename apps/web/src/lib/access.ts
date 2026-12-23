"use client";

import { useEffect, useSyncExternalStore } from "react";
import { api, NO_ACCESS_EVENT } from "./api";

export type Level = "view" | "edit";
export type Me = {
  email: string;
  name: string;
  admin: boolean;
  drive: boolean;
  modules: Record<string, Level>;
  departments: string[];
  /** This login is on the FMS doer list, so it has a score of its own. */
  my_score: boolean;
};

/** What this person may open or change. The server checks the same thing on every request; this only shapes the page. */
export function can(me: Me | null, module: string, level: Level = "view"): boolean {
  if (!me) return false;
  const has = me.modules[module];
  return me.admin || has === "edit" || (has === "view" && level === "view");
}

export function seesAllDepartments(me: Me | null): boolean {
  return !!me && (me.admin || (can(me, "fms") && me.departments.includes("*")));
}

/** Every page with the modules that open it (any one is enough), in the order used to pick a first page. */
export const PAGES: { href: string; label: string; modules: string[] }[] = [
  { href: "/", label: "Chat", modules: ["chat"] },
  { href: "/fms", label: "FMS", modules: ["fms"] },
  { href: "/artifacts", label: "Saved reports", modules: ["saved_reports"] },
  { href: "/reports", label: "Reports & alerts", modules: ["reports"] },
  { href: "/sheet-changes", label: "Drive changes", modules: ["drive_changes"] },
  { href: "/skills", label: "Skills", modules: ["skills"] },
  { href: "/bots", label: "Bots", modules: ["bots"] },
  { href: "/plugins", label: "Connectors", modules: ["connectors", "chrome", "computer", "phone"] },
  { href: "/memory", label: "Memory", modules: ["memory"] },
  { href: "/your-memory", label: "Your memory", modules: ["chat"] },
  { href: "/models", label: "Models & routing", modules: ["models"] },
  { href: "/usage", label: "Usage & budget", modules: ["usage"] },
  { href: "/logs", label: "Run logs & evals", modules: ["logs"] },
  { href: "/my-score", label: "My score", modules: [] }, // people on the FMS doer list (canOpen)
  { href: "/access", label: "Access", modules: [] }, // admins only
];

export function canOpen(me: Me | null, href: string): boolean {
  if (href === "/my-score") return !!me?.my_score;
  const page = PAGES.find((p) => p.href === href);
  return !!me && (me.admin || !!page?.modules.some((m) => can(me, m)));
}

// One shared answer of /api/me for the whole app: read when first needed, when the window gets the focus again, and
// when the server refuses something (an admin may have changed the access meanwhile).
type State = { me: Me | null; failed: boolean };
let state: State = { me: null, failed: false };
let reading = false;
const listeners = new Set<() => void>();

function set(next: State) {
  state = next;
  listeners.forEach((l) => l());
}

export function refreshMe() {
  if (reading) return;
  reading = true;
  api<Me>("/api/me")
    .then((me) => {
      if (JSON.stringify(me) !== JSON.stringify(state.me) || state.failed) set({ me, failed: false });
    })
    .catch(() => {
      if (!state.me) set({ me: null, failed: true }); // server not reachable: let the page say so
    })
    .finally(() => {
      reading = false;
    });
}

function subscribe(onChange: () => void) {
  if (!listeners.size) {
    window.addEventListener("focus", refreshMe);
    window.addEventListener(NO_ACCESS_EVENT, refreshMe);
  }
  listeners.add(onChange);
  return () => {
    listeners.delete(onChange);
    if (!listeners.size) {
      window.removeEventListener("focus", refreshMe);
      window.removeEventListener(NO_ACCESS_EVENT, refreshMe);
    }
  };
}

const onServer: State = { me: null, failed: false };

/** `wanted`: false on pages that work without a sign-in, so they never send anyone to the login page. */
export function useAccess(wanted = true): State {
  const now = useSyncExternalStore(subscribe, () => state, () => onServer);
  useEffect(() => {
    if (wanted && !state.me) refreshMe();
  }, [wanted]);
  return now;
}

export function useMe(): Me | null {
  return useAccess().me;
}
