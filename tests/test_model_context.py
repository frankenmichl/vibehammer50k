"""The context window per model: measured by make context, stored in the
settings, used for the Ollama request and the prompt budget."""
from inventory import get_model_contexts, save_model_context
from list_builder import ArmyContext
from llm import CLAUDE_CONTEXT, context_window
from prompts import candidate_budget
from tests.rosters import valid_necrons
from tests.test_api import GENERATE


def test_stored_context_is_used_per_model():
    assert context_window("ollama", "qwen3.6:35b") == 24576          # nothing measured: OLLAMA_NUM_CTX
    save_model_context("qwen3.6:35b", 65536)
    assert get_model_contexts() == {"qwen3.6:35b": 65536}
    assert context_window("ollama", "qwen3.6:35b") == 65536
    assert context_window("ollama", "gemma4:26b") == 24576           # other models keep the default
    assert context_window("anthropic", "claude-opus-5-5") == CLAUDE_CONTEXT


def test_the_ollama_request_and_the_prompt_budget_follow_it(client, fake_ollama):
    save_model_context(GENERATE["model"], 65536)
    requests = fake_ollama([valid_necrons()])
    client.post("/api/generate", json=GENERATE)
    assert requests[0]["options"]["num_ctx"] == 65536
    small = ArmyContext("iron-hands", 2000, "shopping", None, None, context_tokens=24576)
    big = ArmyContext("iron-hands", 2000, "shopping", None, None, context_tokens=65536)
    full = lambda ctx: sum("Weapons:" in line for line in ctx.prompt_candidates)  # noqa: E731
    assert full(big) > full(small)
    assert candidate_budget(65536) > candidate_budget(24576)


def test_measured_context_shows_in_the_model_list(client, monkeypatch):
    import httpx
    import llm
    save_model_context("qwen3.6:35b", 65536)
    tags = {"models": [{"name": "qwen3.6:35b", "size": 22_600_000_000, "details": {"parameter_size": "35.5B"}}]}
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient",
                        lambda *a, **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=tags)), **k))
    [m] = client.get("/api/llm/models", params={"provider": "ollama", "url": "http://ollama.test:11434",
                                                "details": "1"}).json()
    assert m["context"] == 65536


def test_the_measured_context_is_part_of_backups(client):
    save_model_context("qwen3.6:35b", 65536)
    assert client.get("/api/backup").json()["inventory"]["settings"]["model_context"] == {"qwen3.6:35b": 65536}
