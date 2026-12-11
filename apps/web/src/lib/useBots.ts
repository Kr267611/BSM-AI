"use client";

import { useCallback, useEffect, useState } from "react";
import { api, BOTS_CHANGED, type Bot } from "./api";

/** The bot list, reloaded whenever a page saves a bot. */
export function useBots() {
  const [bots, setBots] = useState<Bot[]>([]);
  const load = useCallback(() => {
    api<Bot[]>("/api/bots").then(setBots).catch(() => {});
  }, []);
  useEffect(() => {
    load();
    window.addEventListener(BOTS_CHANGED, load);
    return () => window.removeEventListener(BOTS_CHANGED, load);
  }, [load]);
  return bots;
}
