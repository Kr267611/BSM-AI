"""Voice input: a recording is turned into text with Groq Whisper. No real Groq call here."""

import asyncio

import pytest

from app import voice


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def groq_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")


def test_empty_recording_is_refused(groq_key):
    with pytest.raises(voice.VoiceError) as e:
        run(voice.transcribe(b"", "audio/webm"))
    assert e.value.status == 400


def test_too_long_recording_is_refused(groq_key):
    with pytest.raises(voice.VoiceError) as e:
        run(voice.transcribe(b"x" * (voice.MAX_BYTES + 1), "audio/webm"))
    assert e.value.status == 413


def test_needs_groq_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(voice.VoiceError) as e:
        run(voice.transcribe(b"abc", "audio/webm"))
    assert e.value.status == 503 and "GROQ_API_KEY" in e.value.message


def test_returns_trimmed_text(groq_key, monkeypatch):
    seen = {}

    async def fake_whisper(audio, filename, mime):
        seen.update(audio=audio, filename=filename, mime=mime)
        return "  kal ke orders kitne hain  "

    monkeypatch.setattr(voice, "_whisper", fake_whisper)
    assert run(voice.transcribe(b"abc", "audio/webm;codecs=opus")) == "kal ke orders kitne hain"
    assert seen == {"audio": b"abc", "filename": "voice.webm", "mime": "audio/webm"}


@pytest.mark.parametrize("mime,name", [
    ("audio/webm;codecs=opus", "voice.webm"),
    ("audio/mp4", "voice.mp4"),  # Safari / iPhone
    ("audio/ogg", "voice.ogg"),
    ("audio/mpeg", "voice.mp3"),
    ("audio/wav", "voice.wav"),
    ("", "voice.webm"),
])
def test_file_name_follows_recording_type(mime, name):
    assert voice.file_name(mime) == name


def test_whisper_failure_becomes_clear_error(groq_key, monkeypatch):
    async def broken(audio, filename, mime):
        raise RuntimeError("network down")

    monkeypatch.setattr(voice, "_whisper", broken)
    with pytest.raises(voice.VoiceError) as e:
        run(voice.transcribe(b"abc", "audio/webm"))
    assert e.value.status == 502


@pytest.mark.db
def test_transcribe_endpoint(client, groq_key, monkeypatch):
    async def fake_whisper(audio, filename, mime):
        return "pending dispatch dikhao"

    monkeypatch.setattr(voice, "_whisper", fake_whisper)
    H = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
    r = client.post("/api/voice/transcribe", content=b"abc", headers={**H, "content-type": "audio/webm"})
    assert r.status_code == 200 and r.json() == {"text": "pending dispatch dikhao"}
    r = client.post("/api/voice/transcribe", content=b"", headers={**H, "content-type": "audio/webm"})
    assert r.status_code == 400 and "No audio" in r.json()["detail"]


@pytest.mark.db
def test_transcribe_endpoint_needs_login(client):
    r = client.post("/api/voice/transcribe", content=b"abc", headers={"content-type": "audio/webm"})
    assert r.status_code == 401


# ---- speaking (ElevenLabs) --------------------------------------------------

@pytest.fixture
def eleven_key(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-eleven")


def test_voice_config_without_elevenlabs(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert voice.config() == {"tts": "browser"}


def test_voice_config_with_elevenlabs(eleven_key):
    assert voice.config() == {"tts": "elevenlabs"}


def test_speak_needs_elevenlabs_key(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(voice.VoiceError) as e:
        run(voice.speak("namaste"))
    assert e.value.status == 503


def test_speak_refuses_empty_text(eleven_key):
    with pytest.raises(voice.VoiceError) as e:
        run(voice.speak("   "))
    assert e.value.status == 400


def test_speak_cuts_long_text_and_returns_audio(eleven_key, monkeypatch):
    seen = {}

    async def fake_eleven(text):
        seen["text"] = text
        return b"MP3DATA"

    monkeypatch.setattr(voice, "_elevenlabs", fake_eleven)
    assert run(voice.speak("  " + "a" * (voice.MAX_SPEAK_CHARS + 500))) == b"MP3DATA"
    assert len(seen["text"]) == voice.MAX_SPEAK_CHARS


def test_speak_failure_becomes_clear_error(eleven_key, monkeypatch):
    async def broken(text):
        raise RuntimeError("quota")

    monkeypatch.setattr(voice, "_elevenlabs", broken)
    with pytest.raises(voice.VoiceError) as e:
        run(voice.speak("namaste"))
    assert e.value.status == 502


@pytest.mark.db
def test_speak_endpoint(client, eleven_key, monkeypatch):
    async def fake_eleven(text):
        return b"MP3DATA"

    monkeypatch.setattr(voice, "_elevenlabs", fake_eleven)
    H = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
    assert client.get("/api/voice/config", headers=H).json() == {"tts": "elevenlabs"}
    r = client.post("/api/voice/speak", json={"text": "namaste"}, headers=H)
    assert r.status_code == 200 and r.content == b"MP3DATA" and r.headers["content-type"] == "audio/mpeg"


def test_upload_reading_stops_once_it_is_too_big():
    pulled = []

    async def chunks():
        for i in range(100):  # 100 MB if read to the end
            pulled.append(i)
            yield b"x" * (1024 * 1024)

    with pytest.raises(voice.VoiceError) as e:
        run(voice.read_upload(chunks(), None))
    assert e.value.status == 413
    assert len(pulled) <= voice.MAX_BYTES // (1024 * 1024) + 2  # stopped near the limit, not at 100 MB


def test_upload_with_too_big_length_is_refused_before_reading():
    async def chunks():
        raise AssertionError("must not read")
        yield b""

    with pytest.raises(voice.VoiceError) as e:
        run(voice.read_upload(chunks(), str(voice.MAX_BYTES + 1)))
    assert e.value.status == 413


def test_small_upload_is_read_whole():
    async def chunks():
        yield b"ab"
        yield b"c"

    assert run(voice.read_upload(chunks(), "3")) == b"abc"
