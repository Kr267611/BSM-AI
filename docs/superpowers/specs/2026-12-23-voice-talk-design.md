# Voice mode that talks like an assistant

Date: 2026-12-23. Approved in chat.

## Why

Voice mode works with every model (speech → text → model → speech), but it feels like a machine: a robotic browser
voice, long answers written for the screen, silence while the model works, and a tap needed to interrupt.

## What changes

1. **A natural voice.** `FISH_API_KEY` on the server turns on Fish Audio speech. `FISH_MODEL` is `s3-pro-free` by
   default (free, meant for testing, fair use); `FISH_VOICE_ID` picks a voice from its library. With
   `ELEVENLABS_API_KEY` set, ElevenLabs is used instead. If the service fails, the browser's own voice reads the answer.
2. **Answers made for listening.** A question asked by voice carries `voice: true`. The model is told to start with 2-3
   short spoken sentences and to put tables and details below a `---` line. Only the part above the line is read aloud;
   the whole answer is shown on the voice screen.
3. **No long silence.** When the model starts using a tool, or after 4 seconds, it says "One second, I'm checking" in the
   language of the question; once more after 15 seconds.
4. **Interrupt by speaking.** While the answer is read aloud the microphone still listens. Clear speech for about half a
   second stops the voice and is recorded as the next question. Tapping the circle still works.
5. **Approval cards can be reached.** Voice mode used to cover the card. Now it says a card is waiting and shrinks to a
   small bar until the person decides. Speaking never approves anything.

## Decisions

- The voice instruction is added to the end of the question in the model's history, not to the system prompt. A changed
  system prompt makes Claude lose its earlier thinking and the prompt cache. The saved message keeps only the person's words.
- **Echo.** Loud speakers can reach the microphone. The interrupt level follows the echo heard while speaking, short
  noises do not count, and if the "question" is mostly the answer's own words it is dropped and interrupting by voice is
  switched off until voice mode is opened again.
- The pure rules are in `apps/web/src/lib/voiceTalk.ts` with tests; `VoiceMode.tsx` only does the audio.

## Approaches considered

- **Improve the existing pipeline (chosen):** works with every model, bot and tool; approvals and access stay as they are.
- **A speech-to-speech service (such as Fish Audio `live-3`):** faster turns, but it is paid by the hour and brings its
  own model in place of Opus and our tools.

## Not included

The Listen button under an answer (browser voice), a wake word, dictation into other apps.
