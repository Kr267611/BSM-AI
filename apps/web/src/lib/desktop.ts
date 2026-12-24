// The BSM AI desktop app (apps/desktop) shows this website in its own window and exposes a few
// functions to the page through pywebview (window.pywebview.api). The Android app (apps/android) injects the same
// functions as window.bsmPhone, only into this website's origin. In a normal browser there is neither,
// so every call here does nothing there.

export type DesktopApi = {
  save_token(token: string): Promise<void>;
  voice_state(on: boolean): Promise<void>;
  signed_out(): Promise<void>;
  /** The small voice window was closed on its page: hide it. Windows app 0.1.3 and later. */
  talk_closed?(): Promise<void>;
};

declare global {
  interface Window {
    pywebview?: { api?: DesktopApi };
    bsmPhone?: DesktopApi;
    bsmDesktop?: { startVoice: () => void };
  }
}

/** The desktop or Android app's functions, or null in a normal browser. */
export function desktopApi(): DesktopApi | null {
  return typeof window === "undefined" ? null : (window.pywebview?.api ?? window.bsmPhone ?? null);
}

/** Lets the app open voice mode ("Hey BSM" or Ctrl+Shift+Space). Returns the cleanup. */
export function onDesktopVoice(start: () => void): () => void {
  window.bsmDesktop = { startVoice: start };
  return () => {
    if (window.bsmDesktop?.startVoice === start) delete window.bsmDesktop;
  };
}
