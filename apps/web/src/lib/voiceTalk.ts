// The rules of voice mode, without any audio code: what is read aloud, what is said while the person waits, and when
// their voice stops the answer. Used by components/VoiceMode.tsx; tests in tests/voice-talk.test.mjs.

export type SpokenLanguage = "en" | "hinglish" | "hi";

const MAX_SPOKEN = 600; // characters; about 40 seconds of speech
const MAX_SENTENCES = 3; // read from an answer that has no "---" line

const HINGLISH =
  /\b(hai|hain|kya|kitne|kitna|kitni|ka|ki|ke|ko|kar|karo|karna|batao|bata|dikhao|mein|nahi|aur|kaun|kaise|kab|kahan|abhi|bhai|haan|mujhe|sabse|wala|wale|hoon|raha|rahe)\b/i;

/** The language to talk in: Hindi letters, Hindi in Roman letters, or English. */
export function languageOf(text: string): SpokenLanguage {
  if (/[\u0900-\u097F]/.test(text)) return "hi";
  return HINGLISH.test(text) ? "hinglish" : "en";
}

const WAITING: Record<SpokenLanguage, [string, string]> = {
  en: ["One second, I'm checking.", "Still working on it, almost there."],
  hinglish: ["Ek second, dekh raha hoon.", "Thoda time lag raha hai, abhi dekh raha hoon."],
  hi: ["एक सेकंड, देख रहा हूँ।", "थोड़ा समय लग रहा है, अभी देख रहा हूँ।"],
};

/** Said while the model works, so the person is not left in silence. n = 0 the first time, 1 when it takes long. */
export const waitingLine = (lang: SpokenLanguage, n: 0 | 1) => WAITING[lang][n];

const APPROVAL: Record<SpokenLanguage, string> = {
  en: "I need your approval. Please check the card on the screen.",
  hinglish: "Iske liye aapki approval chahiye. Screen par card dekh lijiye.",
  hi: "इसके लिए आपकी मंज़ूरी चाहिए। स्क्रीन पर कार्ड देख लीजिए।",
};

/** Said when an approval card waits. Only its buttons decide; speaking never approves anything. */
export const approvalLine = (lang: SpokenLanguage) => APPROVAL[lang];

const ON_SCREEN: Record<SpokenLanguage, string> = {
  en: "The details are on the screen.",
  hinglish: "Baaki details screen par hain.",
  hi: "बाकी जानकारी स्क्रीन पर है।",
};

const PROBLEM: Record<SpokenLanguage, string> = {
  en: "No answer came back. Please ask again.",
  hinglish: "Jawab nahi aaya. Ek baar phir se poochhiye.",
  hi: "जवाब नहीं आया। एक बार फिर से पूछिए।",
};

/** Said when the question failed; the reason is on the screen. */
export const problemLine = (lang: SpokenLanguage) => PROBLEM[lang];

