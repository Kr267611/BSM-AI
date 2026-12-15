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


async def transcribe(audio: bytes, content_type: str) -> str:
    if not audio:
        raise VoiceError(400, "Koi awaaz nahi mili. Mic dabake dobara bolo.")
    if len(audio) > MAX_BYTES:
        raise VoiceError(413, "Recording bahut lambi hai. Chhota sawaal bolke dobara try karo.")
    if not has_key("groq"):
        raise VoiceError(503, "Voice ke liye server pe GROQ_API_KEY chahiye.")
    try:
        text = await _whisper(audio, file_name(content_type), _mime(content_type))
    except Exception as e:
        log.warning("Voice transcription failed: %s", e)
        raise VoiceError(502, "Awaaz samajh nahi aayi (Groq se jawab nahi mila). Dobara try karo.") from e
    return text.strip()


# ---- speaking: the answer read aloud with an ElevenLabs voice -----------------
# Without ELEVENLABS_API_KEY the web app uses the browser's own (free) voice instead.

ELEVEN_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"
ELEVEN_VOICE = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")  # any voice from the ElevenLabs library
ELEVEN_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")  # fast, speaks Hindi and English
MAX_SPEAK_CHARS = 1500  # a long answer is read only up to here; the full text stays on screen


def config() -> dict:
    return {"tts": "elevenlabs" if os.getenv("ELEVENLABS_API_KEY") else "browser"}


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
    if not os.getenv("ELEVENLABS_API_KEY"):
        raise VoiceError(503, "ElevenLabs ki key (ELEVENLABS_API_KEY) server pe nahi hai.")
    text = (text or "").strip()[:MAX_SPEAK_CHARS]
    if not text:
        raise VoiceError(400, "Bolne ke liye koi text nahi hai.")
    try:
        return await _elevenlabs(text)
    except Exception as e:
        log.warning("ElevenLabs speech failed: %s", e)
        raise VoiceError(502, "ElevenLabs se awaaz nahi aayi (key, plan ya credits check karo).") from e
