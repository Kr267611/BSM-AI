"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { speakAudio, transcribeAudio, voiceConfig } from "@/lib/api";
import { pendingApproval, type Turn } from "@/lib/turns";
import { pickVoice, pieces, recordingType, speakable } from "./Voice";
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

const LABEL: Record<Phase, string> = {
  starting: "Starting the microphone…",
  listening: "Listening… go ahead",
  transcribing: "Transcribing…",
  thinking: "Thinking…",
  speaking: "Speaking… (tap the circle to interrupt)",
  paused: "Paused. Tap the circle to listen again.",
};

/**
 * Voice mode, like Claude's: speak, the question goes by itself when you stop,
 * the answer is read aloud, then it listens again. Tap the orb to interrupt.
 * Answers still land in the chat, so everything said stays on screen.
 */
export function VoiceMode({
  ask,
  onClose,
}: {
  ask: (text: string) => Promise<Turn | null>;
  onClose: () => void;
}) {
  const [phase, setPhase] = useState<Phase>("starting");
  const [level, setLevel] = useState(0);
  const [heard, setHeard] = useState("");
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");

  const alive = useRef(true);
  const stream = useRef<MediaStream | null>(null);
  const audioCtx = useRef<AudioContext | null>(null);
  const analyser = useRef<AnalyserNode | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const utterances = useRef<SpeechSynthesisUtterance[]>([]);
  const tts = useRef<"elevenlabs" | "browser">("browser");
  const phaseRef = useRef<Phase>("starting");
  const listenRef = useRef<() => void>(() => {});

  // The desktop app stops its "Hey BSM" listener while voice mode has the microphone.
  useEffect(() => {
    desktopApi()?.voice_state(true);
    return () => {
      desktopApi()?.voice_state(false);
    };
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

  const stopSpeaking = useCallback(() => {
    player.current?.pause();
    player.current = null;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }, []);

  const speakBrowser = useCallback((text: string, done: () => void) => {
    if (!("speechSynthesis" in window)) return done();
    speechSynthesis.cancel();
    const voice = pickVoice(text);
    const parts = pieces(text);
    if (!parts.length) return done();
    let finished = false;
    let quiet = 0;
    const finish = () => {
      if (finished) return;
      finished = true;
      clearInterval(watch);
      done();
    };
    // Safety net: if the browser drops the "end" event, notice the silence and carry on listening.
    const watch = setInterval(() => {
      if (phaseRef.current !== "speaking") return clearInterval(watch);
      quiet =
        speechSynthesis.speaking || speechSynthesis.pending ? 0 : quiet + 1;
      if (quiet >= 3) finish();
    }, 400);
    utterances.current = parts.map((p, i) => {
      const u = new SpeechSynthesisUtterance(p);
      if (voice) {
        u.voice = voice;
        u.lang = voice.lang;
      } else u.lang = "en-IN";
      if (i === parts.length - 1) u.onend = finish;
      u.onerror = (e) =>
        e.error !== "interrupted" && e.error !== "canceled" && finish();
      speechSynthesis.speak(u);
      return u; // kept referenced: Chrome can lose events of utterances it garbage-collects
    });
  }, []);

  const speak = useCallback(
    async (text: string, after: () => void) => {
      go("speaking");
      const done = () =>
        alive.current && phaseRef.current === "speaking" && after();
      const clean = speakable(text);
      if (tts.current === "elevenlabs") {
        try {
          const blob = await speakAudio(clean);
          if (!alive.current || phaseRef.current !== "speaking") return;
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          player.current = audio;
          audio.onended = () => {
            URL.revokeObjectURL(url);
            done();
          };
          await audio.play();
          return;
        } catch {
          // ElevenLabs failed (no credits, network): fall back to the browser voice.
        }
      }
      speakBrowser(clean, done);
    },
    [go, speakBrowser],
  );

  const handleQuestion = useCallback(
    async (audio: Blob) => {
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
      setHeard(text);
      setReply("");
      go("thinking");
      const turn = await ask(text);
      if (!alive.current) return;
      const answer =
        turn?.status === "error"
          ? "No answer came back. Please ask again."
          : turn?.text?.trim() || "I don't have an answer for that.";
      setReply(answer);
      const needsApproval = turn ? !!pendingApproval(turn) : false;
      const spoken = needsApproval
        ? `${answer} There is an approval card on the screen; please use its buttons.`
        : answer;
      await speak(spoken, () =>
        needsApproval ? go("paused") : listenRef.current(),
      );
    },
    [ask, go, speak],
  );

  const listen = useCallback(() => {
    const s = stream.current;
    if (!alive.current || !s) return;
    stopSpeaking();
    go("listening");
    const type = recordingType();
    const rec = new MediaRecorder(s, type ? { mimeType: type } : undefined);
    const chunks: Blob[] = [];
    let spoke = false;
    const started = Date.now();
    let lastLoud = started;
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => {
      clearInterval(tick);
      if (!alive.current || phaseRef.current !== "listening") return;
      if (!spoke) return listenRef.current();
      void handleQuestion(
        new Blob(chunks, { type: rec.mimeType || type || "audio/webm" }),
      );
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
      if ((finished || tooLong || idle) && rec.state === "recording")
        rec.stop();
    }, 100);
    recorder.current = rec;
    rec.start();
  }, [currentLevel, go, handleQuestion, stopSpeaking]);

  useEffect(() => {
    listenRef.current = listen;
  }, [listen]);

  useEffect(() => {
    alive.current = true;
    (async () => {
      voiceConfig()
        .then((c) => (tts.current = c.tts))
        .catch(() => {});
      try {
        const s = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true },
        });
        if (!alive.current) return s.getTracks().forEach((t) => t.stop());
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
        setError(
          "Microphone access was blocked. Click 🔒 in the browser's address bar and allow the microphone.",
        );
        go("paused");
      }
    })();
    return () => {
      alive.current = false;
      if (recorder.current?.state === "recording") recorder.current.stop();
      player.current?.pause();
      if ("speechSynthesis" in window) speechSynthesis.cancel();
      stream.current?.getTracks().forEach((t) => t.stop());
      void audioCtx.current?.close();
    };
  }, [go]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function tapOrb() {
    const p = phaseRef.current;
    if (p === "speaking" || p === "paused") {
      stopSpeaking();
      if (stream.current) listen();
    } else if (p === "listening" && recorder.current?.state === "recording") {
      recorder.current.stop(); // send what was said so far
    }
  }

  const scale = phase === "listening" ? 1 + Math.min(level * 6, 0.35) : 1;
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
      <div className="flex flex-1 flex-col items-center justify-center gap-8">
        <button
          onClick={tapOrb}
          aria-label={
            phase === "speaking"
              ? "Interrupt and speak"
              : phase === "listening"
                ? "Send what I said"
                : "Start listening"
          }
          className={`size-44 rounded-full transition-transform duration-100 md:size-52 ${phase === "thinking" || phase === "transcribing" ? "animate-pulse" : ""}`}
          style={{
            transform: `scale(${scale})`,
            background:
              phase === "speaking"
                ? "radial-gradient(circle at 35% 30%, #cfe3d8, #1f4a3a 55%, #123326)"
                : "radial-gradient(circle at 35% 30%, #e9f1ec, #4f7d68 50%, #1f4a3a)",
            boxShadow: "0 0 70px rgba(31,74,58,0.28)",
          }}
        />
        <p aria-live="polite" className="text-center text-[16px] text-ink-2">
          {LABEL[phase]}
        </p>
        {error && (
          <p className="max-w-[520px] text-center text-[14px] text-red-300">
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
        {reply && (
          <p className="line-clamp-4 text-ink">{speakable(reply)}</p>
        )}
      </div>
    </div>,
    document.body,
  );
}
