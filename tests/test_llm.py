"""Claude and OpenAI-compatible backends (the Ollama path is covered in test_api.py)."""
import json
from types import SimpleNamespace

import anthropic
import pytest

import llm
from tests.rosters import valid_necrons
from tests.test_api import GENERATE

OPENAI = {**GENERATE, "provider": "openai", "ollama_url": "http://llm.test/v1", "model": "gpt-fake"}
CLAUDE = {**GENERATE, "provider": "anthropic", "model": "claude-opus-5-5"}


@pytest.mark.parametrize("text", [
    '{"a": 1}',
    '```json\n{"a": 1}\n```',
    'Here is the roster:\n```\n{"a": 1}\n```\nGood luck!',
    'Sure! {"a": 1} Hope that helps.',
])
def test_extract_json(text):
    assert llm.extract_json(text) == '{"a": 1}'


def test_openai_compatible_generate(client, fake_ollama, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    requests = fake_ollama(["not json", "```json\n" + json.dumps(valid_necrons()) + "\n```"])
    data = client.post("/api/generate", json=OPENAI).json()
    assert data["valid"] is True and data["attempts"] == 2
    assert requests[0]["model"] == "gpt-fake" and requests[0]["stream"] is True
    assert requests[0]["messages"][0]["role"] == "system"
    assert requests[1]["messages"][-1]["content"].startswith("That was not valid JSON")


def test_openai_compatible_error(client, fake_ollama):
    fake_ollama(["model gpt-fake does not exist"], status_code=404)
    r = client.post("/api/generate", json=OPENAI)
    assert r.status_code == 502
    assert "HTTP 404: model gpt-fake does not exist" in r.json()["detail"]


def test_openai_models(client, fake_ollama):
    fake_ollama([])
    r = client.get("/api/llm/models", params={"provider": "openai", "url": "http://llm.test/v1"})
    assert r.json() == ["another", "gpt-fake"]


class FakeStream:
    def __init__(self, message):
        self.message = message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get_final_message(self):
        return self.message


@pytest.fixture
def fake_claude(monkeypatch):
    """Replace anthropic.AsyncAnthropic; returns (install(replies), calls)."""
    calls = []

    def install(replies, stop_reason="end_turn"):
        queue = list(replies)

        def stream(**params):
            calls.append(params)
            reply = queue.pop(0) if queue else "{}"
            if isinstance(reply, Exception):
                raise reply
            return FakeStream(SimpleNamespace(
                stop_reason=stop_reason,
                stop_details=SimpleNamespace(explanation="policy"),
                content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=reply)],
            ))

        class FakeClient:
            def __init__(self, **kwargs):
                self.messages = SimpleNamespace(stream=stream)
                self.beta = SimpleNamespace(messages=SimpleNamespace(stream=stream))

            async def close(self):
                pass

        monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)
        return calls

    return install


def test_claude_generate(client, fake_claude):
    calls = fake_claude(["Here you go:\n```json\n" + json.dumps(valid_necrons()) + "\n```"])
    data = client.post("/api/generate", json=CLAUDE).json()
    assert data["valid"] is True
    (params,) = calls
    assert params["model"] == "claude-opus-5-5"
    assert "CANDIDATE UNITS" in params["messages"][0]["content"]
    assert all(m["role"] != "system" for m in params["messages"])
    assert params["system"]
    assert params["output_config"] == {"effort": "medium"}
    assert params["fallbacks"] == "default"
    assert "temperature" not in params and "thinking" not in params


def test_claude_think_raises_effort_and_haiku_has_no_fallbacks(client, fake_claude):
    calls = fake_claude([json.dumps(valid_necrons())])
    client.post("/api/generate", json={**CLAUDE, "model": "claude-haiku-5-5", "think": True})
    assert calls[0]["output_config"] == {"effort": "high"}
    assert "fallbacks" not in calls[0] and "betas" not in calls[0]


def test_claude_refusal_is_readable(client, fake_claude):
    fake_claude([json.dumps(valid_necrons())], stop_reason="refusal")
    r = client.post("/api/generate", json=CLAUDE)
    assert r.status_code == 502
    assert "Claude declined the request (policy)" in r.json()["detail"]


def test_claude_without_key_is_readable(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

    def no_key(**kwargs):
        raise anthropic.AnthropicError("no API key")

    monkeypatch.setattr(anthropic, "AsyncAnthropic", no_key)
    r = client.post("/api/generate", json=CLAUDE)
    assert r.status_code == 502
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_claude_models_fall_back_to_suggestions(client, monkeypatch):
    async def broken():
        raise anthropic.AnthropicError("no API key")

    monkeypatch.setattr(llm, "claude_models", broken)
    data = client.get("/api/llm/models", params={"provider": "anthropic"}).json()
    assert "ANTHROPIC_API_KEY" in data["error"]
    assert data["models"][0] == "claude-opus-5-5"


def test_claude_without_any_credentials_is_readable(client, monkeypatch):
    """The real SDK, no mocks: it raises a TypeError before sending anything."""
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "/nonexistent")
    monkeypatch.setenv("HOME", "/nonexistent")
    r = client.post("/api/generate", json=CLAUDE)
    assert r.status_code == 502
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]
    data = client.get("/api/llm/models", params={"provider": "anthropic"}).json()
    assert "ANTHROPIC_API_KEY" in data["error"] and data["models"]


def test_installed_ollama_models_come_with_details(client, monkeypatch):
    import httpx
    import llm
    tags = {"models": [
        {"name": "qwen3.6:35b", "size": 22_600_000_000, "details": {"parameter_size": "35.5B", "quantization_level": "Q4_K_M"}},
        {"name": "gemma4:26b", "size": 17_200_000_000, "details": {"parameter_size": "25.2B"}}]}
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient",
                        lambda *a, **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=tags)), **k))
    data = client.get("/api/llm/models", params={"provider": "ollama", "url": "http://ollama.test:11434",
                                                 "details": "1"}).json()
    assert data == [{"name": "gemma4:26b", "params": "25.2B", "size_gb": 17.2, "quantization": "", "context": None},
                    {"name": "qwen3.6:35b", "params": "35.5B", "size_gb": 22.6, "quantization": "Q4_K_M",
                     "context": None}]
    plain = client.get("/api/llm/models", params={"provider": "ollama", "url": "http://ollama.test:11434"}).json()
    assert plain == ["gemma4:26b", "qwen3.6:35b"]          # without details: names, as before


def test_model_details_when_ollama_is_unreachable(client):
    data = client.get("/api/llm/models", params={"provider": "ollama", "url": "http://127.0.0.1:9",
                                                 "details": "1"}).json()
    assert data["models"] == [] and data["error"]
