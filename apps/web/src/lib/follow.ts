type Place = { top: number; height: number };

/**
 * Should the chat keep moving down with the newest words? Scrolling up stops it, so the person can read in peace;
 * going back to the bottom starts it again. `last` is where the page was at the previous scroll.
 */
export function follows(was: boolean, now: Place & { view: number }, last: Place): boolean {
  const below = now.height - now.top - now.view;
  if (below <= 2) return true;
  if (now.top < last.top && now.height >= last.height) return false;
  return below < 24 || was;
}
