"""Claude's server tools: code execution with file skills, web search/fetch, and what comes back from them.
No real API calls: the provider gets a fake client."""

import asyncio
from types import SimpleNamespace

import pytest

from app import config
from app.llm import anthropic_provider
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMError

SKILLS = ["xlsx", "docx", "pptx", "pdf"]


class Resp:
    def __init__(self, data):
        self.data = data

    def to_dict(self):
        return self.data


def reply(content, stop="end_turn", usage=None, container=None, model="claude-sonnet-5-5"):
    d = {"content": content, "stop_reason": stop, "model": model,
         "usage": {"input_tokens": 10, "output_tokens": 5, **(usage or {})}}
    if container:
        d["container"] = {"id": container, "expires_at": "2027-01-01T00:00:00Z"}
    return Resp(d)


class FakeClient:
    """Returns the queued responses in order and records every request."""

    def __init__(self, *responses, files=None):
        self.queue, self.calls, self.file_names = list(responses), [], files or {}
        create = self._create
        self.messages = SimpleNamespace(create=create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))
        self.files = SimpleNamespace(retrieve_metadata=self._meta, download=self._download)

    async def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]

    async def _meta(self, file_id):
        return SimpleNamespace(filename=self.file_names.get(file_id, file_id), mime_type="application/octet-stream")

    async def _download(self, file_id):
        return SimpleNamespace(read=lambda: b"bytes-of-" + file_id.encode())


def provider(*responses, files=None):
    p = AnthropicProvider.__new__(AnthropicProvider)
    p.client = FakeClient(*responses, files=files)
    return p


def ask(p, messages=None, model="claude-sonnet-5-5"):
    msgs = messages or [{"role": "user", "content": "hello"}]
    return asyncio.run(p.complete(model, "system", msgs, []))


@pytest.fixture(autouse=True)
def tools_on(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_CODE_EXEC", True)
    monkeypatch.setattr(config, "CLAUDE_WEB_SEARCH", True)


def test_tools_and_skills_sent():
    p = provider(reply([{"type": "text", "text": "hi"}]))
    ask(p)
    call = p.client.calls[0]
    assert {"type": "code_execution_20260521", "name": "code_execution"} in call["tools"]
    assert {"type": "web_search_20260318", "name": "web_search"} in call["tools"]
    assert {"type": "web_fetch_20260318", "name": "web_fetch"} in call["tools"]
    assert [s["skill_id"] for s in call["container"]["skills"]] == SKILLS
    assert all(s["type"] == "anthropic" and s["version"] == "latest" for s in call["container"]["skills"])
    assert "id" not in call["container"]


def test_flags_turn_tools_off(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_CODE_EXEC", False)
    p = provider(reply([{"type": "text", "text": "hi"}]))
    ask(p)
    call = p.client.calls[0]
    assert "container" not in call
    assert not any(t.get("type", "").startswith("code_execution") for t in call["tools"])
    monkeypatch.setattr(config, "CLAUDE_WEB_SEARCH", False)
    p = provider(reply([{"type": "text", "text": "hi"}]))
    ask(p)
    assert "tools" not in p.client.calls[0]


def test_privacy_rule_in_system_prompt():
    p = provider(reply([{"type": "text", "text": "hi"}]))
    ask(p)
    system = " ".join(b["text"] for b in p.client.calls[0]["system"])
    assert "party ke naam" in system


def test_reuses_container_from_history():
    history = [
        {"role": "user", "content": "excel bana do"},
        {"role": "assistant", "text": "done", "tool_calls": [],
         "raw": {"provider": "anthropic", "content": [{"type": "text", "text": "done"}], "container": "cont_1"}},
        {"role": "user", "content": "ab pdf bhi"},
    ]
    p = provider(reply([{"type": "text", "text": "ok"}]))
    ask(p, history)
    assert p.client.calls[0]["container"]["id"] == "cont_1"


def test_other_provider_history_ignored():
    history = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "text": "a", "tool_calls": [], "raw": {"provider": "gemini", "container": "nope"}},
        {"role": "user", "content": "q2"},
    ]
    p = provider(reply([{"type": "text", "text": "ok"}]))
    ask(p, history)
    assert "id" not in p.client.calls[0]["container"]


