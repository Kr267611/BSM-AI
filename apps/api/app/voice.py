"""Voice input: the 🎤 button records the user and this turns the recording into text
with Groq Whisper (good with Hindi / Hinglish). The text goes back into the chat box,
so the user can check it before sending. Recordings are not stored."""

import asyncio
import logging
import os

from .config import has_key
from .llm.registry import OPENAI_COMPATIBLE

log = logging.getLogger("bsm")

MAX_BYTES = 10 * 1024 * 1024  # ~10 min of browser audio; Groq accepts up to 25 MB
MODEL = os.getenv("VOICE_MODEL", "whisper-large-v3-turbo")
TIMEOUT = 60
# Nudges Whisper toward the words this business uses (spelling of names, Roman Hinglish).
PROMPT = "Bhaskar Silk Mills business sawaal, Hinglish: orders, dispatch, party, sheet, FMS, stock, payment, fabric."

EXT = {"webm": "webm", "mp4": "mp4", "x-m4a": "m4a", "m4a": "m4a", "ogg": "ogg", "mpeg": "mp3",
       "mp3": "mp3", "wav": "wav", "x-wav": "wav", "flac": "flac"}


class VoiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _mime(content_type: str) -> str:
    return (content_type or "").split(";")[0].strip().lower() or "audio/webm"


def file_name(content_type: str) -> str:
    sub = _mime(content_type).split("/")[-1]
    return f"voice.{EXT.get(sub, 'webm')}"


async def _whisper(audio: bytes, filename: str, mime: str) -> str:
    from openai import AsyncOpenAI

    _, key_env, base_url = OPENAI_COMPATIBLE["groq"]
    client = AsyncOpenAI(api_key=os.getenv(key_env), base_url=base_url, timeout=TIMEOUT, max_retries=1)
    r = await client.audio.transcriptions.create(
        model=MODEL, file=(filename, audio, mime), prompt=PROMPT, temperature=0, response_format="json")
    return r.text or ""


TOO_LONG = "The recording is too long. Please ask a shorter question."


async def read_upload(chunks, content_length: str | None) -> bytes:
    """Reads a recording from the request, stopping as soon as it is bigger than MAX_BYTES (never all of it)."""
    try:
        if content_length is not None and int(content_length) > MAX_BYTES:
            raise VoiceError(413, TOO_LONG)
    except ValueError:
        raise VoiceError(400, "No audio received. Tap the mic and speak again.") from None
    data = bytearray()
    async for chunk in chunks:
        data += chunk
        if len(data) > MAX_BYTES:
            raise VoiceError(413, TOO_LONG)
    return bytes(data)


async def transcribe(audio: bytes, content_type: str) -> str:
    if not audio:
        raise VoiceError(400, "No audio received. Tap the mic and speak again.")
    if len(audio) > MAX_BYTES:
        raise VoiceError(413, TOO_LONG)
    if not has_key("groq"):
        raise VoiceError(503, "Voice needs GROQ_API_KEY on the server.")
    try:
        text = await _whisper(audio, file_name(content_type), _mime(content_type))
    except Exception as e:
        log.warning("Voice transcription failed: %s", e)
        raise VoiceError(502, "Could not transcribe the audio (no reply from Groq). Please try again.") from e
    return text.strip()


# ---- speaking: the answer read aloud with a Fish Audio or ElevenLabs voice -----
# With no key the web app uses the browser's own (free) voice; also when the service fails.

FISH_URL = "https://api.fish.audio/v1/tts"
# "s3-pro-free" costs nothing but is meant for testing (fair use); "s3-pro" is the paid model for daily work.
FISH_MODEL = os.getenv("FISH_MODEL", "").strip() or "s3-pro-free"
FISH_VOICE = os.getenv("FISH_VOICE_ID", "").strip()  # a voice from the Fish Audio library; empty = its default voice
FISH_TIMEOUT = 20  # short, so the browser voice can take over

ELEVEN_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"
ELEVEN_VOICE = os.getenv("ELEVENLABS_VOICE_ID", "").strip() or "21m00Tcm4TlvDq8ikWAM"  # any voice from the ElevenLabs library
ELEVEN_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")  # fast, speaks Hindi and English
MAX_SPEAK_CHARS = 1500  # a long answer is read only up to here; the full text stays on screen


def service() -> str:
    """Which voice speaks. ElevenLabs wins when both keys are set, so adding its key is enough to switch."""
    if os.getenv("ELEVENLABS_API_KEY"):
        return "elevenlabs"
    return "fish" if os.getenv("FISH_API_KEY") else "browser"


def config() -> dict:
    return {"tts": service()}


def _fish_sync(text: str) -> bytes:
    import requests

    body = {"text": text, "format": "mp3", "latency": "balanced"}
    if FISH_VOICE:
        body["reference_id"] = FISH_VOICE
    r = requests.post(FISH_URL, headers={"Authorization": f"Bearer {os.getenv('FISH_API_KEY', '')}", "model": FISH_MODEL},
                      json=body, timeout=FISH_TIMEOUT)
    r.raise_for_status()
    if not r.content:
        raise RuntimeError("empty audio")
    return r.content


async def _fish(text: str) -> bytes:
    return await asyncio.to_thread(_fish_sync, text)


def _elevenlabs_sync(text: str) -> bytes:
    import requests

    r = requests.post(
        ELEVEN_URL.format(voice=ELEVEN_VOICE),
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": os.getenv("ELEVENLABS_API_KEY", ""), "accept": "audio/mpeg"},
        json={"text": text, "model_id": ELEVEN_MODEL},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    return r.content


async def _elevenlabs(text: str) -> bytes:
    return await asyncio.to_thread(_elevenlabs_sync, text)


async def speak(text: str) -> bytes:
    by = service()
    if by == "browser":
        raise VoiceError(503, "No voice key (FISH_API_KEY or ELEVENLABS_API_KEY) is set on the server.")
    text = (text or "").strip()[:MAX_SPEAK_CHARS]
    if not text:
        raise VoiceError(400, "There is no text to speak.")
    try:
        return await (_fish(text) if by == "fish" else _elevenlabs(text))
    except Exception as e:
        name = "Fish Audio" if by == "fish" else "ElevenLabs"
        log.warning("%s speech failed: %s", name, e)
        raise VoiceError(502, f"{name} returned no audio (check the key, plan or credits).") from e
