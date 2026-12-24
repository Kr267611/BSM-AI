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


# ---- speaking (Fish Audio) ----------------------------------------------------

@pytest.fixture
def fish_key(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setenv("FISH_API_KEY", "test-fish")


class FakePost:
    def __init__(self, content=b"FISHMP3", error=None):
        self.content, self.error, self.calls = content, error, []

    def __call__(self, url, **kw):
        self.calls.append((url, kw))
        return self

    def raise_for_status(self):
        if self.error:
            raise RuntimeError(self.error)


def test_fish_is_used_when_only_its_key_is_set(fish_key):
    assert voice.config() == {"tts": "fish"}


def test_elevenlabs_wins_when_both_keys_are_set(fish_key, eleven_key):
    assert voice.config() == {"tts": "elevenlabs"}


def test_fish_request_uses_the_free_model_and_the_chosen_voice(fish_key, monkeypatch):
    import requests
    post = FakePost()
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(voice, "FISH_VOICE", "voice-1")
    assert run(voice.speak(" namaste ")) == b"FISHMP3"
    url, kw = post.calls[0]
    assert url == "https://api.fish.audio/v1/tts"
    assert kw["headers"] == {"Authorization": "Bearer test-fish", "model": "s3-pro-free"}
    assert kw["json"] == {"text": "namaste", "format": "mp3", "latency": "balanced", "reference_id": "voice-1"}
    assert kw["timeout"] <= 20  # the browser voice takes over soon


def test_fish_without_a_chosen_voice_sends_none(fish_key, monkeypatch):
    import requests
    post = FakePost()
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(voice, "FISH_VOICE", "")
    run(voice.speak("namaste"))
    assert "reference_id" not in post.calls[0][1]["json"]


@pytest.mark.parametrize("post", [FakePost(error="402"), FakePost(content=b"")])
def test_fish_failure_becomes_clear_error(fish_key, monkeypatch, post):
    import requests
    monkeypatch.setattr(requests, "post", post)
    with pytest.raises(voice.VoiceError) as e:
        run(voice.speak("namaste"))
    assert e.value.status == 502 and "Fish Audio" in e.value.message and "test-fish" not in e.value.message


def test_speak_needs_some_key(monkeypatch):
    for k in ("ELEVENLABS_API_KEY", "FISH_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(voice.VoiceError) as e:
        run(voice.speak("namaste"))
    assert e.value.status == 503 and "FISH_API_KEY" in e.value.message


# ---- a question asked by voice --------------------------------------------------

@pytest.mark.db
@pytest.mark.parametrize("spoken", [True, False])
def test_voice_question_asks_for_a_spoken_answer(client, monkeypatch, spoken):
    from app import orchestrator, store
    from app.llm.base import LLMResult, Usage

    seen = {}

    class Fake:
        async def complete(self, model, system, history, specs, **kw):
            seen.update(system=system, last=history[-1]["content"])
            return LLMResult(text="42 PO pending hain.", tool_calls=[], usage=Usage(), stop="end", served_model="demo")

    monkeypatch.setattr(orchestrator, "get_provider", lambda name: Fake())
    H = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
    r = client.post("/api/chat", json={"message": "kitne PO pending hain?", "voice": spoken}, headers=H)
    assert "42 PO pending hain." in r.text
    assert seen["last"].startswith("kitne PO pending hain?")
    assert (orchestrator.VOICE_NOTE in seen["last"]) == spoken
    assert orchestrator.VOICE_NOTE not in seen["system"]  # the system prompt stays the same, so Claude keeps its thinking
    saved = store.rows("SELECT content FROM messages WHERE role='user' ORDER BY created_at DESC LIMIT 1")
    assert saved[0]["content"] == "kitne PO pending hain?"


def test_voice_note_says_that_names_may_be_misheard():
    from app import orchestrator

    note = orchestrator.VOICE_NOTE
    assert "misheard" in note and "ask which one" in note and "never guess" in note
