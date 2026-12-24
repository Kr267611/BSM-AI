/** What the server last answered for a page, per signed-in person, so that a page opened again is not empty while the new
 *  answer is on its way. In memory only: gone on reload, sign-out and when access is taken away. */

type Kept = { value: unknown; asked: number };

let seen = new Map<string, Kept>();
let asked = 0;

const keyOf = (who: string, path: string) => `${who}|${path}`;

export function lastSeen<T>(who: string, path: string): T | null {
  return (seen.get(keyOf(who, path))?.value as T | undefined) ?? null;
}

/** Ask the server and keep its answer. When two are on their way, the one asked for last is kept. */
export async function ask<T>(who: string, path: string, get: (path: string) => Promise<T>): Promise<T> {
  const [mine, turn, key] = [seen, ++asked, keyOf(who, path)];
  const value = await get(path);
  if (turn > (mine.get(key)?.asked ?? 0)) mine.set(key, { value, asked: turn });
  return value;
}

/** Forget everything, also the answers still on their way. */
export function forget() {
  seen = new Map();
}