/** Markdown → plain sentences a speech voice can read. */
export function speakable(md: string) {
  return md
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\((source|sources?):[^)]*\)/gi, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s*\|.*\|\s*$/gm, " ")
    .replace(/^\s*-{3,}\s*$/gm, " ")
    .replace(/[*_#`>|~]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const LIST_ITEM = /^\s*(?:[-*+•]|\d+[.)])\s+/;

function shorten(text: string) {
  if (text.length <= MAX_SPOKEN) return text;
  const cut = text.slice(0, MAX_SPOKEN);
  const end = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("। "), cut.lastIndexOf("? "), cut.lastIndexOf("! "));
  return end > MAX_SPOKEN / 3 ? cut.slice(0, end + 1) : cut.slice(0, Math.max(cut.lastIndexOf(" "), 1)).trim();
}

/**
 * What voice mode reads aloud of an answer. The server asks the model to put a "---" line under its spoken part
 * (VOICE_NOTE in orchestrator.py). A model that forgets it gets its first sentences read; lists and tables stay on
 * the screen, and the person is told so.
 */
export function spokenPart(answer: string): string {
  const text = answer.replace(/```[\s\S]*?```/g, "\n").replace(/^\s*-{3,}\s*\n/, "");
  const cut = text.search(/^[ \t]*-{3,}[ \t]*$/m);
  if (cut > 0) {
    const head = speakable(text.slice(0, cut).split("\n").map((l) => l.replace(LIST_ITEM, "")).join("\n"));
    if (head) return shorten(head);
  }
  const lines = text.split("\n").filter((l) => l.trim());
  if (!lines.length) return "";
  const prose = lines.filter(
    (l) => !LIST_ITEM.test(l) && !/^\s*[|#]/.test(l) && !/^[ \t]*-{3,}[ \t]*$/.test(l) && !/:[*_\s]*$/.test(l), // "Doer-wise:" only introduces a table
  );
  const items = lines.filter((l) => LIST_ITEM.test(l)).map((l) => speakable(l.replace(LIST_ITEM, "")));
  const sentences = prose.length ? speakable(prose.join("\n")).split(/(?<=[.!?।])\s+/) : items.map((i) => (/[.!?।]$/.test(i) ? i : `${i}.`));
  const first = sentences.slice(0, MAX_SENTENCES).join(" ").trim();
  const said = shorten(first);
  const more = prose.length < lines.length - (prose.length ? 0 : items.length) || sentences.length > MAX_SENTENCES || said !== first;
  return [said, more ? ON_SCREEN[languageOf(answer)] : ""].filter(Boolean).join(" ");
}

const LEARN_MS = 600; // the first moments of the answer show how loud its echo in the microphone is
const TALK_MS = 500; // this much speech stops the answer; a cough or a door is shorter
const TALK_LEVEL = 0.05; // quieter than this is never the person

/** Decides, while the answer is read aloud, whether the person has started talking over it. */
export class Interrupt {
  private time = 0;
  private echo = 0;
  private loud = 0;

  /** The person may be talking right now: the recording of their words must already be running. */
  get speaking() {
    return this.loud > 0;
  }

  /** One microphone level, `ms` after the one before. True = stop the answer and listen. */
  hear(level: number, ms: number): boolean {
    this.time += ms;
    if (this.time <= LEARN_MS) {
      this.echo = Math.max(this.echo, level);
      return false;
    }
    if (level > Math.max(TALK_LEVEL, this.echo * 2)) this.loud += ms;
    else {
      this.loud = Math.max(0, this.loud - ms);
      this.echo = level > this.echo ? this.echo + (level - this.echo) * 0.1 : Math.max(level, this.echo * 0.98);
    }
    return this.loud >= TALK_MS;
  }
}

// Hindi letters by sound, so that "पेंडिंग" and "pending" compare equal (speech to text picks either script).
const SOUND: Record<string, string> = {
  क: "k", ख: "k", ग: "g", घ: "g", च: "c", छ: "c", ज: "j", झ: "j", ट: "t", ठ: "t", ड: "d", ढ: "d", ण: "n", त: "t", थ: "t",
  द: "d", ध: "d", न: "n", प: "p", फ: "f", ब: "b", भ: "b", म: "m", र: "r", ल: "l", व: "v", श: "s", ष: "s", स: "s", ह: "h",
  "ं": "n", "ँ": "n", ञ: "n", ङ: "n",
};

/** A word as its consonants only: vowels and spelling differ too much between Hindi, Hinglish and speech to text. */
function sound(word: string) {
  const roman = [...word.toLowerCase()].map((c) => (/[\u0900-\u097F]/.test(c) ? (SOUND[c] ?? "") : c)).join("");
  const key = roman
    .replace(/ph/g, "f")
    .replace(/([kgcjtdbs])h/g, "$1")
    .replace(/z/g, "j")
    .replace(/w/g, "v")
    .replace(/q/g, "k")
    .replace(/[aeiouy]/g, "")
    .replace(/(.)\1+/g, "$1");
  return key || word.toLowerCase();
}

const sounds = (text: string) => text.split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean).map(sound);
const pairs = (words: string[]) => words.slice(1).map((w, i) => `${words[i]} ${w}`);

/** True when what the microphone heard is the answer itself: most neighbouring words come in the answer's order. */
export function isEcho(heard: string, said: string): boolean {
  const words = sounds(heard);
  if (words.length < 3) return false; // "ruko", "haan bolo": too short to tell, so take it as the person
  const known = new Set(pairs(sounds(said)));
  const mine = pairs(words);
  return mine.filter((p) => known.has(p)).length / mine.length >= 0.6;
}
