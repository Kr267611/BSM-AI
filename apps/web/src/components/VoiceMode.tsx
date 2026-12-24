"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MicOff, X } from "lucide-react";
import { speakAudio, transcribeAudio, voiceConfig, type VoiceService } from "@/lib/api";
import { pendingApproval, type Turn } from "@/lib/turns";
import { approvalLine, Interrupt, isEcho, languageOf, problemLine, spokenPart, waitingLine } from "@/lib/voiceTalk";
import { Markdown } from "./Markdown";
import { pickVoice, pieces, recordingType } from "./Voice";
import { desktopApi } from "@/lib/desktop";

type Phase =
  | "starting"
  | "listening"
  | "transcribing"
  | "thinking"
  | "speaking"
  | "paused";

const SPEECH_LEVEL = 0.035; // louder than this counts as speaking
const SILENCE_MS = 1300; // this long quiet after speaking = question finished
const MAX_TURN_MS = 30_000; // one question is cut off after 30 s
const IDLE_RESET_MS = 12_000; // nothing said for this long: start a fresh recording (keeps files small)
const WAIT_MS = [4000, 15_000]; // the model is still working: say so (a tool starting says it sooner)
const MAX_VOICE_FAILS = 2; // the voice service failed this often in a row: stay with the browser's voice

const LABEL: Record<Phase, string> = {
  starting: "Starting the microphone…",
  listening: "Listening… go ahead",
  transcribing: "Transcribing…",
  thinking: "Thinking…",
  speaking: "Speaking… start talking or tap the circle to interrupt",
  paused: "Paused. Tap the circle to listen again.",
};

/** One recording. */
type Take = { rec: MediaRecorder; chunks: Blob[]; type: string };
/** The answer that was being read aloud when this recording began; cut = the recording stopped it. */
type Over = { said: string; cut: boolean };

/** Sent by a voice mode that opens: any other one on the page lets go, so two never listen to the same question. */
const ONE_VOICE = "bsm:voice-mode";

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function drop(take: Take | null) {
  if (!take) return;
  take.rec.onstop = null;
  if (take.rec.state === "recording") take.rec.stop();
}

/**
 * Voice mode, like Claude's: speak, the question goes by itself when you stop, the short spoken part of the answer is
 * read aloud, then it listens again. Talk over the answer (or tap the orb) to interrupt. Answers still land in the
 * chat. While an approval card waits it shrinks to a bar, so the card can be used; speaking never approves anything.
 * What is said and when talking counts as an interruption: lib/voiceTalk.ts.
 */
