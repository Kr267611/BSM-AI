"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AudioLines } from "lucide-react";
import { can, useAccess } from "@/lib/access";
import { DEFAULT_BOT } from "@/lib/api";
import { desktopApi } from "@/lib/desktop";
import { usePanel } from "@/lib/panel";
import { isTalkKey, showsButton, startsFresh, talksHere } from "@/lib/talk";
import { Chat } from "./Chat";

/** Open or closed, talking or typing, and which chat: closing keeps the chat for a while (startsFresh). */
function useTalk(openAtStart: boolean) {
  const [state, setState] = useState({ open: openAtStart, voice: true, chat: openAtStart ? 1 : 0 });
  const closedAt = useRef<number | null>(null);

  const open = useCallback(() => {
    const fresh = startsFresh(closedAt.current, Date.now());
    setState((s) => (s.open ? s : { open: true, voice: true, chat: s.chat === 0 || fresh ? s.chat + 1 : s.chat }));
  }, []);
  const close = useCallback(() => {
    closedAt.current = Date.now();
    setState((s) => ({ ...s, open: false }));
  }, []);
  const setVoice = useCallback((voice: boolean) => setState((s) => ({ ...s, voice })), []);
  return { ...state, open, isOpen: state.open, close, setVoice };
}

/** Escape closes it, unless it only closes a menu inside, or the person is busy with something else on the page. */
function useEscape(active: boolean, box: React.RefObject<HTMLElement | null>, voice: boolean, close: () => void) {
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || box.current?.querySelector('[aria-expanded="true"][aria-haspopup]')) return;
      if (voice || box.current?.contains(document.activeElement)) close();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [active, box, voice, close]);
}

/** On a PC the text box, so that typing works at once; on a phone the panel, or the keyboard would cover half of it. */
function focusIn(box: HTMLElement | null) {
  const text = matchMedia("(pointer: fine)").matches ? box?.querySelector("textarea") : null;
  (text ?? box)?.focus();
}

/** On every page: Ctrl+M or the round button opens a small chat in the corner that listens at once. */
export function TalkPanel() {
  const pathname = usePathname();
  const tab = useSearchParams().get("tab");
  const extension = usePanel(); // the Chrome side panel is a chat already
  const here = talksHere(pathname) && !extension;
  const { me } = useAccess(here);
  const allowed = here && can(me, "chat");
  const talk = useTalk(false);
  const { isOpen, open, close } = talk;
  const box = useRef<HTMLDivElement>(null);
  const before = useRef<HTMLElement | null>(null); // where the person was, to go back there

  const show = useCallback(() => {
    before.current = document.activeElement as HTMLElement | null;
    open();
  }, [open]);
  const hide = useCallback(() => {
    close();
    before.current?.focus?.();
  }, [close]);

  useEffect(() => {
    if (!allowed) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isTalkKey(e)) return;
      e.preventDefault(); // Edge and Firefox would mute the tab
      if (isOpen) hide();
      else show();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [allowed, isOpen, show, hide]);
  useEffect(() => {
    if (isOpen) focusIn(box.current);
  }, [isOpen]);
  useEscape(allowed && isOpen, box, talk.voice, hide);

  if (!allowed) return null;
  return (
    <>
      {!isOpen && showsButton(pathname, tab) && (
        <button
          onClick={show}
          aria-label="Ask by voice"
          title="Ask by voice (Ctrl+M)"
          className="fixed right-4 bottom-4 z-30 grid size-12 place-items-center rounded-full bg-accent text-white shadow-[0_8px_24px_rgba(28,31,29,0.22)] transition duration-200 hover:bg-accent-deep active:scale-90 md:right-6 md:bottom-6"
        >
          <AudioLines size={20} />
        </button>
      )}
      {talk.chat > 0 && (
        <div
          ref={box}
          role="dialog"
          aria-label="Ask BSM AI"
          tabIndex={-1}
          hidden={!isOpen}
          style={{ outline: "none" }} // it takes the focus when it opens; a ring around the whole panel says nothing
          className="fixed inset-0 z-50 overflow-hidden bg-paper md:inset-auto md:right-6 md:bottom-6 md:h-[min(620px,calc(100dvh-3rem))] md:w-[400px] md:rounded-2xl md:border md:border-line-strong md:shadow-[0_16px_48px_rgba(28,31,29,0.18)]"
        >
          <Chat key={talk.chat} bot={DEFAULT_BOT} corner={{ voice: isOpen && talk.voice, onVoice: talk.setVoice, onClose: hide }} />
        </div>
      )}
    </>
  );
}

declare global {
  interface Window {
    /** Called by the Windows app when its small window is shown or hidden again. Each answers true: it was heard. */
    bsmTalk?: { open: () => true; close: () => true };
  }
}

/** The page /talk: the same panel filling the Windows app's small window. In a browser it is just a small chat. */
export function TalkWindow() {
  const { me, failed } = useAccess();
  const router = useRouter();
  const talk = useTalk(true);
  const { isOpen, open, close } = talk;
  const box = useRef<HTMLDivElement>(null);

  const hide = useCallback(() => {
    close();
    const app = desktopApi();
    if (app?.talk_closed) void app.talk_closed();
    else router.push("/");
  }, [close, router]);

  useEffect(() => {
    window.bsmTalk = {
      open: () => {
        open();
        return true;
      },
      close: () => {
        close();
        return true;
      },
    };
    return () => {
      delete window.bsmTalk;
    };
  }, [open, close]);
  useEscape(isOpen, box, true, hide);
  const ready = Boolean(me) || failed;
  useEffect(() => {
    if (isOpen && ready) focusIn(box.current);
  }, [isOpen, ready]);

  if (me && !can(me, "chat"))
    return <p className="p-6 text-[15px] text-ink-2">Your account has no access to the chat. Ask your admin to turn it on.</p>;
  if (!ready) return null;
  return (
    <div ref={box} className="h-full">
      <Chat key={talk.chat} bot={DEFAULT_BOT} corner={{ voice: isOpen && talk.voice, onVoice: talk.setVoice, onClose: hide }} />
    </div>
  );
}