def test_file_and_notes_collected():
    content = [
        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "cotton yarn rate"}},
        {"type": "web_search_tool_result", "tool_use_id": "s1", "content": []},
        {"type": "server_tool_use", "id": "s2", "name": "bash_code_execution", "input": {"command": "python make.py"}},
        {"type": "bash_code_execution_tool_result", "tool_use_id": "s2",
         "content": {"type": "bash_code_execution_result", "return_code": 0, "stdout": "", "stderr": "",
                     "content": [{"type": "bash_code_execution_output", "file_id": "file_9"}]}},
        {"type": "text", "text": "File bana di."},
    ]
    p = provider(reply(content, usage={"server_tool_use": {"web_search_requests": 2}}, container="cont_7"),
                 files={"file_9": "Outstanding.xlsx"})
    res = ask(p)
    assert res.files == [{"file_id": "file_9", "name": "Outstanding.xlsx", "mime": "application/octet-stream"}]
    assert "Internet search: cotton yarn rate" in res.notes
    assert "Code chalaya" in res.notes
    assert "File banayi: Outstanding.xlsx" in res.notes
    assert res.usage.web_searches == 2
    assert res.raw["container"] == "cont_7"
    assert res.text == "File bana di."


def test_pause_turn_resumes():
    first = reply([{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "q"}}],
                  stop="pause_turn", container="cont_2")
    second = reply([{"type": "text", "text": "final"}])
    p = provider(first, second)
    res = ask(p)
    assert len(p.client.calls) == 2
    resumed = p.client.calls[1]
    assert resumed["messages"][-1] == {"role": "assistant", "content": first.data["content"]}
    assert resumed["container"]["id"] == "cont_2"
    assert res.text == "final"
    assert res.usage.input_tokens == 20 and res.usage.output_tokens == 10
    # the whole turn is kept, so the next request replays every block in order
    assert [b["type"] for b in res.raw["content"]] == ["server_tool_use", "text"]


def test_pause_turn_gives_up():
    p = provider(reply([{"type": "text", "text": "..."}], stop="pause_turn"))
    with pytest.raises(LLMError):
        ask(p)
    assert len(p.client.calls) == 6


def test_plain_reply_unchanged():
    p = provider(reply([{"type": "text", "text": "Namaste"}]))
    res = ask(p)
    assert res.text == "Namaste" and res.files == [] and res.notes == [] and res.stop == "end"


def test_download_returns_bytes_and_name():
    p = provider(reply([]), files={"file_9": "Outstanding.xlsx"})
    data, name, mime = asyncio.run(p.download("file_9"))
    assert data == b"bytes-of-file_9" and name == "Outstanding.xlsx" and mime == "application/octet-stream"


def test_server_tools_helper_respects_flags(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_WEB_SEARCH", False)
    names = [t["name"] for t in anthropic_provider.server_tools()]
    assert names == ["code_execution"]


# ---- the agent loop: file events and search cost -----------------------------------------------

from app import catalog  # noqa: E402
from app.llm.base import LLMResult, Usage  # noqa: E402
from tests.test_fallback import agent, run  # noqa: E402,F401  (fixture reused)


def test_cost_counts_web_searches():
    sonnet = catalog.find("claude-sonnet-5-5")
    assert catalog.cost_inr(sonnet, 0, 0, web_searches=3) == round(3 * config.WEB_SEARCH_USD * config.USD_INR, 4)
    assert catalog.cost_inr(sonnet, 0, 0) == 0


def test_orchestrator_emits_file_event(agent):
    made = LLMResult(text="Excel bana di.", tool_calls=[], usage=Usage(), stop="end", served_model="model-a",
                     files=[{"file_id": "f1", "name": "a.xlsx", "mime": "x"}])

    async def answer():
        return made
    agent["pa"].behave = answer
    ev = run()
    kinds = [e["type"] for e in ev]
    f = next(e for e in ev if e["type"] == "file")
    assert f == {"type": "file", "step": 1, "file_id": "f1", "name": "a.xlsx", "mime": "x"}
    assert kinds.index("llm") < kinds.index("file") < kinds.index("answer")


def test_expired_container_not_reused():
    history = [
        {"role": "user", "content": "excel bana do"},
        {"role": "assistant", "text": "done", "tool_calls": [],
         "raw": {"provider": "anthropic", "content": [], "container": "cont_old",
                 "container_expires": "2020-01-01T00:00:00Z"}},
        {"role": "user", "content": "ab pdf bhi"},
    ]
    p = provider(reply([{"type": "text", "text": "ok"}]))
    ask(p, history)
    assert "id" not in p.client.calls[0]["container"]


def test_container_expiry_kept_in_raw():
    p = provider(reply([{"type": "text", "text": "ok"}], container="cont_9"))
    res = ask(p)
    assert res.raw["container_expires"] == "2027-01-01T00:00:00Z"
