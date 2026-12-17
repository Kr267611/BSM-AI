// The BSM AI desktop app (apps/desktop) shows this website in its own window and exposes a few
// functions to the page through pywebview (window.pywebview.api). In a normal browser there is none,
// so every call here does nothing there.

export type DesktopApi = {
  save_token(token: string): Promise<void>;
  voice_state(on: boolean): Promise<void>;
  signed_out(): Promise<void>;
};

declare global {
  interface Window {
    pywebview?: { api?: DesktopApi };
    bsmDesktop?: { startVoice: () => void };
  }
}

/** The desktop app's functions, or null in a normal browser. */
export function desktopApi(): DesktopApi | null {
  return typeof window === "undefined" ? null : (window.pywebview?.api ?? null);
}

/** Lets the app open voice mode ("Hey BSM" or Ctrl+Shift+Space). Returns the cleanup. */
export function onDesktopVoice(start: () => void): () => void {
  window.bsmDesktop = { startVoice: start };
  return () => {
    if (window.bsmDesktop?.startVoice === start) delete window.bsmDesktop;
  };
}