export function VoiceMode({
  ask,
  onClose,
  strip = false,
  onType,
}: {
  ask: (text: string, onTurn: (turn: Turn) => void) => Promise<Turn | null>;
  onClose: () => void;
  /** One line in the small voice panel, in place of the whole screen: the chat above shows the answer. */
  strip?: boolean;
  onType?: () => void; // stop listening, the panel stays open for typing
}) {
  const [phase, setPhase] = useState<Phase>("starting");
  const [level, setLevel] = useState(0);
  const [heard, setHeard] = useState("");
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");
  const [card, setCard] = useState(false); // an approval card in the chat is waiting
  const [tapOnly, setTapOnly] = useState(false); // the microphone hears the speaker: talking can't interrupt

  const alive = useRef(true);
  const stream = useRef<MediaStream | null>(null);
  const audioCtx = useRef<AudioContext | null>(null);
  const analyser = useRef<AnalyserNode | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const utterances = useRef<SpeechSynthesisUtterance[]>([]);
  const service = useRef<VoiceService>("browser");
  const voiceFails = useRef(0);
  const kept = useRef(new Map<string, Blob>()); // speech of the short fixed lines, so they start at once next time
  const stopVoice = useRef<() => void>(() => {});
  const canInterrupt = useRef(true); // off once the microphone turned out to hear the speaker
  const phaseRef = useRef<Phase>("starting");
  const askRef = useRef(ask);
  const listenRef = useRef<() => void>(() => {});
  const followRef = useRef<(take: Take, spoke: boolean, over: Over | null) => void>(() => {});

  // The desktop app stops its "Hey BSM" listener while voice mode has the microphone.
  useEffect(() => {
    desktopApi()?.voice_state(true);
    return () => {
      desktopApi()?.voice_state(false);
    };
  }, []);

  const giveWay = useRef(onClose);
  useEffect(() => {
    giveWay.current = strip && onType ? onType : onClose;
  }, [strip, onType, onClose]);
  useEffect(() => {
    window.dispatchEvent(new Event(ONE_VOICE));
    const onOther = () => giveWay.current();
    window.addEventListener(ONE_VOICE, onOther);
    return () => window.removeEventListener(ONE_VOICE, onOther);
  }, []);

  const go = useCallback((p: Phase) => {
    phaseRef.current = p;
    setPhase(p);
  }, []);

  const currentLevel = useCallback(() => {
    const a = analyser.current;
    if (!a) return 0;
    const buf = new Float32Array(a.fftSize);
    a.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const v of buf) sum += v * v;
    return Math.sqrt(sum / buf.length);
  }, []);

  const startTake = useCallback((): Take | null => {
    if (!stream.current) return null;
    const type = recordingType();
    const rec = new MediaRecorder(stream.current, type ? { mimeType: type } : undefined);
    const chunks: Blob[] = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.start();
    return { rec, chunks, type: rec.mimeType || type || "audio/webm" };
  }, []);

  // ---- speaking ---------------------------------------------------------------

  const stopSpeaking = useCallback(() => {
    const stop = stopVoice.current;
    stopVoice.current = () => {};
    stop();
  }, []);

  /** Resolves true when read to the end, false when stopped. */
  const sayBrowser = useCallback(
    (text: string, onStart?: () => void) =>
      new Promise<boolean>((resolve) => {
        const parts = pieces(text);
        if (!("speechSynthesis" in window) || !parts.length) return resolve(true);
        speechSynthesis.cancel();
        const voice = pickVoice(text);
        let over = false;
        let quiet = 0;
        const finish = (toTheEnd: boolean) => {
          if (over) return;
          over = true;
          clearInterval(watch);
          resolve(toTheEnd);
        };
        stopVoice.current = () => {
          finish(false);
          speechSynthesis.cancel();
        };
        // Safety net: if the browser drops the "end" event, notice the silence and carry on listening.
        const watch = setInterval(() => {
          quiet = speechSynthesis.speaking || speechSynthesis.pending ? 0 : quiet + 1;
          if (quiet >= 3) finish(true);
        }, 400);
        utterances.current = parts.map((p, i) => {
          const u = new SpeechSynthesisUtterance(p);
          if (voice) {
            u.voice = voice;
            u.lang = voice.lang;
          } else u.lang = "en-IN";
          if (i === parts.length - 1) u.onend = () => finish(true);
          u.onerror = (e) => e.error !== "interrupted" && e.error !== "canceled" && finish(true);
          speechSynthesis.speak(u);
          return u; // kept referenced: Chrome can lose events of utterances it garbage-collects
        });
        onStart?.();
      }),
    [],
  );

  /** The server's voice (Fish Audio or ElevenLabs). Like sayBrowser, but null when it failed. */
  const sayService = useCallback(
    (text: string, onStart?: () => void) =>
      new Promise<boolean | null>((resolve) => {
        let over = false;
        let url = "";
        let audio: HTMLAudioElement | null = null;
        const finish = (r: boolean | null) => {
          if (over) return;
          over = true;
          audio?.pause();
          if (url) URL.revokeObjectURL(url);
          resolve(r);
        };
        stopVoice.current = () => finish(false);
        const saved = kept.current.get(text);
        (saved ? Promise.resolve(saved) : speakAudio(text))
          .then(async (blob) => {
            if (over) return;
            if (text.length < 80) kept.current.set(text, blob);
            url = URL.createObjectURL(blob);
            audio = new Audio(url);
            audio.onended = () => finish(true);
            audio.onerror = () => finish(null);
            await audio.play();
            if (!over) onStart?.();
          })
          .catch(() => finish(null)); // no credits, network, or the browser refused to play it
      }),
    [],
  );

  const say = useCallback(
    async (text: string, onStart?: () => void): Promise<boolean> => {
      stopSpeaking();
      if (!text) return true;
      if (service.current !== "browser") {
        const r = await sayService(text, onStart);
        if (r !== null) {
          voiceFails.current = 0;
          return r;
        }
        if (++voiceFails.current >= MAX_VOICE_FAILS) service.current = "browser";
        if (!alive.current) return false;
      }
      return sayBrowser(text, onStart);
    },
    [sayBrowser, sayService, stopSpeaking],
  );

  /** Reads the answer aloud while the microphone listens for the person talking over it, then listens again. */
  const speakAnswer = useCallback(
    async (said: string) => {
      go("speaking");
      let take: Take | null = null;
      let timer: ReturnType<typeof setInterval> | undefined;
      const watch = () => {
        if (!canInterrupt.current || !analyser.current) return;
        const talk = new Interrupt();
        let last = performance.now();
        timer = setInterval(() => {
          const now = performance.now();
          const stop = talk.hear(currentLevel(), Math.min(now - last, 100)); // a hidden tab ticks once a second
          last = now;
          // Record from the first loud moment, so the first words are not lost if it is the person.
          if (talk.speaking) take ??= startTake();
          else {
            drop(take);
            take = null;
          }
          if (!stop || !take) return;
          clearInterval(timer);
          const words = take;
          take = null;
          followRef.current(words, true, { said, cut: true });
          stopSpeaking();
        }, 50);
      };
      const toTheEnd = await say(said, watch);
      clearInterval(timer);
      if (!toTheEnd || !alive.current || phaseRef.current !== "speaking") return drop(take); // tapped, talked over, closed
      if (take) followRef.current(take, true, { said, cut: false }); // the person began just as the answer ended
      else listenRef.current();
    },
    [currentLevel, go, say, startTake, stopSpeaking],
  );

  // ---- a question ---------------------------------------------------------------

  const handleQuestion = useCallback(
    async (audio: Blob, over: Over | null) => {
      go("transcribing");
      let text = "";
      try {
        text = (await transcribeAudio(audio)).trim();
      } catch (e) {
        setError(e instanceof Error ? e.message : "Could not understand the audio.");
      }
      if (!alive.current) return;
      if (!text) return listenRef.current();
      setError("");
      if (over && isEcho(text, over.said)) {
        if (!over.cut) return listenRef.current();
        canInterrupt.current = false;
        setTapOnly(true);
        setError("The microphone hears the speaker, so tap the circle to interrupt. With earphones you can just talk.");
        return void speakAnswer(over.said); // it was cut off by its own sound: read it again
      }
      setHeard(text);
      setReply("");
      go("thinking");

      // Not a silent wait: say that it is being checked, or that a card needs the person.
      const lang = languageOf(text);
      let line: Promise<unknown> = Promise.resolve();
      let lines = 0;
      let waiting = false;
      let answered = false;
      const stillWorking = (n: 0 | 1) => {
        if (answered || waiting || !alive.current || lines !== n) return;
        lines++;
        line = say(waitingLine(lang, n));
      };
      const timers = [setTimeout(() => stillWorking(0), WAIT_MS[0]), setTimeout(() => stillWorking(1), WAIT_MS[1])];
      const turn = await askRef.current(text, (t) => {
        if (!alive.current) return;
        const needsCard = pendingApproval(t) !== null;
        if (needsCard !== waiting) {
          waiting = needsCard;
          setCard(needsCard);
          if (needsCard) line = line.then(() => waiting && alive.current && say(approvalLine(lang)));
        } else if (t.steps.some((s) => s.kind === "tool")) stillWorking(0);
      });
      answered = true;
      timers.forEach(clearTimeout);
      if (!alive.current) return;
      setCard(false);
      const failed = !turn || turn.status === "error" || !turn.text.trim();
      setReply(turn?.text.trim() || problemLine(lang));
      await Promise.race([line, sleep(3000)]); // let "one second…" finish instead of cutting it off
      if (!alive.current) return;
      await speakAnswer(failed ? problemLine(lang) : spokenPart(turn.text));
    },
    [go, say, speakAnswer],
  );

  /** Carries a recording on until the person stops talking, then sends it. */
  const follow = useCallback(
    (take: Take, spokeAlready: boolean, over: Over | null) => {
      go("listening");
      recorder.current = take.rec;
      let spoke = spokeAlready;
      const started = Date.now();
      let lastLoud = started;
      take.rec.onstop = () => {
        clearInterval(tick);
        if (!alive.current || phaseRef.current !== "listening") return;
        if (!spoke) return listenRef.current();
        void handleQuestion(new Blob(take.chunks, { type: take.type }), over);
      };
      const tick = setInterval(() => {
        const lv = currentLevel();
        setLevel(lv);
        const now = Date.now();
        if (lv > SPEECH_LEVEL) {
          spoke = true;
          lastLoud = now;
        }
        const finished = spoke && now - lastLoud > SILENCE_MS;
        const tooLong = now - started > MAX_TURN_MS;
        const idle = !spoke && now - started > IDLE_RESET_MS;
        if ((finished || tooLong || idle) && take.rec.state === "recording") take.rec.stop();
      }, 100);
    },
    [currentLevel, go, handleQuestion],
  );

  const listen = useCallback(() => {
    if (!alive.current) return;
    stopSpeaking();
    const take = startTake();
    if (take) follow(take, false, null);
  }, [follow, startTake, stopSpeaking]);

  useEffect(() => {
    askRef.current = ask;
    listenRef.current = listen;
    followRef.current = follow;
  }, [ask, follow, listen]);

  useEffect(() => {
    alive.current = true;
    let closed = false; // this opening only: `alive` is true again if the screen was reopened meanwhile
    (async () => {
      voiceConfig()
        .then((c) => (service.current = c.tts))
        .catch(() => {});
      try {
        const s = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true },
        });
        if (closed) return s.getTracks().forEach((t) => t.stop());
        stream.current = s;
        const ctx = new AudioContext();
        const src = ctx.createMediaStreamSource(s);
        const an = ctx.createAnalyser();
        an.fftSize = 1024;
        src.connect(an);
        audioCtx.current = ctx;
        analyser.current = an;
        listenRef.current();
      } catch {
        if (closed) return;
        setError(
          "Microphone access was blocked. Click 🔒 in the browser's address bar and allow the microphone.",
        );
        go("paused");
      }
    })();
    return () => {
      closed = true;
      alive.current = false;
      if (recorder.current?.state === "recording") recorder.current.stop();
      stopSpeaking();
      stream.current?.getTracks().forEach((t) => t.stop());
      void audioCtx.current?.close();
    };
  }, [go, stopSpeaking]);

  useEffect(() => {
    if (strip) return; // the panel around it decides what Escape closes
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, strip]);

  function tapOrb() {
    const p = phaseRef.current;
    if (p === "speaking" || p === "paused") listen();
    else if (p === "listening" && recorder.current?.state === "recording") {
      recorder.current.stop(); // send what was said so far
    }
  }

  const orb = {
    background:
      phase === "speaking"
        ? "radial-gradient(circle at 35% 30%, #cfe3d8, #1f4a3a 55%, #123326)"
        : "radial-gradient(circle at 35% 30%, #e9f1ec, #4f7d68 50%, #1f4a3a)",
    boxShadow: "0 0 70px rgba(31,74,58,0.28)",
  };

  const scale = phase === "listening" ? 1 + Math.min(level * 6, 0.35) : 1;
  const tapLabel = phase === "speaking" ? "Interrupt and speak" : phase === "listening" ? "Send what I said" : "Start listening";
  const status = phase === "speaking" && tapOnly ? "Speaking… tap the circle to interrupt" : LABEL[phase];

  if (strip)
    return (
      <div role="group" aria-label="Voice mode" className="border-t border-line bg-surface px-4 py-2.5">
        {error && <p className="mb-2 text-[13px] text-bad">{error}</p>}
        <div className="flex items-center gap-3">
          <button
            onClick={tapOrb}
            aria-label={tapLabel}
            className={`size-12 flex-none rounded-full transition-transform duration-100 ${phase === "thinking" || phase === "transcribing" ? "animate-pulse" : ""}`}
            style={{ background: orb.background, transform: `scale(${scale})` }}
          />
          <p aria-live="polite" className="min-w-0 flex-1 text-[14px] leading-snug text-ink-2">
            {card ? "Waiting for you: use the buttons on the approval card above." : status}
          </p>
          <button
            onClick={onType}
            aria-label="Stop listening"
            title="Stop listening; you can still type"
            className="grid size-10 flex-none place-items-center rounded-lg text-ink-2 hover:bg-line hover:text-ink"
          >
            <MicOff size={18} />
          </button>
        </div>
      </div>
    );

  // The approval card is in the chat behind this screen: make room for it until the person has decided.
  if (card)
    return createPortal(
      <div
        role="status"
        className="fixed left-1/2 top-3 z-50 flex w-max max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-3 rounded-full border border-line bg-surface py-1.5 pl-3 pr-1.5 text-[14px] text-ink shadow-lg"
      >
        <span aria-hidden className="size-5 flex-none animate-pulse rounded-full" style={{ background: orb.background }} />
        <span>Voice mode is waiting. Use the buttons on the approval card.</span>
        <button
          onClick={onClose}
          aria-label="Close voice mode"
          className="grid size-9 flex-none place-items-center rounded-full text-ink-2 hover:bg-line hover:text-ink"
        >
          <X size={18} />
        </button>
      </div>,
      document.body,
    );

  // Portal to <body>: the chat column is its own stacking layer, so the sidebar would sit on top.
  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Voice mode"
      className="fixed inset-0 z-50 flex flex-col items-center bg-paper/95 px-6 py-8 text-ink backdrop-blur-md"
    >
      <div className="flex w-full max-w-[720px] justify-end">
        <button
          onClick={onClose}
          aria-label="Close voice mode"
          className="grid size-11 place-items-center rounded-full border border-line bg-surface text-ink-2 hover:bg-line hover:text-ink"
        >
          <X size={20} />
        </button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-8">
        <button
          onClick={tapOrb}
          aria-label={tapLabel}
          className={`flex-none rounded-full transition-transform duration-100 ${reply ? "size-28 md:size-32" : "size-44 md:size-52"} ${phase === "thinking" || phase === "transcribing" ? "animate-pulse" : ""}`}
          style={{ ...orb, transform: `scale(${scale})` }}
        />
        <p aria-live="polite" className="text-center text-[16px] text-ink-2">
          {status}
        </p>
        {error && (
          <p className="max-w-[520px] text-center text-[14px] text-bad">
            {error}
          </p>
        )}
      </div>
      <div className="w-full max-w-[720px] space-y-2 text-[15px]">
        {heard && (
          <p className="text-ink-3">
            <span className="font-semibold text-ink-2">You: </span>
            {heard}
          </p>
        )}
        {/* The whole answer: only its first sentences are read aloud, tables and details are for the eyes. */}
        {reply && (
          <div className="scroll-thin max-h-[45dvh] overflow-y-auto text-ink" tabIndex={0} aria-label="Answer">
            <Markdown text={reply} />
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
