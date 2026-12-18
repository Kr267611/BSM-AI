"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Loader2, Mic, Square, Volume2 } from "lucide-react";
import { transcribeAudio } from "@/lib/api";

const MAX_SECONDS = 120;
const noop = () => () => {};

export function canRecord() {
  return (
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof MediaRecorder !== "undefined"
  );
}

export function canSpeak() {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

/** Chrome/Edge/Android record webm; Safari/iPhone records mp4. */
export function recordingType() {
  for (const t of [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/ogg",
  ]) {
    if (MediaRecorder.isTypeSupported?.(t)) return t;
  }
  return "";
}

/**
 * 🎤 button: tap to start, tap again to stop. The words come back as text into the
 * chat box (via onText), so the person can check them before pressing Send.
 */
export function MicButton({
  onText,
  onError,
  disabled,
}: {
  onText: (text: string) => void;
  onError: (msg: string) => void;
  disabled?: boolean;
}) {
  const supported = useSyncExternalStore(noop, canRecord, () => false);
  const [state, setState] = useState<"idle" | "recording" | "working">("idle");
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
      recorder.current?.stream.getTracks().forEach((t) => t.stop());
    },
    [],
  );

  if (!supported) return null;

  async function start() {
    onError("");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onError(
        "Microphone access was blocked. Click 🔒 in the browser's address bar and allow the microphone.",
      );
      return;
    }
    const type = recordingType();
    const rec = new MediaRecorder(
      stream,
      type ? { mimeType: type } : undefined,
    );
    const chunks: Blob[] = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      if (timer.current) clearTimeout(timer.current);
      const audio = new Blob(chunks, {
        type: rec.mimeType || type || "audio/webm",
      });
      if (!audio.size) {
        setState("idle");
        onError("Nothing was recorded. Please try again.");
        return;
      }
      setState("working");
      try {
        const text = await transcribeAudio(audio);
        if (text) onText(text);
        else onError("I couldn't hear anything. Move a little closer and speak again.");
      } catch (e) {
        onError(e instanceof Error ? e.message : "Could not understand the audio.");
      } finally {
        setState("idle");
      }
    };
    recorder.current = rec;
    rec.start();
    setState("recording");
    timer.current = setTimeout(
      () => rec.state === "recording" && rec.stop(),
      MAX_SECONDS * 1000,
    );
  }

  function stop() {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  const label =
    state === "recording"
      ? "Stop recording"
      : state === "working"
        ? "Converting speech to text"
        : "Speak your question";
  return (
    <button
      type="button"
      onClick={state === "recording" ? stop : start}
      disabled={disabled || state === "working"}
      aria-label={label}
      title={label}
      className={`grid size-10 shrink-0 place-items-center rounded-xl transition ${
        state === "recording"
          ? "animate-pulse bg-bad text-white"
          : "text-ink-3 hover:bg-paper hover:text-ink disabled:opacity-50"
      }`}
    >
      {state === "recording" ? (
        <Square size={14} fill="currentColor" />
      ) : state === "working" ? (
        <Loader2 size={18} className="animate-spin" />
      ) : (
        <Mic size={18} />
      )}
    </button>
  );
}

/** Markdown → plain sentences a speech voice can read. */
export function speakable(md: string) {
  return md
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\((source|sources?):[^)]*\)/gi, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s*\|.*\|\s*$/gm, " ")
    .replace(/[*_#`>|~]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Long text is cut into short pieces: Chrome stops a single long utterance after ~15 s. */
export function pieces(text: string, max = 200) {
  const out: string[] = [];
  let cur = "";
  for (const s of text.split(/(?<=[.!?।])\s+/)) {
    if ((cur + " " + s).length > max && cur) {
      out.push(cur);
      cur = s;
    } else cur = cur ? `${cur} ${s}` : s;
  }
  if (cur) out.push(cur);
  return out.flatMap((p) =>
    p.length > max * 2
      ? (p.match(new RegExp(`.{1,${max}}(\\s|$)`, "g")) ?? [p])
      : [p],
  );
}

export function pickVoice(text: string) {
  const voices = speechSynthesis.getVoices();
  const devanagari = /[ऀ-ॿ]/.test(text);
  const order = devanagari ? ["hi-IN", "en-IN"] : ["en-IN", "hi-IN"];
  for (const lang of order) {
    const v = voices.find((x) => x.lang.replace("_", "-") === lang);
    if (v) return v;
  }
  return undefined;
}

/** 🔊 Listen: reads an answer aloud with the browser's own voice (free). Tap again to stop. */
export function SpeakButton({
  text,
  className,
}: {
  text: string;
  className: string;
}) {
  const supported = useSyncExternalStore(noop, canSpeak, () => false);
  const [speaking, setSpeaking] = useState(false);
  const mine = useRef(false); // this button started the speech now playing

  // Leaving the page stops only this button's reading, never someone else's (e.g. voice mode).
  useEffect(
    () => () => {
      if (mine.current && canSpeak()) speechSynthesis.cancel();
    },
    [],
  );

  if (!supported || !text.trim()) return null;

  function toggle() {
    speechSynthesis.cancel();
    if (speaking) {
      mine.current = false;
      setSpeaking(false);
      return;
    }
    mine.current = true;
    const clean = speakable(text);
    const voice = pickVoice(clean);
    const parts = pieces(clean);
    parts.forEach((p, i) => {
      const u = new SpeechSynthesisUtterance(p);
      if (voice) {
        u.voice = voice;
        u.lang = voice.lang;
      } else u.lang = "en-IN";
      u.rate = 1;
      if (i === parts.length - 1) u.onend = () => setSpeaking(false);
      u.onerror = () => setSpeaking(false);
      speechSynthesis.speak(u);
    });
    setSpeaking(true);
  }

  return (
    <button
      className={className}
      onClick={toggle}
      aria-pressed={speaking}
      aria-label={speaking ? "Stop reading aloud" : "Read answer aloud"}
    >
      {speaking ? (
        <Square size={12} fill="currentColor" />
      ) : (
        <Volume2 size={14} />
      )}{" "}
      {speaking ? "Stop" : "Listen"}
    </button>
  );
}
