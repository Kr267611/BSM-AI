import { useCallback, useEffect, useState } from "react";
import { api, getUserEmail } from "./api";
import { ask, lastSeen } from "./kept";

/** A browser's own words ("Failed to fetch") say nothing to a person. */
function reason(e: unknown): string {
  if (e instanceof TypeError) return "The server did not answer. Check the internet, or try again in a minute.";
  return e instanceof Error ? e.message : String(e);
}

/** The server's answer for `path`. Its last answer is there at once, and is replaced when the new one arrives.
 *  data: null until there is one; fresh: it is not an old one; load: ask again. `again`: a number; another one also asks again. */
export function useKept<T>(path: string, again = 0): { data: T | null; fresh: boolean; error: string; load: () => void } {
  const [came, setCame] = useState({ path: "", error: "" });
  const [turn, setTurn] = useState(0);
  const load = useCallback(() => {
    setCame({ path: "", error: "" }); // waiting again, also after "Try again"
    setTurn((t) => t + 1);
  }, []);

  // An answer for a path no longer shown is kept for later. One that a newer question overtook still counts: a list
  // asked for every few seconds would otherwise never change while the server is slow.
  useEffect(() => {
    ask<T>(getUserEmail(), path, api).then(
      () => setCame({ path, error: "" }),
      (e) => setCame({ path, error: reason(e) }),
    );
  }, [path, turn, again]);

  const answered = came.path === path;
  return { data: lastSeen<T>(getUserEmail(), path), fresh: answered && !came.error, error: answered ? came.error : "", load };
}
